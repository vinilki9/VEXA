"""Pure heartbeat policy and actual persistence function with a recording session."""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock


class Pulse(SimpleNamespace):
    last_success_at = None


class DispatchMonitoringTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "app" / "dispatch_monitoring.py"
        body = [node for node in ast.parse(path.read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name in ("utc", "describe_automation", "record_heartbeat")]
        for node in body:
            node.returns = None
            for arg in node.args.args:
                arg.annotation = None
        self.scope = {"datetime": datetime, "timezone": timezone, "DispatchHeartbeat": Pulse}
        exec(compile(ast.Module(body=body, type_ignores=[]), str(path), "exec"), self.scope)
        self.now = datetime(2026,12,1,0,0,tzinfo=timezone.utc)

    def state(self, rows):
        return self.scope["describe_automation"](rows, self.now, 120)

    def pulse(self, seconds, healthy=True):
        return Pulse(seen_at=self.now-timedelta(seconds=seconds), healthy=healthy)

    def test_empty_is_unknown(self):
        self.assertEqual(self.state([])["state"], "unknown")

    def test_freshness_boundary(self):
        self.assertEqual(self.state([self.pulse(120)])["state"], "ok")
        self.assertEqual(self.state([self.pulse(121)])["state"], "stale")

    def test_future_timestamp_does_not_prove_health(self):
        self.assertEqual(self.state([self.pulse(-1)])["fresh_workers"], 0)

    def test_failed_tick_is_degraded(self):
        self.assertEqual(self.state([self.pulse(1,False)])["state"], "degraded")

    def test_one_healthy_worker_can_cover_another_worker(self):
        self.assertEqual(self.state([self.pulse(1,False),self.pulse(2)])["state"], "ok")

    def test_sqlite_naive_time_is_utc(self):
        pulse = self.pulse(60)
        pulse.seen_at = pulse.seen_at.replace(tzinfo=None)
        self.assertEqual(self.state([pulse])["state"], "ok")

    def test_failed_tick_preserves_last_success(self):
        db = MagicMock()
        row = Pulse(worker_id="worker", last_success_at=self.now-timedelta(seconds=5))
        db.get.return_value = row
        old_success = row.last_success_at
        self.scope["record_heartbeat"](db,"worker",False,self.now)
        self.assertEqual(row.last_success_at,old_success)
        self.assertFalse(row.healthy)
        self.assertEqual(row.seen_at,self.now)
        db.commit.assert_called_once()

    def test_first_success_initializes_last_success(self):
        db = MagicMock()
        db.get.return_value = None
        self.scope["record_heartbeat"](db,"worker",True,self.now)
        row = db.add.call_args.args[0]
        self.assertEqual(row.last_success_at,self.now)
        self.assertTrue(row.healthy)


class WorkerErrorAccountingTests(unittest.TestCase):
    def run_tick(self, failure):
        path = Path(__file__).resolve().parents[1] / "app" / "dispatch_engine.py"
        fn = next(node for node in ast.parse(path.read_text()).body
                  if getattr(node, "name", "") == "process_automatic_dispatch")
        fn.decorator_list.clear()
        fn.returns = None
        for arg in fn.args.args + fn.args.kwonlyargs:
            arg.annotation = None
        class Conflict(Exception):
            pass
        class HttpError(Exception):
            pass
        now = datetime(2026,12,1,tzinfo=timezone.utc)
        error = Conflict() if failure == "concurrency" else RuntimeError("failed") if failure else None
        offer = MagicMock(side_effect=error) if error else MagicMock(return_value={"offered": True})
        scope = dict(datetime=datetime, timezone=timezone, settings=SimpleNamespace(
            dispatch_batch_size=100, dispatch_search_timeout_seconds=180), select=MagicMock(),
            and_=MagicMock(), or_=MagicMock(), exists=MagicMock(), Order=MagicMock(),
            DriverOrderOffer=SimpleNamespace(id=MagicMock(), order_id=MagicMock(), status=MagicMock(),
                expires_at=now + timedelta(seconds=5)), OrderStatusHistory=MagicMock(), IntegrityError=Conflict,
            HTTPException=HttpError, normalize_datetime=lambda value: value,
            get_effective_dispatcher_automation=lambda db, city_id, branch_id, **kwargs: {"enabled": True},
            create_next_driver_offer=offer, logger=MagicMock())
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), scope)
        db = MagicMock()
        db.execute.return_value.all.return_value = [(1,now)]
        db.scalar.return_value = SimpleNamespace(status="accepted", driver_user_id=None, created_at=now, city_id=1, branch_id=None)
        db.in_transaction.return_value = False
        return scope["process_automatic_dispatch"](db,now=now), db

    def test_order_failure_is_reported_for_heartbeat(self):
        result, db = self.run_tick("error")
        self.assertEqual(result["failed"],1)
        db.rollback.assert_called_once()

    def test_expected_concurrency_conflict_is_a_retry(self):
        result, db = self.run_tick("concurrency")
        self.assertEqual(result["failed"],0)
        db.rollback.assert_called_once()

    def test_successful_offer_is_reported(self):
        result, _ = self.run_tick(None)
        self.assertEqual(result["offered"],1)
        self.assertEqual(result["failed"],0)
