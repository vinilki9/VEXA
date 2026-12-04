"""VEXA automatic dispatch service, run only by the separate worker process.

The database is the queue of truth. A new order is never dependent on an
in-memory task, and a restart recovers orders left in new/accepted states.
PostgreSQL order locks allow more than one worker, though normally one is enough.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID
import logging

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.dispatch_order_api import (
    NO_AVAILABLE_DRIVERS_MESSAGE,
    create_next_driver_offer,
    get_available_driver_candidates,
    normalize_datetime,
    process_expired_driver_offers,
)
from app.driver_order_offer_models import DriverOrderOffer
from app.models import DispatchShadowDecision, Order, OrderStatusHistory
from app.dispatcher_automation_api import get_effective_dispatcher_automation
from fastapi import HTTPException

logger = logging.getLogger(__name__)


def mark_no_driver_found(db: Session, order: Order, now: datetime) -> bool:
    """Terminal, non-billable result; old offers cannot be accepted afterwards."""
    old_status = order.status
    if old_status != "accepted" or order.driver_user_id is not None:
        return False
    # All live offers must finish before a search is declared unsuccessful.
    live_offer = db.scalar(select(DriverOrderOffer.id).where(
        DriverOrderOffer.order_id == order.id,
        DriverOrderOffer.status == "pending",
        DriverOrderOffer.expires_at > now,
    ).limit(1))
    if live_offer is not None:
        return False
    order.status = "no_driver_found"
    order.updated_at = now
    db.add(OrderStatusHistory(
        order_id=order.id, old_status=old_status,
        new_status="no_driver_found", changed_by_user_id=None,
    ))
    db.commit()
    return True


@dataclass
class DispatchSweep:
    """Per-worker position in a bounded pass over the persistent order queue."""
    cutoff: datetime | None = None
    created: datetime | None = None
    order_id: UUID | None = None


def evaluate_shadow_assignment(db: Session, order: Order, now: datetime) -> dict:
    """Evaluate the real candidate selector without creating an offer or assigning a driver."""
    previous_offers = db.scalars(
        select(DriverOrderOffer.driver_user_id).where(
            DriverOrderOffer.order_id == order.id,
        )
    ).all()
    reason = None
    try:
        candidates = get_available_driver_candidates(
            db=db,
            order=order,
            excluded_driver_ids=set(previous_offers),
        )
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        candidates = []
        reason = str(exc.detail)

    selected = candidates[0] if candidates else None
    decision = db.scalar(
        select(DispatchShadowDecision)
        .where(DispatchShadowDecision.order_id == order.id)
        .with_for_update()
    )
    if decision is None:
        decision = DispatchShadowDecision(
            order_id=order.id,
            city_id=order.city_id,
            branch_id=order.branch_id,
            evaluated_at=now,
            status="candidate_found" if selected else "no_candidate",
        )
    decision.city_id = order.city_id
    decision.branch_id = order.branch_id
    decision.candidate_driver_user_id = selected[3].user_id if selected else None
    decision.candidate_vehicle_id = selected[4].id if selected else None
    decision.distance_meters = int(round(selected[0])) if selected else None
    decision.candidate_count = len(candidates)
    decision.status = "candidate_found" if selected else "no_candidate"
    decision.reason = reason or (None if selected else "Нет доступных водителей, соответствующих условиям назначения")
    decision.evaluated_at = now
    db.add(decision)
    db.flush()
    return {
        "candidate_found": selected is not None,
        "candidate_count": len(candidates),
        "decision_id": str(decision.id),
    }


def process_automatic_dispatch(db: Session, limit: int | None = None, *, now: datetime | None = None, sweep: DispatchSweep | None = None) -> dict:
    """Process at most `limit` unassigned orders. Idempotent on every poll.

    If no eligible driver currently exists, keep searching for a bounded
    window; do not burn through duplicate offers to the same driver.
    """
    now = now or datetime.now(timezone.utc)
    batch_size = settings.dispatch_batch_size if limit is None else limit
    pending_live = exists(select(DriverOrderOffer.id).where(
        DriverOrderOffer.order_id == Order.id,
        DriverOrderOffer.status == "pending",
        DriverOrderOffer.expires_at > now,
    ))
    query = select(Order.id, Order.created_at).where(
        or_(Order.status == "new", and_(Order.status == "accepted", ~pending_live)),
        Order.driver_user_id.is_(None),
    )
    if sweep is not None:
        if sweep.cutoff is None:
            sweep.cutoff = now
        query = query.where(Order.created_at <= sweep.cutoff)
        if sweep.created is not None and sweep.order_id is not None:
            query = query.where(or_(Order.created_at > sweep.created,
                                    and_(Order.created_at == sweep.created, Order.id > sweep.order_id)))
    rows = db.execute(query.order_by(Order.created_at, Order.id).limit(batch_size + 1)).all()
    batch = rows[:batch_size]
    if sweep is not None:
        if len(rows) > batch_size and batch:
            sweep.created, sweep.order_id = batch[-1].created_at, batch[-1].id
        else:
            sweep.cutoff = sweep.created = sweep.order_id = None
    stats = {"scanned": 0, "started": 0, "offered": 0, "waiting": 0, "no_driver_found": 0, "shadow_evaluated": 0, "shadow_candidate_found": 0, "shadow_no_candidate": 0, "failed": 0}
    for order_id, _ in batch:
        try:
            # Consistent lock order: ORDER first, OFFER second, like Driver accept/cancel.
            order = db.scalar(select(Order).where(Order.id == order_id)
                              .with_for_update(skip_locked=True))
            if order is None or order.status not in ("new", "accepted") or order.driver_user_id is not None:
                db.rollback()
                continue
            stats["scanned"] += 1
            if order.status == "new":
                order.status = "accepted"
                order.updated_at = now
                db.add(OrderStatusHistory(
                    order_id=order.id, old_status="new", new_status="accepted",
                    changed_by_user_id=None,
                ))
                stats["started"] += 1
            automation = get_effective_dispatcher_automation(
                db,
                order.city_id,
                order.branch_id,
                lock=True,
            )
            if not automation["enabled"]:
                stats["waiting"] += 1
                continue

            if automation.get("shadow_mode", False):
                shadow_result = evaluate_shadow_assignment(db, order, now)
                db.commit()
                stats["shadow_evaluated"] += 1
                if shadow_result["candidate_found"]:
                    stats["shadow_candidate_found"] += 1
                else:
                    stats["shadow_no_candidate"] += 1
                continue

            deadline_exceeded = (now - normalize_datetime(order.created_at)).total_seconds() >= settings.dispatch_search_timeout_seconds
            # Running offer is never cancelled by search timeout alone.
            if deadline_exceeded:
                db.flush()
                if mark_no_driver_found(db, order, now):
                    stats["no_driver_found"] += 1
                continue
            try:
                result = create_next_driver_offer(db=db, order=order)
                if result.get("offered"):
                    stats["offered"] += 1
                else:
                    stats["waiting"] += 1
            except HTTPException as exc:
                if exc.status_code != 409 or exc.detail != NO_AVAILABLE_DRIVERS_MESSAGE:
                    raise
                # create_next_driver_offer committed the order state and exhausted offers.
                stats["waiting"] += 1
        except IntegrityError:
            # A second worker may try offering the same driver concurrently.
            # Database partial unique index protects from duplicate live offers.
            db.rollback()
            logger.info("Dispatch concurrency conflict for order %s; retry on next tick", order_id)
        except Exception:
            stats["failed"] += 1
            db.rollback()
            logger.exception("Dispatch failed for order %s", order_id)
        finally:
            # create_next_driver_offer commits its own transaction; no order lock
            # should remain held between separate order iterations.
            if db.in_transaction():
                db.rollback()
    return stats


def dispatch_tick(db: Session, *, now: datetime | None = None, sweep: DispatchSweep | None = None) -> dict:
    expired = process_expired_driver_offers(db, limit=settings.dispatch_batch_size, advance_to_next=False)
    counts = process_automatic_dispatch(db, now=now, sweep=sweep)
    return {"expired_handled": expired, **counts}
