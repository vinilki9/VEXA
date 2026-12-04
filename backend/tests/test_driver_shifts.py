from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.driver_api import DriverOnlineRequest, driver_shift_response, set_driver_online
from app.models import DriverShift


def _profile():
    return SimpleNamespace(city_id=uuid4(), branch_id=None)


def test_online_opens_a_shift(monkeypatch):
    driver = SimpleNamespace(id=uuid4())
    profile = _profile()
    locked_profile = SimpleNamespace(is_active=True, is_online=False)
    db = MagicMock()
    db.scalar.side_effect = [locked_profile, None]
    monkeypatch.setattr("app.driver_api.get_driver_profile", lambda _db, _driver: profile)

    result = set_driver_online(DriverOnlineRequest(is_online=True), driver, db)

    assert locked_profile.is_online is True
    assert result["is_online"] is True
    assert result["current_shift"]["is_active"] is True
    created_shift = db.add.call_args.args[0]
    assert isinstance(created_shift, DriverShift)
    assert created_shift.driver_user_id == driver.id
    assert created_shift.city_id == profile.city_id
    db.commit.assert_called_once()


def test_offline_closes_shift_only_when_no_active_orders(monkeypatch):
    driver = SimpleNamespace(id=uuid4())
    profile = _profile()
    locked_profile = SimpleNamespace(is_active=True, is_online=True)
    shift = SimpleNamespace(
        id=uuid4(),
        started_at=datetime.now(timezone.utc) - timedelta(hours=2),
        ended_at=None,
    )
    db = MagicMock()
    db.scalar.side_effect = [locked_profile, shift, 0]
    monkeypatch.setattr("app.driver_api.get_driver_profile", lambda _db, _driver: profile)

    result = set_driver_online(DriverOnlineRequest(is_online=False), driver, db)

    assert shift.ended_at is not None
    assert locked_profile.is_online is False
    assert result["current_shift"] is None
    db.commit.assert_called_once()


def test_driver_cannot_end_shift_with_active_order(monkeypatch):
    driver = SimpleNamespace(id=uuid4())
    profile = _profile()
    locked_profile = SimpleNamespace(is_active=True, is_online=True)
    shift = SimpleNamespace(ended_at=None)
    db = MagicMock()
    db.scalar.side_effect = [locked_profile, shift, 1]
    monkeypatch.setattr("app.driver_api.get_driver_profile", lambda _db, _driver: profile)

    with pytest.raises(HTTPException) as error:
        set_driver_online(DriverOnlineRequest(is_online=False), driver, db)

    assert error.value.status_code == 409
    assert shift.ended_at is None
    db.commit.assert_not_called()


def test_shift_response_calculates_elapsed_time():
    started = datetime.now(timezone.utc) - timedelta(minutes=90)
    shift = SimpleNamespace(
        id=uuid4(),
        started_at=started,
        ended_at=None,
    )
    result = driver_shift_response(shift)
    assert result["is_active"] is True
    assert 5390 <= result["duration_seconds"] <= 5410


def test_database_model_has_partial_unique_index_for_open_shift():
    indexes = {index.name: index for index in DriverShift.__table__.indexes}
    index = indexes["uq_driver_shifts_one_open_per_driver"]
    assert index.unique is True
    assert "ended_at IS NULL" in str(index.dialect_options["postgresql"]["where"])
