"""Prevent duplicate pending random checks per employee."""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0010"
down_revision = "20261130_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("random_checks"):
        return
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_pending_random_check_employee "
        "ON random_checks(employee_id) "
        "WHERE result = 'PENDING'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_pending_random_check_employee")
