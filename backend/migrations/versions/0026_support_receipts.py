from alembic import op
import sqlalchemy as sa

revision = "0026_support_receipts"
down_revision = "0025_support_exchanges"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("trip_feedback", sa.Column("reply_seen", sa.Boolean(), nullable=False, server_default=sa.false()))
    for table in ("trip_feedback", "support_exchanges"):
        op.add_column(table, sa.Column("message_at", sa.DateTime(timezone=True), nullable=True))
        op.add_column(table, sa.Column("reply_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    for table in ("support_exchanges", "trip_feedback"):
        op.drop_column(table, "reply_at")
        op.drop_column(table, "message_at")
    op.drop_column("trip_feedback", "reply_seen")
