"""Ephemeral current driver route per order."""
from alembic import op
import sqlalchemy as sa
revision = '0038_live_route'
down_revision = '0037_tariff_permissions'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('order_live_routes',
        sa.Column('order_id', sa.Uuid(), sa.ForeignKey('orders.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('driver_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('points', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))

def downgrade():
    op.drop_table('order_live_routes')
