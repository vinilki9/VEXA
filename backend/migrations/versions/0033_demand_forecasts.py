"""Persist hourly demand and driver-capacity forecast snapshots.

Revision ID: 0033_demand_forecasts
Revises: 0032_dispatch_shadow_mode
"""
from alembic import op
import sqlalchemy as sa


revision = "0033_demand_forecasts"
down_revision = "0032_dispatch_shadow_mode"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "cities",
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Europe/Moscow"),
    )
    op.create_table(
        "demand_forecast_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("city_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=True),
        sa.Column("target_hour", sa.DateTime(timezone=True), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("forecast_orders", sa.Numeric(10, 2), nullable=False),
        sa.Column("forecast_drivers_needed", sa.Integer(), nullable=False),
        sa.Column("forecast_drivers_available", sa.Numeric(10, 2), nullable=False),
        sa.Column("forecast_shortage", sa.Integer(), nullable=False),
        sa.Column("sample_days", sa.Integer(), nullable=False),
        sa.Column("sampled_orders", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.String(16), nullable=False),
        sa.Column("service_minutes", sa.Numeric(8, 2), nullable=False),
        sa.Column("service_time_source", sa.String(32), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("actual_orders", sa.Integer(), nullable=True),
        sa.Column("actual_drivers_available", sa.Integer(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("forecast_orders >= 0", name="demand_forecast_orders_nonnegative"),
        sa.CheckConstraint("forecast_drivers_needed >= 0", name="demand_forecast_need_nonnegative"),
        sa.CheckConstraint("forecast_drivers_available >= 0", name="demand_forecast_supply_nonnegative"),
        sa.CheckConstraint("forecast_shortage >= 0", name="demand_forecast_shortage_nonnegative"),
        sa.CheckConstraint("sample_days >= 0 AND sampled_orders >= 0", name="demand_forecast_samples_nonnegative"),
    )
    op.create_index(
        "ix_demand_forecast_scope_target",
        "demand_forecast_snapshots",
        ["city_id", "branch_id", "target_hour"],
    )
    op.create_index(
        "ix_demand_forecast_scope_generated",
        "demand_forecast_snapshots",
        ["city_id", "branch_id", "generated_at"],
    )
    op.create_index(
        "ix_demand_forecast_pending_evaluation",
        "demand_forecast_snapshots",
        ["target_hour", "evaluated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_demand_forecast_pending_evaluation", table_name="demand_forecast_snapshots")
    op.drop_index("ix_demand_forecast_scope_generated", table_name="demand_forecast_snapshots")
    op.drop_index("ix_demand_forecast_scope_target", table_name="demand_forecast_snapshots")
    op.drop_table("demand_forecast_snapshots")
    op.drop_column("cities", "timezone")
