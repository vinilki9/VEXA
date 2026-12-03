from alembic import op
import sqlalchemy as sa

revision = "0028_dispatch_heartbeat"
down_revision = "0027_order_lookup_indexes"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("dispatch_heartbeats",
        sa.Column("worker_id", sa.String(128), primary_key=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("healthy", sa.Boolean(), nullable=False))
    op.create_index("ix_dispatch_heartbeats_seen_at", "dispatch_heartbeats", ["seen_at"])


def downgrade():
    op.drop_index("ix_dispatch_heartbeats_seen_at", table_name="dispatch_heartbeats")
    op.drop_table("dispatch_heartbeats")
