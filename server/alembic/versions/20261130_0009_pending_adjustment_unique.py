"""Prevent duplicate pending attendance adjustments."""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0009"
down_revision = "20261117_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("attendance_adjustments"):
        return
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_pending_attendance_adjustment "
        "ON attendance_adjustments(attendance_id) "
        "WHERE status = 'PENDING'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_pending_attendance_adjustment")
