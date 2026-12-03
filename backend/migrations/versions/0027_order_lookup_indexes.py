from alembic import op
import sqlalchemy as sa

revision = "0027_order_lookup_indexes"
down_revision = "0026_support_receipts"
branch_labels = None
depends_on = None
ACTIVE = "status IN ('new','accepted','assigned','arrived','in_progress')"


def upgrade():
    op.create_index("ix_orders_passenger_created_id", "orders",
                    ["passenger_user_id", "created_at", "id"])
    op.create_index("ix_orders_passenger_active_created", "orders",
                    ["passenger_user_id", "created_at", "id"],
                    postgresql_where=sa.text(ACTIVE), sqlite_where=sa.text(ACTIVE))


def downgrade():
    op.drop_index("ix_orders_passenger_active_created", table_name="orders")
    op.drop_index("ix_orders_passenger_created_id", table_name="orders")
