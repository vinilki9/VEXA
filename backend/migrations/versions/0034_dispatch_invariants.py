"""Prevent overlapping active trips and parallel pending offers per order.
Existing conflicts stop the migration; never cancel or modify customer orders silently.
"""
from alembic import op
import sqlalchemy as sa
revision = "0034_dispatch_invariants"
down_revision = "0033_access_sessions"
branch_labels = None
depends_on = None
INDEXES = (
    ("uq_orders_active_driver", "orders", "driver_user_id", "driver_user_id IS NOT NULL AND status IN ('assigned','arrived','in_progress')"),
    ("uq_orders_active_vehicle", "orders", "vehicle_id", "vehicle_id IS NOT NULL AND status IN ('assigned','arrived','in_progress')"),
    ("uq_driver_order_offers_one_pending_per_order", "driver_order_offers", "order_id", "status = 'pending'"),
)

def upgrade():
    conn = op.get_bind()
    for name, table, column, predicate in INDEXES:
        if conn.execute(sa.text(f"SELECT 1 FROM {table} WHERE {predicate} GROUP BY {column} HAVING COUNT(*) > 1 LIMIT 1")).first():
            raise RuntimeError(f"Dispatch conflict: {name}; resolve existing duplicates before migration")
    for name, table, column, predicate in INDEXES:
        op.create_index(name, table, [column], unique=True, postgresql_where=sa.text(predicate), sqlite_where=sa.text(predicate))

def downgrade():
    for name, table, _, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
