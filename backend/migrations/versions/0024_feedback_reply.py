from alembic import op
import sqlalchemy as sa

revision = "0024_feedback_reply"
down_revision = "0023_trip_feedback"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("trip_feedback", sa.Column("reply", sa.String(1500), nullable=True))


def downgrade():
    op.drop_column("trip_feedback", "reply")
