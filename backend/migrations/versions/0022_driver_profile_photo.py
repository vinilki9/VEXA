"""Private profile photos and passenger-facing name. Additive migration; no change to orders or wallets."""
from alembic import op
import sqlalchemy as sa

revision = "0022_driver_profile_photo"
down_revision = "0021_wallet_foundation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "driver_public_profiles",
        sa.Column("driver_user_id", sa.Uuid(), sa.ForeignKey("driver_profiles.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("jpeg", sa.LargeBinary(), nullable=True),
        sa.Column("display_name", sa.String(80), nullable=True),
    )


def downgrade():
    # Export photos first if they need to be retained; this table contains only public names and photos.
    op.drop_table("driver_public_profiles")
