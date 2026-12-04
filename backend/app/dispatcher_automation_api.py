from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Branch,
    City,
    DispatcherAutomationChangeHistory,
    DispatcherAutomationSettings,
    DispatchShadowDecision,
    DynamicPricingApproval,
    Order,
    DispatcherProfile,
    User,
)
from app.security import get_current_dispatcher


router = APIRouter(
    prefix="/api/v1/dispatch/automation",
    tags=["Dispatcher Automation"],
)


def _profile(db: Session, user: User) -> DispatcherProfile:
    profile = db.get(DispatcherProfile, user.id)
    if profile is None or not profile.is_active:
        raise HTTPException(403, "Доступ диспетчера запрещён")
    if profile.role == "dispatcher":
        branch = db.get(Branch, profile.branch_id) if profile.branch_id else None
        if branch is None or not branch.is_active:
            raise HTTPException(403, "Филиал диспетчера недоступен")
    elif profile.role != "chief_dispatcher":
        raise HTTPException(403, "Недостаточно прав")
    return profile


def _resolve_scope(
    db: Session,
    profile: DispatcherProfile,
    city_id: UUID | None,
    branch_id: UUID | None,
):
    if profile.role == "dispatcher":
        branch = db.get(Branch, profile.branch_id)
        if city_id is not None and city_id != branch.city_id:
            raise HTTPException(404, "Настройки автоматизации не найдены")
        if branch_id is not None and branch_id != branch.id:
            raise HTTPException(404, "Настройки автоматизации не найдены")
        city_id, branch_id = branch.city_id, branch.id
    elif city_id is None:
        raise HTTPException(422, "Необходимо указать city_id")

    city = db.get(City, city_id)
    if city is None or not city.is_active:
        raise HTTPException(404, "Город не найден или отключён")
    branch = None
    if branch_id is not None:
        branch = db.get(Branch, branch_id)
        if branch is None or not branch.is_active or branch.city_id != city.id:
            raise HTTPException(404, "Филиал не найден в указанном городе")
    return city, branch


def get_effective_dispatcher_automation(
    db: Session,
    city_id: UUID,
    branch_id: UUID | None,
    lock: bool = False,
) -> dict:
    if lock:
        # Serialize quote approval with a concurrent city/branch mode update.
        db.scalar(
            select(City).where(City.id == city_id).with_for_update()
        )

    if branch_id is not None:
        branch_query = select(DispatcherAutomationSettings).where(
            DispatcherAutomationSettings.city_id == city_id,
            DispatcherAutomationSettings.branch_id == branch_id,
        )
        if lock:
            branch_query = branch_query.with_for_update()
        branch_setting = db.scalar(branch_query)
        if branch_setting is not None:
            return {
                "enabled": branch_setting.enabled,
                "shadow_mode": branch_setting.shadow_mode,
                "settings_id": branch_setting.id,
                "scope": "branch",
                "inherited": False,
            }

    city_query = select(DispatcherAutomationSettings).where(
        DispatcherAutomationSettings.city_id == city_id,
        DispatcherAutomationSettings.branch_id.is_(None),
    )
    if lock:
        city_query = city_query.with_for_update()
    city_setting = db.scalar(city_query)
    if city_setting is not None:
        return {
            "enabled": city_setting.enabled,
            "shadow_mode": city_setting.shadow_mode,
            "settings_id": city_setting.id,
            "scope": "city",
            "inherited": branch_id is not None,
        }

    # Backward-compatible default: preserve the existing automatic dispatch
    # and dynamic-pricing behavior until a chief dispatcher changes the mode.
    return {
        "enabled": True,
        "shadow_mode": False,
        "settings_id": None,
        "scope": "defaults",
        "inherited": True,
    }


class AutomationModeUpdate(BaseModel):
    enabled: bool
    shadow_mode: bool | None = None


