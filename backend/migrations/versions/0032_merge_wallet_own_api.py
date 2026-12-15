"""Merge the Wallet and OWN API migration branches without rewriting history."""
revision = "0032_merge_wallet_own_api"
down_revision = ("0030_wallet_reserve_safety", "0031_driver_join")
branch_labels = None
depends_on = None

def upgrade():
    pass

def downgrade():
    raise RuntimeError("Restore a verified backup instead of downgrading the merged financial schema")
