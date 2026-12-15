"""Allow cash commission debt without invalidating a reserved payout.

Revision ID: 0030_wallet_reserve
"""
from alembic import op
import sqlalchemy as sa

revision = '0030_wallet_reserve'
down_revision = '0029_passenger_shared_pickup_location'
branch_labels = None
depends_on = None


def upgrade():
    # 0021 creates tables using current ORM, so a fresh DB may already omit it.
    bind = op.get_bind()
    names = {c['name'] for c in sa.inspect(bind).get_check_constraints('driver_wallets')}
    if 'driver_wallet_reserved_lte_balance' in names:
        op.drop_constraint('driver_wallet_reserved_lte_balance', 'driver_wallets', type_='check')


def downgrade():
    # Never delete or alter financial records to force an older constraint.
    bind = op.get_bind()
    invalid = bind.execute(sa.text('SELECT COUNT(*) FROM driver_wallets WHERE reserved_kopecks > 0 AND reserved_kopecks > balance_kopecks')).scalar_one()
    if invalid:
        raise RuntimeError('Reconcile existing reserves before restoring legacy constraint')
    op.create_check_constraint('driver_wallet_reserved_lte_balance', 'driver_wallets', 'reserved_kopecks = 0 OR reserved_kopecks <= balance_kopecks')
