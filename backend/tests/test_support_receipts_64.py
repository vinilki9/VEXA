"""Actual support handlers exercised with a recording session, no external services.

This does not test SQLAlchemy/PostgreSQL locking. See the migration and phone
verification steps in START_FIX64_RU.md.
"""
import ast
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock


class Rejected(Exception):
    pass


class Feedback(SimpleNamespace):
    stars = message = reply = message_at = reply_at = None
    reply_seen = False


class SupportReceiptTests(unittest.TestCase):
    def setUp(self):
        self.row = None
        self.exchanges = []
        self.order = SimpleNamespace(id=1, status="completed")
        self.db = MagicMock()
        self.db.scalar.side_effect = lambda _: self.order
        self.db.get.side_effect = lambda *_: self.row
        self.db.add.side_effect = self.add
        self.scope = dict(
            TripFeedback=Feedback, SupportExchange=SimpleNamespace,
            Order=MagicMock(), select=MagicMock(), HTTPException=Rejected,
            datetime=datetime, timezone=timezone,
            feedback_data=lambda *_: {"turn": len(self.exchanges)},
            passenger_feedback=lambda *_: None,
            get_dispatcher_profile=MagicMock(), ensure_order_access=MagicMock(),
        )
        self.load("trip_feedback.py", ["save_feedback", "mark_feedback_read"])
        self.load("dispatch_order_api.py", ["reply_to_feedback"])

    def add(self, value):
        if isinstance(value, Feedback):
            self.row = value
        else:
            self.exchanges.append(value)

    def load(self, filename, names):
        path = Path(__file__).resolve().parents[1] / "app" / filename
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef) and node.name in names:
                node.decorator_list.clear()
                node.args.defaults.clear()
                for arg in node.args.args:
                    arg.annotation = None
                exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), self.scope)

    def ask(self, turn, message):
        return self.scope["save_feedback"](1, SimpleNamespace(turn=turn, message=message, stars=None),
                                            SimpleNamespace(id=2), self.db)

    def reply(self, turn, message, reply):
        return self.scope["reply_to_feedback"](1, SimpleNamespace(turn=turn, message=message, reply=reply),
                                               SimpleNamespace(id=3), self.db)

    def read(self, turn):
        return self.scope["mark_feedback_read"](1, SimpleNamespace(turn=turn),
                                                SimpleNamespace(id=2), self.db)

    def test_retries_preserve_timestamp_and_seen_state(self):
        self.ask(0, "Вопрос")
        message_at = self.row.message_at
        self.ask(0, "Вопрос")
        self.assertEqual(self.row.message_at, message_at)
        self.reply(0, "Вопрос", "Ответ")
        reply_at = self.row.reply_at
        self.assertFalse(self.row.reply_seen)
        self.read(0)
        self.reply(0, "Вопрос", "Ответ")
        self.assertTrue(self.row.reply_seen)
        self.assertEqual(self.row.reply_at, reply_at)

    def test_followup_keeps_previous_exchange_and_resets_receipt(self):
        self.ask(0, "А")
        self.reply(0, "А", "Б")
        old_time = self.row.reply_at
        self.read(0)
        self.ask(1, "В")
        self.assertEqual(len(self.exchanges), 1)
        self.assertEqual(self.exchanges[0].reply_at, old_time)
        self.assertEqual(self.exchanges[0].message, "А")
        self.assertIsNone(self.row.reply_at)
        self.assertFalse(self.row.reply_seen)
        self.reply(1, "В", "Г")
        with self.assertRaises(Rejected) as caught:
            self.read(0)
        self.assertEqual(caught.exception.args[0], 409)
        self.assertFalse(self.row.reply_seen)
        self.read(1)
        self.assertTrue(self.row.reply_seen)

    def test_read_requires_an_existing_answer(self):
        self.ask(0, "Вопрос")
        with self.assertRaises(Rejected) as caught:
            self.read(0)
        self.assertEqual(caught.exception.args[0], 409)

    def test_read_requires_an_accessible_order(self):
        self.order = None
        with self.assertRaises(Rejected) as caught:
            self.read(0)
        self.assertEqual(caught.exception.args[0], 404)

    def test_rating_alone_does_not_create_a_waiting_message(self):
        self.scope["save_feedback"](1, SimpleNamespace(turn=None, message=None, stars=5),
                                      SimpleNamespace(id=2), self.db)
        self.assertEqual(self.row.stars, 5)
        self.assertIsNone(self.row.message_at)
        self.assertIsNone(self.row.message)
