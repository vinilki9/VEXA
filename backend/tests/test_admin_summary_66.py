"""Actual aggregate endpoint tested with recording query/session objects.

SQL filtering/aggregation is additionally checked on a SQLite fixture; these
checks do not substitute for SQLAlchemy and PostgreSQL integration.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock


class AdminSummaryTests(unittest.TestCase):
    def load(self, rows):
        path = Path(__file__).resolve().parents[1] / "app" / "platform_admin_orders.py"
        fn = next(node for node in ast.parse(path.read_text()).body if getattr(node, "name", "") == "platform_order_summary")
        fn.decorator_list.clear()
        fn.args.defaults.clear()
        for arg in fn.args.args:
            arg.annotation = None
        query = MagicMock()
        scope = {"platform_order_query": MagicMock(return_value=query), "Order": MagicMock(),
                 "TripFeedback": MagicMock(), "func": MagicMock()}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), scope)
        db = MagicMock()
        db.execute.return_value.all.return_value = rows
        return scope, db

    def test_summary_is_not_limited_to_a_list_page(self):
        scope, db = self.load([SimpleNamespace(status="new", total=7, waiting=2),
                              SimpleNamespace(status="assigned", total=3, waiting=1),
                              SimpleNamespace(status="completed", total=150, waiting=4)])
        result = scope["platform_order_summary"]("city", None, "", False, "", db)
        self.assertEqual(result["total"], 160)
        self.assertEqual(result["searching"], 7)
        self.assertEqual(result["active"], 3)
        self.assertEqual(result["completed"], 150)
        self.assertEqual(result["waiting_support"], 7)

    def test_filters_are_forwarded_to_same_query_as_list(self):
        scope, db = self.load([])
        self.assertEqual(scope["platform_order_summary"]("city", "branch", "accepted", True, "N1", db)["total"], 0)
        scope["platform_order_query"].assert_called_once_with("city", "branch", "accepted", True, "N1")
