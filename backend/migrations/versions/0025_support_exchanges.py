from alembic import op
import sqlalchemy as sa

revision = "0025_support_exchanges"
down_revision = "0024_feedback_reply"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("support_exchanges",
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("turn", sa.Integer(), primary_key=True),
        sa.Column("message", sa.String(1500), nullable=False),
        sa.Column("reply", sa.String(1500), nullable=False),
    )


def downgrade():
    op.drop_table("support_exchanges")
