from alembic import op
import sqlalchemy as sa

revision = "0029_passenger_shared_pickup_location"
down_revision = "0028_dispatch_heartbeat"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "passenger_order_locations",
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("passenger_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("driver_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("accuracy_meters", sa.Float(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("latitude >= -90 AND latitude <= 90", name="passenger_order_locations_latitude_range"),
        sa.CheckConstraint("longitude >= -180 AND longitude <= 180", name="passenger_order_locations_longitude_range"),
        sa.CheckConstraint("accuracy_meters IS NULL OR accuracy_meters >= 0", name="passenger_order_locations_accuracy_nonnegative"),
    )
    op.create_index("ix_passenger_order_locations_passenger_user_id", "passenger_order_locations", ["passenger_user_id"])
    op.create_index("ix_passenger_order_locations_driver_user_id", "passenger_order_locations", ["driver_user_id"])
    op.create_index("ix_passenger_order_locations_driver_updated", "passenger_order_locations", ["driver_user_id", "updated_at"])


def downgrade():
    op.drop_index("ix_passenger_order_locations_driver_updated", table_name="passenger_order_locations")
    op.drop_index("ix_passenger_order_locations_driver_user_id", table_name="passenger_order_locations")
    op.drop_index("ix_passenger_order_locations_passenger_user_id", table_name="passenger_order_locations")
    op.drop_table("passenger_order_locations")
