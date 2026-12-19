"""payroll_adjustments link back to bonus and recovery plans (package 8b, L48)

A bonus or recovery plan (payroll_bonuses, payroll_deduction_recoveries) holds the
schedule; the money in a month's pay is one payroll_adjustments row linked back to it.

Revision ID: c7d1e9a3b5f2
Revises: b1c2d3e4f5a6
Create Date: 2026-12-20 01:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c7d1e9a3b5f2"
down_revision: str | None = "b1c2d3e4f5a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "payroll_adjustments",
        sa.Column("bonus_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "payroll_adjustments",
        sa.Column("recovery_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_payroll_adjustments_bonus_id",
        "payroll_adjustments",
        "payroll_bonuses",
        ["bonus_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_payroll_adjustments_recovery_id",
        "payroll_adjustments",
        "payroll_deduction_recoveries",
        ["recovery_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_payroll_adjustments_bonus", "payroll_adjustments", ["bonus_id"])
    op.create_index("ix_payroll_adjustments_recovery", "payroll_adjustments", ["recovery_id"])


def downgrade() -> None:
    op.drop_index("ix_payroll_adjustments_recovery", table_name="payroll_adjustments")
    op.drop_index("ix_payroll_adjustments_bonus", table_name="payroll_adjustments")
    op.drop_constraint(
        "fk_payroll_adjustments_recovery_id", "payroll_adjustments", type_="foreignkey"
    )
    op.drop_constraint("fk_payroll_adjustments_bonus_id", "payroll_adjustments", type_="foreignkey")
    op.drop_column("payroll_adjustments", "recovery_id")
    op.drop_column("payroll_adjustments", "bonus_id")
