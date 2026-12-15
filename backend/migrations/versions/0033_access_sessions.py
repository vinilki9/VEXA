"""Add revocable access sessions, without touching orders or wallet."""
from alembic import op
import sqlalchemy as sa
revision = "0033_access_sessions"
down_revision = "0032_merge_wallet_own_api"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("access_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_access_sessions_owner", "access_sessions", ["user_id", "role", "expires_at"])

def downgrade():
    op.drop_table("access_sessions")
