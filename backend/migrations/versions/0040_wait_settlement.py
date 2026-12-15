from alembic import op
import sqlalchemy as sa
revision = "0040_wait_settlement"
down_revision = "0039_route_eta"
branch_labels = None
depends_on = None
NEW = '(\n                fare_base_price_kopecks IS NULL\n                AND fare_distance_price_kopecks IS NULL\n                AND fare_time_price_kopecks IS NULL\n                AND fare_limit_adjustment_kopecks IS NULL\n                AND child_seat_surcharge_kopecks IS NULL\n                AND animal_transport_surcharge_kopecks IS NULL\n                AND cargo_vehicle_surcharge_kopecks IS NULL\n                AND cargo_loaders_surcharge_kopecks IS NULL\n                AND fare_dynamic_adjustment_kopecks IS NULL\n            )\n            OR\n            (\n                fare_base_price_kopecks IS NOT NULL\n                AND fare_dynamic_adjustment_kopecks IS NOT NULL\n                AND fare_distance_price_kopecks IS NOT NULL\n                AND fare_time_price_kopecks IS NOT NULL\n                AND fare_limit_adjustment_kopecks IS NOT NULL\n                AND child_seat_surcharge_kopecks IS NOT NULL\n                AND animal_transport_surcharge_kopecks IS NOT NULL\n                AND cargo_vehicle_surcharge_kopecks IS NOT NULL\n                AND cargo_loaders_surcharge_kopecks IS NOT NULL\n                AND price_kopecks IS NOT NULL\n                AND fare_dynamic_adjustment_kopecks >= 0\n                AND fare_base_price_kopecks >= 0\n                AND fare_distance_price_kopecks >= 0\n                AND fare_time_price_kopecks >= 0\n                AND child_seat_surcharge_kopecks >= 0\n                AND animal_transport_surcharge_kopecks >= 0\n                AND cargo_vehicle_surcharge_kopecks >= 0\n                AND cargo_loaders_surcharge_kopecks >= 0\n                AND price_kopecks =\n                    fare_base_price_kopecks\n                    + fare_dynamic_adjustment_kopecks\n                    + fare_distance_price_kopecks\n                    + fare_time_price_kopecks\n                    + fare_limit_adjustment_kopecks\n                    + child_seat_surcharge_kopecks\n                    + animal_transport_surcharge_kopecks\n                    + cargo_vehicle_surcharge_kopecks\n                    + cargo_loaders_surcharge_kopecks\n                    + waiting_charge_kopecks\n            )'
OLD = NEW.replace("+ waiting_charge_kopecks", "")
CHECK = "waiting_charge_kopecks >= 0 AND (waiting_final_seconds IS NULL OR waiting_final_seconds >= 0) AND (wait_free_minutes_snapshot IS NULL OR wait_free_minutes_snapshot >= 0) AND (wait_rate_snapshot IS NULL OR wait_rate_snapshot >= 0)"
def upgrade():
    op.add_column("orders", sa.Column("wait_free_minutes_snapshot", sa.Numeric(9,2)))
    op.add_column("orders", sa.Column("wait_rate_snapshot", sa.Integer()))
    op.add_column("orders", sa.Column("waiting_charge_kopecks", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("waiting_final_seconds", sa.Integer()))
    op.drop_constraint("orders_fare_breakdown_consistent", "orders", type_="check")
    op.create_check_constraint("orders_fare_breakdown_consistent", "orders", NEW)
    op.create_check_constraint("orders_wait_nonnegative", "orders", CHECK)
def downgrade():
    # Never silently rewrite settled financial records.
    if op.get_bind().execute(sa.text("SELECT count(*) FROM orders WHERE waiting_charge_kopecks > 0")).scalar():
        raise RuntimeError("Paid waiting exists; downgrade requires financial reconciliation")
    op.drop_constraint("orders_wait_nonnegative", "orders", type_="check")
    op.drop_constraint("orders_fare_breakdown_consistent", "orders", type_="check")
    op.create_check_constraint("orders_fare_breakdown_consistent", "orders", OLD)
    for name in ("waiting_final_seconds", "waiting_charge_kopecks", "wait_rate_snapshot", "wait_free_minutes_snapshot"):
        op.drop_column("orders", name)
