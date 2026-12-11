"""automatic payroll lines: loss-of-pay corrections and overtime (phase 8, 8.7 and 8.8)

Revision ID: c5f1a7b3d9e2
Revises: b4e0f6a2c8d1
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5f1a7b3d9e2"
down_revision: str | None = "b4e0f6a2c8d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("payroll_adjustments", sa.Column("auto_source", sa.String(20), nullable=True))
    op.add_column(
        "payroll_adjustments",
        sa.Column(
            "source_item_id",
            sa.UUID(),
            sa.ForeignKey("payroll_items.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("payroll_adjustments", sa.Column("lop_delta", sa.Numeric(5, 1), nullable=True))
    op.add_column(
        "payroll_adjustments",
        sa.Column("amount_overridden", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.drop_constraint("ck_payroll_adjustments_status", "payroll_adjustments", type_="check")
    op.create_check_constraint(
        "ck_payroll_adjustments_status",
        "payroll_adjustments",
        "status IN ('pending', 'included', 'dismissed')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_payroll_adjustments_status", "payroll_adjustments", type_="check")
    op.create_check_constraint(
        "ck_payroll_adjustments_status", "payroll_adjustments", "status IN ('pending', 'included')"
    )
    for column in ("amount_overridden", "lop_delta", "source_item_id", "auto_source"):
        op.drop_column("payroll_adjustments", column)
