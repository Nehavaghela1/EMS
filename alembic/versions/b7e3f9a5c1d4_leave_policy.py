"""leave policy columns on leave_types (phase 7, package 7.3)

Revision ID: b7e3f9a5c1d4
Revises: a6d2e8f4b0c3
Create Date: 2026-12-11

Every existing leave type gets the behaviour it had: yearly allocation, unused balance
carried up to carry_forward_limit, nothing expiring, no negative balance, no sandwich
rule, open to everyone.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e3f9a5c1d4"
down_revision: str | None = "a6d2e8f4b0c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "leave_types",
        sa.Column("accrual", sa.String(10), nullable=False, server_default="yearly"),
    )
    op.add_column(
        "leave_types",
        sa.Column(
            "year_end_action", sa.String(20), nullable=False, server_default="carry_forward_cap"
        ),
    )
    op.add_column("leave_types", sa.Column("carry_expiry_months", sa.SmallInteger(), nullable=True))
    op.add_column(
        "leave_types",
        sa.Column("negative_balance_limit", sa.Numeric(4, 1), nullable=False, server_default="0"),
    )
    op.add_column(
        "leave_types",
        sa.Column("sandwich_rule", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "leave_types",
        sa.Column("group_id", sa.UUID(), sa.ForeignKey("employee_groups.id"), nullable=True),
    )


def downgrade() -> None:
    for column in (
        "group_id",
        "sandwich_rule",
        "negative_balance_limit",
        "carry_expiry_months",
        "year_end_action",
        "accrual",
    ):
        op.drop_column("leave_types", column)
