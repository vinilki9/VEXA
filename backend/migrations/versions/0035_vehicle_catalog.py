"""Vehicle details and explicit per-tariff admission. No implicit grants."""
from alembic import op
import sqlalchemy as sa
revision = '0035_vehicle_catalog'
down_revision = '0034_dispatch_invariants'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('vehicles', sa.Column('manufacture_year', sa.Integer(), nullable=True))
    op.add_column('tariffs', sa.Column('vehicle_approval_required', sa.Boolean(), server_default=sa.false(), nullable=False))
    for name, typ in [('vehicle_make',sa.String(80)),('vehicle_model',sa.String(80)),('vehicle_year',sa.Integer())]:
        op.add_column('driver_join_applications',sa.Column(name,typ,nullable=True))
    op.create_table('vehicle_tariff_approvals',
        sa.Column('vehicle_id',sa.Uuid(),sa.ForeignKey('vehicles.id',ondelete='CASCADE'),primary_key=True),
        sa.Column('tariff_id',sa.Uuid(),sa.ForeignKey('tariffs.id',ondelete='CASCADE'),primary_key=True),
        sa.Column('approved',sa.Boolean(),nullable=False),sa.Column('make',sa.String(80),nullable=False),
        sa.Column('model',sa.String(80),nullable=False),sa.Column('manufacture_year',sa.Integer(),nullable=False),
        sa.Column('vehicle_class',sa.String(80),nullable=False),sa.Column('updated_by',sa.Uuid(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))

def downgrade():
    op.drop_table('vehicle_tariff_approvals')
    for name in ('vehicle_year','vehicle_model','vehicle_make'): op.drop_column('driver_join_applications',name)
    op.drop_column('tariffs','vehicle_approval_required')
    op.drop_column('vehicles','manufacture_year')