@router.get("")
def get_automation_mode(
    city_id: UUID | None = None,
    branch_id: UUID | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    mode = get_effective_dispatcher_automation(
        db, city.id, branch.id if branch else None
    )
    return {
        **mode,
        "city_id": str(city.id),
        "branch_id": str(branch.id) if branch else None,
    }


@router.put("")
def update_automation_mode(
    payload: AutomationModeUpdate,
    city_id: UUID,
    branch_id: UUID | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    if profile.role != "chief_dispatcher":
        raise HTTPException(403, "Изменять режим автоматизации может только главный диспетчер")

    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    resolved_branch_id = branch.id if branch else None

    # Serialize concurrent creation/update for both city and branch scopes.
    db.scalar(select(City).where(City.id == city.id).with_for_update())
    query = select(DispatcherAutomationSettings).where(
        DispatcherAutomationSettings.city_id == city.id,
        DispatcherAutomationSettings.branch_id == resolved_branch_id
        if resolved_branch_id is not None
        else DispatcherAutomationSettings.branch_id.is_(None),
    ).with_for_update()
    setting = db.scalar(query)
    now = datetime.now(timezone.utc)

    if setting is None:
        setting = DispatcherAutomationSettings(
            city_id=city.id,
            branch_id=resolved_branch_id,
            enabled=payload.enabled,
            shadow_mode=bool(payload.shadow_mode),
            created_at=now,
            updated_at=now,
        )
        db.add(setting)
        action = "created"
        old_values = None
    else:
        old_values = {"enabled": setting.enabled, "shadow_mode": setting.shadow_mode}
        setting.enabled = payload.enabled
        if payload.shadow_mode is not None:
            setting.shadow_mode = payload.shadow_mode
        setting.updated_at = now
        action = "updated"

    db.flush()
    new_values = {"enabled": setting.enabled, "shadow_mode": setting.shadow_mode}
    db.add(
        DispatcherAutomationChangeHistory(
            settings_id=setting.id,
            city_id=city.id,
            branch_id=resolved_branch_id,
            changed_by_user_id=dispatcher.id,
            action=action,
            old_values=old_values,
            new_values=new_values,
            changed_at=now,
        )
    )

    # Turning automation on also resolves still-pending proposals in this
    # scope, except branches that explicitly override the city mode to manual.
    if payload.enabled:
        pending_query = select(DynamicPricingApproval).where(
            DynamicPricingApproval.city_id == city.id,
            DynamicPricingApproval.status == "pending",
            DynamicPricingApproval.expires_at > now,
        ).with_for_update()
        if resolved_branch_id is not None:
            pending_query = pending_query.where(
                DynamicPricingApproval.branch_id == resolved_branch_id
            )
        pending_approvals = db.scalars(pending_query).all()
        for approval in pending_approvals:
            effective_mode = get_effective_dispatcher_automation(
                db,
                approval.city_id,
                approval.branch_id,
            )
            if not effective_mode["enabled"]:
                continue
            metadata = {
                "approval_id": str(approval.id),
                "status": "approved",
                "decision_source": "automation",
                "decided_at": now.isoformat(),
                "automation_settings_id": (
                    str(effective_mode["settings_id"])
                    if effective_mode["settings_id"] else None
                ),
            }
            approval.status = "approved"
            approval.decision_source = "automation"
            approval.decided_at = now
            approval.quote = {
                **approval.quote,
                "dynamic_pricing_approval": metadata,
                "dynamic_pricing_breakdown": {
                    **(approval.quote.get("dynamic_pricing_breakdown") or {}),
                    "approval": metadata,
                },
            }

    db.commit()
    db.refresh(setting)
    return {
        "success": True,
        "message": "Режим автоматизации сохранён",
        "enabled": setting.enabled,
        "shadow_mode": setting.shadow_mode,
        "scope": "branch" if branch else "city",
        "inherited": False,
        "city_id": str(city.id),
        "branch_id": str(branch.id) if branch else None,
    }


@router.get("/history")
def get_automation_mode_history(
    city_id: UUID | None = None,
    branch_id: UUID | None = None,
    limit: int = 50,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    query = select(DispatcherAutomationChangeHistory).where(
        DispatcherAutomationChangeHistory.city_id == city.id
    )
    if profile.role == "dispatcher":
        query = query.where(
            DispatcherAutomationChangeHistory.branch_id == branch.id
        )
    elif branch is not None:
        query = query.where(
            DispatcherAutomationChangeHistory.branch_id == branch.id
        )
    rows = db.scalars(
        query.order_by(DispatcherAutomationChangeHistory.changed_at.desc()).limit(
            max(1, min(limit, 100))
        )
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "action": row.action,
                "old_values": row.old_values,
                "new_values": row.new_values,
                "changed_by_user_id": str(row.changed_by_user_id),
                "changed_at": row.changed_at.isoformat(),
                "scope": "branch" if row.branch_id else "city",
            }
            for row in rows
        ]
    }


@router.get("/shadow-decisions")
def list_shadow_decisions(
    city_id: UUID | None = None,
    branch_id: UUID | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    query = (
        select(DispatchShadowDecision, Order.public_number, User.username)
        .join(Order, Order.id == DispatchShadowDecision.order_id)
        .outerjoin(User, User.id == DispatchShadowDecision.candidate_driver_user_id)
        .where(DispatchShadowDecision.city_id == city.id)
    )
    if profile.role == "dispatcher":
        query = query.where(DispatchShadowDecision.branch_id == branch.id)
    elif branch is not None:
        query = query.where(DispatchShadowDecision.branch_id == branch.id)
    rows = db.execute(
        query.order_by(DispatchShadowDecision.evaluated_at.desc()).limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "order_id": str(row.order_id),
                "public_number": public_number,
                "order_status": order_status,
                "status": row.status,
                "candidate_driver_user_id": str(row.candidate_driver_user_id) if row.candidate_driver_user_id else None,
                "candidate_driver_username": username,
                "candidate_vehicle_id": str(row.candidate_vehicle_id) if row.candidate_vehicle_id else None,
                "distance_meters": row.distance_meters,
                "candidate_count": row.candidate_count,
                "reason": row.reason,
                "evaluated_at": row.evaluated_at.isoformat(),
            }
            for row, public_number, username in [
                (record, number, name)
                for record, number, name in rows
            ]
            for order_status in [db.get(Order, record.order_id).status]
        ]
    }


