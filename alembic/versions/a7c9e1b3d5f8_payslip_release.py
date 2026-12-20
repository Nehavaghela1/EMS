"""payslip release and hold-back (package 9, Part C)

Revision ID: a7c9e1b3d5f8
Revises: f6b8d0a2c4e7
Create Date: 2026-12-20 10:00:00.000000

Columns on two existing tenant tables (both already under RLS): no new table. The company
setting defaults to "on_finalize", which is exactly how payslips behaved before, so no
employee loses sight of a payslip they could already see.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a7c9e1b3d5f8"
down_revision: str | Sequence[str] | None = "f6b8d0a2c4e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("payroll_items", sa.Column("payslip_state", sa.String(10), nullable=True))
    op.add_column(
        "payroll_items",
        sa.Column("payslip_released_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "payroll_items",
        sa.Column(
            "payslip_released_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "payroll_items",
        sa.Column("payslip_emailed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_payroll_items_payslip_state",
        "payroll_items",
        "payslip_state IS NULL OR payslip_state IN ('released', 'held')",
    )
    op.add_column(
        "statutory_configs",
        sa.Column(
            "payslip_release",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'on_finalize'"),
        ),
    )
    op.create_check_constraint(
        "ck_statutory_configs_payslip_release",
        "statutory_configs",
        "payslip_release IN ('on_finalize', 'manual')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_statutory_configs_payslip_release", "statutory_configs")
    op.drop_column("statutory_configs", "payslip_release")
    op.drop_constraint("ck_payroll_items_payslip_state", "payroll_items")
    for col in ("payslip_emailed_at", "payslip_released_by", "payslip_released_at", "payslip_state"):
        op.drop_column("payroll_items", col)
