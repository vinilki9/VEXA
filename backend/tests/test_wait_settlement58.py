from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime, timezone
from decimal import Decimal
from app.trip_finance54 import finalize_waiting

def test_wait_snapshot_and_retry():
    order = SimpleNamespace(id=1,status="arrived",wait_free_minutes_snapshot=Decimal("3"),wait_rate_snapshot=1000,waiting_final_seconds=None,waiting_charge_kopecks=0,price_kopecks=50000,price_rub=500)
    with patch("app.trip_finance54.waiting_elapsed", return_value=420):
        finalize_waiting(None,order,datetime.now(timezone.utc))
        finalize_waiting(None,order,datetime.now(timezone.utc))
    assert (order.price_kopecks,order.waiting_charge_kopecks,order.price_rub)==(54000,4000,540)

def test_legacy_no_charge():
    order = SimpleNamespace(status="arrived",wait_free_minutes_snapshot=None,waiting_final_seconds=None,price_kopecks=50000)
    finalize_waiting(None,order,datetime.now(timezone.utc))
    assert order.price_kopecks==50000
