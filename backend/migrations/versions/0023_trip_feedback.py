from alembic import op
import sqlalchemy as sa

revision = "0023_trip_feedback"
down_revision = "0022_driver_profile_photo"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("trip_feedback",
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("stars", sa.Integer(), nullable=True),
        sa.Column("message", sa.String(1500), nullable=True),
        sa.CheckConstraint("stars BETWEEN 1 AND 5", name="ck_trip_feedback_stars"),
    )


def downgrade():
    op.drop_table("trip_feedback")
