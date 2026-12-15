"""Add manual driver onboarding queue; preserve existing accounts and wallet."""
from alembic import op
import sqlalchemy as sa
revision = '0031_driver_join'
down_revision = '0030_wallet_reserve'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('driver_join_applications',
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='RESTRICT'), primary_key=True),
        sa.Column('city_id', sa.Uuid(), sa.ForeignKey('cities.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('full_name', sa.String(160), nullable=False),
        sa.Column('payment_type', sa.String(32), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('note', sa.String(1000)),
        sa.Column('reviewed_by', sa.Uuid(), sa.ForeignKey('users.id', ondelete='RESTRICT')),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("payment_type IN ('self_employed','sole_proprietor','fleet_driver')", name='ck_driver_join_type'),
        sa.CheckConstraint("status IN ('new','reviewing','needs_info','approved','rejected')", name='ck_driver_join_status'))
    op.create_index('ix_driver_join_applications_status', 'driver_join_applications', ['status'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM driver_join_applications')).scalar_one():
        raise RuntimeError('Export and reconcile driver applications before downgrade')
    op.drop_table('driver_join_applications')
