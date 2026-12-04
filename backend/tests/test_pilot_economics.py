from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock

from app.dispatch_driver_api import get_dispatch_pilot_economics


def _db_for_economics(*, completed=7, cancelled=2, no_driver=1, pending=2,
                      revenue=123456, commission=12345, trips=10,
                      active_drivers=4, online_drivers=2, working_drivers=2):
    city = SimpleNamespace(id=uuid4(), code="obolensk", name="Оболенск", is_active=True)
    profile = SimpleNamespace(role="chief_dispatcher", branch_id=None, is_active=True)
    finalized = completed + cancelled + no_driver
    order_totals = SimpleNamespace(
        total_orders=finalized + pending,
        completed_orders=completed,
        cancelled_orders=cancelled,
        no_driver_found_orders=no_driver,
        finalized_orders=finalized,
    )
    finance_totals = SimpleNamespace(
        accounted_completed_trips=trips,
        gross_revenue_kopecks=revenue,
        commission_kopecks=commission,
    )
    driver_totals = SimpleNamespace(active_drivers=active_drivers, online_drivers=online_drivers)
    day = SimpleNamespace(day=datetime(2026, 12, 1), revenue_kopecks=revenue, commission_kopecks=commission, trips=trips)
    hour = SimpleNamespace(hour=18, revenue_kopecks=revenue, commission_kopecks=commission, trips=trips)
    driver_id = uuid4()
    now = datetime.now(timezone.utc)
    shift = SimpleNamespace(
        id=uuid4(), driver_user_id=driver_id, started_at=now-timedelta(hours=2),
        ended_at=now-timedelta(minutes=30),
    )
    shift_rows = [(shift, "driver-one")]
    finance_rows = [
        SimpleNamespace(
            driver_user_id=driver_id, created_at=now-timedelta(hours=1),
            fare_kopecks=revenue // trips, commission_kopecks=commission // trips,
        )
        for _ in range(trips)
    ] if trips else []
    db = MagicMock()
    db.get.return_value = profile
    db.scalar.side_effect = [city, working_drivers]
    db.execute.side_effect = [
        SimpleNamespace(one=lambda: order_totals),
        SimpleNamespace(one=lambda: finance_totals),
        SimpleNamespace(all=lambda: [day]),
        SimpleNamespace(all=lambda: [hour]),
        SimpleNamespace(all=lambda: shift_rows),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: finance_rows)),
        SimpleNamespace(one=lambda: driver_totals),
    ]
    return db


def test_pilot_economics_returns_revenue_commission_and_conversion():
    db = _db_for_economics()
    result = get_dispatch_pilot_economics(
        city_code="obolensk", period_days=30,
        dispatcher=SimpleNamespace(id=uuid4()), db=db,
    )
    assert result["city"]["code"] == "obolensk"
    assert result["gross_revenue"] == {"kopecks": 123456, "rub": 1234.56}
    assert result["commission_accrued"] == {"kopecks": 12345, "rub": 123.45}
    assert result["orders"]["total"] == 12
    assert result["completion_rate_percent"] == 70.0
    assert result["drivers"]["utilization_percent"] == 50.0
    assert result["drivers"]["trips_per_working_driver"] == 5.0
    assert result["shift_metrics"]["shift_count"] == 1
    assert result["shift_metrics"]["active_shifts"] == 0
    assert result["shift_metrics"]["trips_with_shift"] == 10
    assert result["shift_metrics"]["trips_without_shift"] == 0
    assert result["driver_shift_performance"][0]["username"] == "driver-one"
    assert result["driver_shift_performance"][0]["trips"] == 10
    assert result["revenue_by_day"][0]["date"] == "2026-12-01"
    assert result["revenue_by_day"][0]["revenue"]["kopecks"] == 123456
    assert result["revenue_by_hour"][0]["hour"] == 18


def test_pilot_economics_uses_zero_when_denominators_are_empty():
    db = _db_for_economics(
        completed=0, cancelled=0, no_driver=0, pending=0,
        revenue=0, commission=0, trips=0,
        active_drivers=0, online_drivers=0, working_drivers=0,
    )
    result = get_dispatch_pilot_economics(
        city_code="obolensk", period_days=7,
        dispatcher=SimpleNamespace(id=uuid4()), db=db,
    )
    assert result["completion_rate_percent"] == 0.0
    assert result["drivers"]["utilization_percent"] == 0.0
    assert result["drivers"]["trips_per_working_driver"] == 0.0
    assert result["revenue_by_day"][0]["revenue"]["rub"] == 0.0
