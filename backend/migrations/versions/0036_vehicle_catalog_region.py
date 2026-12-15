"""Per-city catalogue selection; existing individual approvals remain unchanged."""
from alembic import op
import sqlalchemy as sa
revision = '0036_vehicle_catalog_region'
down_revision = '0035_vehicle_catalog'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('cities', sa.Column('vehicle_catalog_region', sa.String(16), nullable=True))
    op.create_check_constraint('ck_city_vehicle_catalog_region', 'cities', "vehicle_catalog_region IN ('moscow','russia')")

def downgrade():
    op.drop_constraint('ck_city_vehicle_catalog_region', 'cities', type_='check')
    op.drop_column('cities', 'vehicle_catalog_region')
