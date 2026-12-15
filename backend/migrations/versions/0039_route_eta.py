from alembic import op
import sqlalchemy as sa
revision = "0039_route_eta"
down_revision = "0038_live_route"
branch_labels = None
depends_on = None
def upgrade():
    op.add_column("order_live_routes", sa.Column("remaining_meters", sa.Float(), nullable=True))
    op.add_column("order_live_routes", sa.Column("eta_seconds", sa.Float(), nullable=True))
def downgrade():
    op.drop_column("order_live_routes", "eta_seconds")
    op.drop_column("order_live_routes", "remaining_meters")
