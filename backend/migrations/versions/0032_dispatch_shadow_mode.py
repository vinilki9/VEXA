"""Add safe shadow mode for automatic driver assignment.

Revision ID: 0032_dispatch_shadow_mode
Revises: 0031_dynamic_pricing_approvals
"""
from alembic import op
import sqlalchemy as sa

revision = "0032_dispatch_shadow_mode"
down_revision = "0031_dynamic_pricing_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dispatcher_automation_settings",
        sa.Column("shadow_mode", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "dispatch_shadow_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("city_id", sa.Uuid(), sa.ForeignKey("cities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("candidate_driver_user_id", sa.Uuid(), sa.ForeignKey("driver_profiles.user_id", ondelete="SET NULL"), nullable=True),
        sa.Column("candidate_vehicle_id", sa.Uuid(), sa.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("distance_meters", sa.Integer(), nullable=True),
        sa.Column("candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("order_id", name="uq_dispatch_shadow_decisions_order"),
    )
    op.create_index(
        "ix_dispatch_shadow_decisions_scope_evaluated",
        "dispatch_shadow_decisions",
        ["city_id", "branch_id", "evaluated_at"],
    )
    op.create_index(
        "ix_dispatch_shadow_decisions_city_id",
        "dispatch_shadow_decisions",
        ["city_id"],
    )
    op.create_index(
        "ix_dispatch_shadow_decisions_branch_id",
        "dispatch_shadow_decisions",
        ["branch_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_dispatch_shadow_decisions_branch_id", table_name="dispatch_shadow_decisions")
    op.drop_index("ix_dispatch_shadow_decisions_city_id", table_name="dispatch_shadow_decisions")
    op.drop_index("ix_dispatch_shadow_decisions_scope_evaluated", table_name="dispatch_shadow_decisions")
    op.drop_table("dispatch_shadow_decisions")
    op.drop_column("dispatcher_automation_settings", "shadow_mode")
