"""Add driver work shifts for productivity reporting."""

from alembic import op
import sqlalchemy as sa

revision = "0029_driver_shifts"
down_revision = "0028_dispatch_heartbeat"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "driver_shifts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("driver_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("city_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("branch_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="driver_shifts_end_after_start",
        ),
        sa.ForeignKeyConstraint(["driver_user_id"], ["driver_profiles.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"]),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_driver_shifts_driver_user_id", "driver_shifts", ["driver_user_id"])
    op.create_index("ix_driver_shifts_city_id", "driver_shifts", ["city_id"])
    op.create_index("ix_driver_shifts_branch_id", "driver_shifts", ["branch_id"])
    op.create_index("ix_driver_shifts_city_started", "driver_shifts", ["city_id", "started_at"])
    op.create_index("ix_driver_shifts_branch_started", "driver_shifts", ["branch_id", "started_at"])
    op.create_index(
        "uq_driver_shifts_one_open_per_driver",
        "driver_shifts",
        ["driver_user_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
        sqlite_where=sa.text("ended_at IS NULL"),
    )


def downgrade():
    op.drop_index("uq_driver_shifts_one_open_per_driver", table_name="driver_shifts")
    op.drop_index("ix_driver_shifts_branch_started", table_name="driver_shifts")
    op.drop_index("ix_driver_shifts_city_started", table_name="driver_shifts")
    op.drop_index("ix_driver_shifts_branch_id", table_name="driver_shifts")
    op.drop_index("ix_driver_shifts_city_id", table_name="driver_shifts")
    op.drop_index("ix_driver_shifts_driver_user_id", table_name="driver_shifts")
    op.drop_table("driver_shifts")
