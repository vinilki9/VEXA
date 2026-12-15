"""Allow cash commission after an already reserved payout; preserve all data."""
from alembic import op
import sqlalchemy as sa

revision = "0030_wallet_reserve_safety"
down_revision = "0029_passenger_shared_pickup_location"
branch_labels = None
depends_on = None


def upgrade():
    # 0021 uses live model tables, so a fresh install may already lack this constraint.
    checks = sa.inspect(op.get_bind()).get_check_constraints("driver_wallets")
    if any(c["name"] == "driver_wallet_reserved_lte_balance" for c in checks):
        with op.batch_alter_table("driver_wallets") as batch:
            batch.drop_constraint("driver_wallet_reserved_lte_balance", type_="check")


def downgrade():
    raise RuntimeError("Reconcile outstanding payouts and restore from a verified backup before rollback")
