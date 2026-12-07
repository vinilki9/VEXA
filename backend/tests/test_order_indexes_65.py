"""Execute migration operations against SQLite with a minimal Alembic adapter.

The adapter supports only the index operations in this migration. PostgreSQL
and the real Alembic runner still require integration validation.
"""
import ast
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest


class OrderIndexTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("create table orders(id integer primary key, passenger_user_id int, created_at int, status text)")
        self.db.executemany("insert into orders values(?,?,?,?)", [(i, 1, i, "completed") for i in range(1,151)] + [(151, 2, 200, "assigned"), (0, 1, 0, "accepted")])
        self.scope = {"sa": SimpleNamespace(text=lambda sql: sql), "op": self}
        path = Path(__file__).resolve().parents[1] / "migrations/versions/0027_order_lookup_indexes.py"
        body = [node for node in ast.parse(path.read_text()).body if not isinstance(node, (ast.Import, ast.ImportFrom))]
        exec(compile(ast.Module(body=body, type_ignores=[]), str(path), "exec"), self.scope)

    def create_index(self, name, table, columns, **kwargs):
        statement = "CREATE INDEX " + name + " ON " + table + " (" + ",".join(columns) + ")"
        if kwargs.get("sqlite_where"):
            statement += " WHERE " + kwargs["sqlite_where"]
        self.db.execute(statement)

    def drop_index(self, name, **kwargs):
        self.db.execute("DROP INDEX " + name)

    def test_active_lookup_uses_partial_index_and_preserves_data(self):
        self.scope["upgrade"]()
        sql = "select id from orders where passenger_user_id=? and " + self.scope["ACTIVE"] + " order by created_at desc,id desc limit 1"
        self.assertEqual(self.db.execute(sql, (1,)).fetchone(), (0,))
        plan = str(self.db.execute("EXPLAIN QUERY PLAN " + sql, (1,)).fetchall())
        self.assertIn("ix_orders_passenger_active_created", plan)
        self.assertEqual(self.db.execute("select count(*) from orders").fetchone()[0], 152)

    def test_downgrade_removes_only_indexes(self):
        self.scope["upgrade"]()
        self.scope["downgrade"]()
        self.assertEqual(list(self.db.execute("PRAGMA index_list(orders)")), [])
        self.assertEqual(self.db.execute("select count(*) from orders").fetchone()[0], 152)
