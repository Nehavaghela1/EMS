"""department configuration (WP39)

- departments.is_active: existing departments start active.
- departments.deputy_head_employee_id: acts alongside the head.
- departments.cost_centre, departments.headcount_limit (positive when set).

Revision ID: f6b8d4e0a2c5
Revises: e5a7c3d9f1b4
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f6b8d4e0a2c5"
down_revision: str | None = "e5a7c3d9f1b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "departments",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "departments", sa.Column("deputy_head_employee_id", sa.UUID(), nullable=True)
    )
    op.create_foreign_key(
        "fk_departments_deputy_head_employee_id_employees",
        "departments",
        "employees",
        ["deputy_head_employee_id"],
        ["id"],
    )
    op.add_column("departments", sa.Column("cost_centre", sa.String(30), nullable=True))
    op.add_column("departments", sa.Column("headcount_limit", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_departments_headcount_limit",
        "departments",
        "headcount_limit IS NULL OR headcount_limit > 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_departments_headcount_limit", "departments", type_="check")
    op.drop_column("departments", "headcount_limit")
    op.drop_column("departments", "cost_centre")
    op.drop_constraint(
        "fk_departments_deputy_head_employee_id_employees", "departments", type_="foreignkey"
    )
    op.drop_column("departments", "deputy_head_employee_id")
    op.drop_column("departments", "is_active")
