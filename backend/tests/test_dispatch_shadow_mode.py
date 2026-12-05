from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock

from fastapi import HTTPException

from app.dispatch_engine import evaluate_shadow_assignment, process_automatic_dispatch


def test_shadow_evaluation_records_candidate_without_creating_offer(monkeypatch):
    order = SimpleNamespace(id=uuid4(), city_id=uuid4(), branch_id=None)
    driver = SimpleNamespace(user_id=uuid4())
    vehicle = SimpleNamespace(id=uuid4())
    db = MagicMock()
    db.scalars.return_value.all.return_value = []
    db.scalar.return_value = None
    monkeypatch.setattr(
        "app.dispatch_engine.get_available_driver_candidates",
        lambda **kwargs: [(1250.0, -4.9, str(driver.user_id), driver, vehicle)],
    )

    result = evaluate_shadow_assignment(db, order, datetime.now(timezone.utc))

    decision = db.add.call_args.args[0]
    assert result["candidate_found"] is True
    assert result["candidate_count"] == 1
    assert decision.candidate_driver_user_id == driver.user_id
    assert decision.candidate_vehicle_id == vehicle.id
    assert decision.distance_meters == 1250
    assert decision.status == "candidate_found"
    db.flush.assert_called_once()
    db.commit.assert_not_called()


def test_shadow_evaluation_records_missing_gps_as_no_candidate(monkeypatch):
    order = SimpleNamespace(id=uuid4(), city_id=uuid4(), branch_id=None)
    db = MagicMock()
    db.scalars.return_value.all.return_value = []
    db.scalar.return_value = None

    def missing_gps(**kwargs):
        raise HTTPException(409, "У заказа отсутствуют GPS-координаты подачи")

    monkeypatch.setattr("app.dispatch_engine.get_available_driver_candidates", missing_gps)
    result = evaluate_shadow_assignment(db, order, datetime.now(timezone.utc))

    decision = db.add.call_args.args[0]
    assert result["candidate_found"] is False
    assert result["candidate_count"] == 0
    assert decision.status == "no_candidate"
    assert "GPS" in decision.reason


def test_shadow_worker_does_not_send_driver_offer(monkeypatch):
    now = datetime.now(timezone.utc)
    order = SimpleNamespace(
        id=uuid4(),
        status="new",
        driver_user_id=None,
        city_id=uuid4(),
        branch_id=None,
        created_at=now,
        updated_at=now,
    )
    db = MagicMock()
    db.execute.return_value.all.return_value = [(order.id, order.created_at)]
    db.scalar.return_value = order
    db.in_transaction.return_value = False
    shadow_eval = MagicMock(return_value={"candidate_found": True, "candidate_count": 2})
    offer = MagicMock(return_value={"offered": True})
    monkeypatch.setattr("app.dispatch_engine.get_effective_dispatcher_automation", lambda *args, **kwargs: {
        "enabled": True,
        "shadow_mode": True,
    })
    monkeypatch.setattr("app.dispatch_engine.evaluate_shadow_assignment", shadow_eval)
    monkeypatch.setattr("app.dispatch_engine.create_next_driver_offer", offer)

    result = process_automatic_dispatch(db, limit=10, now=now)

    assert result["shadow_evaluated"] == 1
    assert result["shadow_candidate_found"] == 1
    assert result["offered"] == 0
    shadow_eval.assert_called_once()
    offer.assert_not_called()
    db.commit.assert_called_once()

def test_driver_rejection_path_respects_shadow_mode(monkeypatch):
    from app.driver_api import _advance_after_driver_offer

    order = SimpleNamespace(
        id=uuid4(),
        status="accepted",
        driver_user_id=None,
        city_id=uuid4(),
        branch_id=None,
        created_at=datetime.now(timezone.utc),
    )
    db = MagicMock()
    db.scalar.return_value = order
    shadow_eval = MagicMock(return_value={
        "candidate_found": True,
        "candidate_count": 3,
        "decision_id": str(uuid4()),
    })
    offer = MagicMock(return_value={"offered": True})
    monkeypatch.setattr("app.driver_api.get_effective_dispatcher_automation", lambda *args, **kwargs: {
        "enabled": True,
        "shadow_mode": True,
    })
    monkeypatch.setattr("app.dispatch_engine.evaluate_shadow_assignment", shadow_eval)
    monkeypatch.setattr("app.driver_api.create_next_driver_offer", offer)

    result = _advance_after_driver_offer(db, order.id)

    assert result["shadow_mode"] is True
    assert result["candidate_found"] is True
    assert result["offered"] is False
    shadow_eval.assert_called_once()
    offer.assert_not_called()
    db.commit.assert_called_once()