@router.get("/branches")
def list_automation_branches(
    city_id: UUID,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    if profile.role != "chief_dispatcher":
        raise HTTPException(403, "Список филиалов доступен главному диспетчеру")
    city = db.get(City, city_id)
    if city is None or not city.is_active:
        raise HTTPException(404, "Город не найден или отключён")
    branches = db.scalars(
        select(Branch)
        .where(Branch.city_id == city.id, Branch.is_active.is_(True))
        .order_by(Branch.name)
    ).all()
    return {
        "items": [
            {"id": str(branch.id), "name": branch.name}
            for branch in branches
        ]
    }


class PriceApprovalDecision(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    reason: str | None = Field(default=None, max_length=500)


@router.get("/price-approvals")
def list_dynamic_pricing_approvals(
    city_id: UUID | None = None,
    branch_id: UUID | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    query = select(DynamicPricingApproval).where(
        DynamicPricingApproval.city_id == city.id,
        DynamicPricingApproval.status == "pending",
        DynamicPricingApproval.expires_at > datetime.now(timezone.utc),
    )
    if profile.role == "dispatcher":
        query = query.where(DynamicPricingApproval.branch_id == branch.id)
    elif branch is not None:
        query = query.where(DynamicPricingApproval.branch_id == branch.id)

    rows = db.scalars(
        query.order_by(DynamicPricingApproval.created_at.asc()).limit(100)
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "city_id": str(row.city_id),
                "branch_id": str(row.branch_id),
                "status": row.status,
                "pickup_address": row.request_fingerprint.get("pickup_address"),
                "destination_address": row.request_fingerprint.get("destination_address"),
                "tariff_id": row.request_fingerprint.get("tariff_id"),
                "dynamic_pricing_multiplier": row.quote.get("dynamic_pricing_multiplier"),
                "fare_dynamic_adjustment_kopecks": row.quote.get("fare_dynamic_adjustment_kopecks"),
                "base_price_kopecks": row.quote.get("price_kopecks", 0) - row.quote.get("fare_dynamic_adjustment_kopecks", 0),
                "proposed_price_kopecks": row.quote.get("price_kopecks"),
                "dynamic_pricing_breakdown": row.quote.get("dynamic_pricing_breakdown"),
                "created_at": row.created_at.isoformat(),
                "expires_at": row.expires_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.post("/price-approvals/{approval_id}/decision")
def decide_dynamic_pricing_approval(
    approval_id: UUID,
    payload: PriceApprovalDecision,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    approval = db.scalar(
        select(DynamicPricingApproval)
        .where(DynamicPricingApproval.id == approval_id)
        .with_for_update()
    )
    if approval is None:
        raise HTTPException(404, "Предложение цены не найдено")
    if profile.role == "dispatcher" and approval.branch_id != profile.branch_id:
        raise HTTPException(404, "Предложение цены не найдено")
    if profile.role == "chief_dispatcher":
        branch = db.get(Branch, approval.branch_id)
        if branch is None or branch.city_id != approval.city_id:
            raise HTTPException(409, "Филиал предложения больше не доступен")

    now = datetime.now(timezone.utc)
    expires_at = approval.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if approval.status != "pending":
        raise HTTPException(409, "Предложение уже обработано")
    if expires_at <= now:
        approval.status = "expired"
        db.commit()
        raise HTTPException(409, "Срок предложения истёк. Пассажиру нужно пересчитать стоимость.")

    approval.status = "approved" if payload.decision == "approve" else "rejected"
    approval.decision_source = "dispatcher"
    approval.decided_by_user_id = dispatcher.id
    approval.decision_reason = (payload.reason or "").strip() or None
    approval.decided_at = now
    approval_metadata = {
        "approval_id": str(approval.id),
        "status": approval.status,
        "decision_source": "dispatcher",
        "decided_by_user_id": str(dispatcher.id),
        "decided_at": now.isoformat(),
        "reason": approval.decision_reason,
    }
    approval.quote = {
        **approval.quote,
        "dynamic_pricing_approval": approval_metadata,
        "dynamic_pricing_breakdown": {
            **(approval.quote.get("dynamic_pricing_breakdown") or {}),
            "approval": approval_metadata,
        },
    }
    db.commit()
    return {
        "success": True,
        "approval_id": str(approval.id),
        "status": approval.status,
        "message": "Коэффициент подтверждён" if approval.status == "approved" else "Коэффициент отклонён",
    }
