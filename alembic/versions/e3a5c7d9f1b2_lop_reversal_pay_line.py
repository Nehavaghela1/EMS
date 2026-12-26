"""An LOP reversal pays the days back through the run (package 25 phase 1, finding 3)

payroll_adjustments.lop_reversal_id links the arrears line to the reversal that made it,
the way bonus_id and recovery_id already do. The table keeps its RLS policy; adding a
column does not change it.

Revision ID: e3a5c7d9f1b2
Revises: d2f4a6c8e0b1
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "e3a5c7d9f1b2"
down_revision: str | Sequence[str] | None = "d2f4a6c8e0b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "payroll_adjustments",
        sa.Column("lop_reversal_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_payroll_adjustments_lop_reversal_id",
        "payroll_adjustments",
        "payroll_lop_reversals",
        ["lop_reversal_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_payroll_adjustments_lop_reversal", "payroll_adjustments", ["lop_reversal_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_payroll_adjustments_lop_reversal", table_name="payroll_adjustments")
    op.drop_constraint(
        "fk_payroll_adjustments_lop_reversal_id", "payroll_adjustments", type_="foreignkey"
    )
    op.drop_column("payroll_adjustments", "lop_reversal_id")
