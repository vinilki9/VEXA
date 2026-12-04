"""Add city/branch-scoped dispatcher automation mode and audit history.

Revision ID: 0030_dispatcher_automation
Revises: 0028_dispatch_heartbeat
"""
from alembic import op
import sqlalchemy as sa

revision = "0030_dispatcher_automation"
down_revision = "0028_dispatch_heartbeat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dispatcher_automation_settings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("city_id", sa.Uuid(), sa.ForeignKey("cities.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("city_id", "branch_id", name="uq_dispatcher_automation_city_branch"),
    )
    op.create_index("ix_dispatcher_automation_city_branch", "dispatcher_automation_settings", ["city_id", "branch_id"])
    op.create_index("ix_dispatcher_automation_settings_city_id", "dispatcher_automation_settings", ["city_id"])
    op.create_index("ix_dispatcher_automation_settings_branch_id", "dispatcher_automation_settings", ["branch_id"])

    op.create_table(
        "dispatcher_automation_change_history",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("settings_id", sa.Uuid(), sa.ForeignKey("dispatcher_automation_settings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("city_id", sa.Uuid(), sa.ForeignKey("cities.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("changed_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("old_values", sa.JSON(), nullable=True),
        sa.Column("new_values", sa.JSON(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_dispatcher_automation_history_city_changed", "dispatcher_automation_change_history", ["city_id", "changed_at"])
    op.create_index("ix_dispatcher_automation_history_settings_changed", "dispatcher_automation_change_history", ["settings_id", "changed_at"])
    op.create_index("ix_dispatcher_automation_change_history_changed_by_user_id", "dispatcher_automation_change_history", ["changed_by_user_id"])
    op.create_index("ix_dispatcher_automation_change_history_changed_at", "dispatcher_automation_change_history", ["changed_at"])


def downgrade() -> None:
    op.drop_index("ix_dispatcher_automation_change_history_changed_at", table_name="dispatcher_automation_change_history")
    op.drop_index("ix_dispatcher_automation_change_history_changed_by_user_id", table_name="dispatcher_automation_change_history")
    op.drop_index("ix_dispatcher_automation_history_settings_changed", table_name="dispatcher_automation_change_history")
    op.drop_index("ix_dispatcher_automation_history_city_changed", table_name="dispatcher_automation_change_history")
    op.drop_table("dispatcher_automation_change_history")
    op.drop_index("ix_dispatcher_automation_settings_branch_id", table_name="dispatcher_automation_settings")
    op.drop_index("ix_dispatcher_automation_settings_city_id", table_name="dispatcher_automation_settings")
    op.drop_index("ix_dispatcher_automation_city_branch", table_name="dispatcher_automation_settings")
    op.drop_table("dispatcher_automation_settings")
