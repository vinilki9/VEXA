"""Verify the new migration against old and already-current SQLite test schemas."""
import importlib
import unittest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text, inspect

migration = importlib.import_module('migrations.versions.0030_wallet_reserve_safety')

class MigrationTests(unittest.TestCase):
    def test_old_constraint_is_removed_without_data_loss(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.execute(text('''CREATE TABLE driver_wallets (
              driver_user_id VARCHAR PRIMARY KEY, balance_kopecks BIGINT NOT NULL,
              reserved_kopecks BIGINT NOT NULL,
              CONSTRAINT driver_wallet_reserved_nonnegative CHECK (reserved_kopecks >= 0),
              CONSTRAINT driver_wallet_reserved_lte_balance CHECK (reserved_kopecks = 0 OR reserved_kopecks <= balance_kopecks))'''))
            conn.execute(text("INSERT INTO driver_wallets VALUES ('test',90000,90000)"))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                migration.upgrade()  # fresh/current schema: harmless no-op
            self.assertEqual(conn.execute(text('SELECT balance_kopecks,reserved_kopecks FROM driver_wallets')).one(), (90000,90000))
            conn.execute(text('UPDATE driver_wallets SET balance_kopecks=80000'))
            self.assertEqual(conn.execute(text('SELECT balance_kopecks,reserved_kopecks FROM driver_wallets')).one(), (80000,90000))
            names = {c['name'] for c in inspect(conn).get_check_constraints('driver_wallets')}
            self.assertEqual(names, {'driver_wallet_reserved_nonnegative'})
