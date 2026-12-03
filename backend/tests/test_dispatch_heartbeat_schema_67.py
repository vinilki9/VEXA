"""Run this migration's table/index operations through a SQLite DDL adapter.

This verifies operation order and column names without the Alembic runtime.
"""
import ast
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest


class HeartbeatSchemaTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("create table orders(id integer primary key)")
        self.db.execute("insert into orders values(1)")
        path = Path(__file__).resolve().parents[1] / "migrations/versions/0028_dispatch_heartbeat.py"
        body = [node for node in ast.parse(path.read_text()).body
                if isinstance(node, ast.FunctionDef)]
        self.scope = {"op": self, "sa": SimpleNamespace(
            String=lambda _: "TEXT", DateTime=lambda **_: "TEXT", Boolean=lambda: "BOOLEAN",
            Column=lambda name, kind, **options: (name,kind,options))}
        exec(compile(ast.Module(body=body, type_ignores=[]), str(path), "exec"), self.scope)

    def create_table(self, name, *columns):
        definitions = []
        for column, kind, options in columns:
            definition = column + " " + kind
            if options.get("primary_key"):
                definition += " PRIMARY KEY NOT NULL"
            elif options.get("nullable") is False:
                definition += " NOT NULL"
            definitions.append(definition)
        self.db.execute("CREATE TABLE " + name + " (" + ",".join(definitions) + ")")

    def create_index(self, name, table, columns):
        self.db.execute("CREATE INDEX " + name + " ON " + table + " (" + ",".join(columns) + ")")

    def drop_index(self, name, **kwargs):
        self.db.execute("DROP INDEX " + name)

    def drop_table(self, name):
        self.db.execute("DROP TABLE " + name)

    def test_upgraded_table_can_retain_a_failed_tick_after_success(self):
        self.scope["upgrade"]()
        self.db.execute("insert into dispatch_heartbeats values(?,?,?,?)", ("worker","2026-12-01T00:00:00Z","2026-12-01T00:00:00Z",1))
        self.db.execute("update dispatch_heartbeats set seen_at=?,healthy=0 where worker_id=?",
                        ("2026-12-01T00:00:05Z","worker"))
        row = self.db.execute("select last_success_at,healthy from dispatch_heartbeats").fetchone()
        self.assertEqual(row,("2026-12-01T00:00:00Z",0))
        indexes = str(list(self.db.execute("PRAGMA index_list(dispatch_heartbeats)")))
        self.assertIn("ix_dispatch_heartbeats_seen_at",indexes)

    def test_downgrade_keeps_orders(self):
        self.scope["upgrade"]()
        self.scope["downgrade"]()
        self.assertEqual(self.db.execute("select id from orders").fetchone(),(1,))
        self.assertIsNone(self.db.execute("select name from sqlite_master where name='dispatch_heartbeats'").fetchone())
