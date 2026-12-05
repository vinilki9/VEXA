"""Persist dynamic pricing approval decisions.

Revision ID: 0031_dynamic_pricing_approvals
Revises: 0030_dispatcher_automation
"""
from alembic import op
import sqlalchemy as sa

revision = "0031_dynamic_pricing_approvals"
down_revision = "0030_dispatcher_automation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dynamic_pricing_approvals",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("passenger_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("city_id", sa.Uuid(), sa.ForeignKey("cities.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("request_fingerprint", sa.JSON(), nullable=False),
        sa.Column("quote", sa.JSON(), nullable=False),
        sa.Column("decision_source", sa.String(24), nullable=True),
        sa.Column("decided_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("price_quote_token", sa.Text(), nullable=True),
        sa.Column("price_quote_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'expired')", name="dynamic_pricing_approval_status_valid"),
    )
    op.create_index("ix_dynamic_pricing_approvals_passenger_user_id", "dynamic_pricing_approvals", ["passenger_user_id"])
    op.create_index("ix_dynamic_pricing_approvals_scope_status", "dynamic_pricing_approvals", ["city_id", "branch_id", "status", "expires_at"])
    op.create_index("ix_dynamic_pricing_approvals_passenger_created", "dynamic_pricing_approvals", ["passenger_user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_dynamic_pricing_approvals_passenger_created", table_name="dynamic_pricing_approvals")
    op.drop_index("ix_dynamic_pricing_approvals_scope_status", table_name="dynamic_pricing_approvals")
    op.drop_index("ix_dynamic_pricing_approvals_passenger_user_id", table_name="dynamic_pricing_approvals")
    op.drop_table("dynamic_pricing_approvals")
