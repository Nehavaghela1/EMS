"""performance_cycles.group_id (phase 9, package 9.4)

Revision ID: a3e5c7b9d1f2
Revises: f1c4a8e2b6d0
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3e5c7b9d1f2"
down_revision: str | None = "f1c4a8e2b6d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "performance_cycles",
        sa.Column("group_id", sa.UUID(), sa.ForeignKey("employee_groups.id"), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("performance_cycles", "group_id")
