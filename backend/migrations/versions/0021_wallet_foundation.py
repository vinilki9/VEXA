"""VEXA Wallet accounting and settlement profiles.

Revision ID: 0021_wallet_foundation
Revises: 0020_legal_history

Does not transfer real funds and never credits historical rides automatically.
"""
from alembic import op
import sqlalchemy as sa

revision = "0021_wallet_foundation"
down_revision = "0020_legal_history"
branch_labels = None
depends_on = None


def upgrade():
    # Existing original migrations used debt_change_kopecks, the ORM uses balance_change_kopecks.
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("driver_finance_transactions"):
        fields = {c["name"] for c in insp.get_columns("driver_finance_transactions")}
        if "debt_change_kopecks" in fields and "balance_change_kopecks" not in fields:
            op.alter_column("driver_finance_transactions", "debt_change_kopecks", new_column_name="balance_change_kopecks")
    # Table objects carry all constraints / indexes and are created in FK order.
    from app import organization_models  # noqa: F401
    from app.models import (DriverWallet, DriverWalletTransaction, DriverPayoutMethod,
                            DriverPayoutRequest, DriverSettlementProfile, TripPaymentConfirmation)
    for cls in (DriverWallet, DriverWalletTransaction, DriverPayoutMethod,
                DriverPayoutRequest, DriverSettlementProfile, TripPaymentConfirmation):
        cls.__table__.create(bind=bind, checkfirst=True)
    # One empty accounting wallet per pre-existing driver. No historical electronic
    # credits: require reconciliation with actual provider payment confirmations.
    op.execute(sa.text("""
        INSERT INTO driver_wallets(driver_user_id,city_id,branch_id,balance_kopecks,reserved_kopecks,created_at,updated_at)
        SELECT p.user_id,p.city_id,p.branch_id,0,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP
        FROM driver_profiles p WHERE NOT EXISTS
          (SELECT 1 FROM driver_wallets w WHERE w.driver_user_id=p.user_id)
    """))


def downgrade():
    # Financial data must not be destroyed accidentally during rollback.
    raise RuntimeError("VEXA Wallet migration rollback requires manual approved data-export and reconciliation")
