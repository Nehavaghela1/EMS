"""payroll_adjustments and leave_balances.encashed_paid (phase 8, package 8.3)

Revision ID: f2c8d4e0a6b9
Revises: e1b7c3d9f5a8
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "f2c8d4e0a6b9"
down_revision: str | None = "e1b7c3d9f5a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "leave_balances",
        sa.Column("encashed_paid", sa.Numeric(5, 1), nullable=False, server_default="0"),
    )
    op.create_table(
        "payroll_adjustments",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("taxable", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column(
            "payroll_run_id",
            sa.UUID(),
            sa.ForeignKey("payroll_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "leave_balance_id", sa.UUID(), sa.ForeignKey("leave_balances.id"), nullable=True
        ),
        sa.Column("days", sa.Numeric(5, 1), nullable=True),
        sa.Column(
            "created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column(
            "company_id",
            sa.UUID(),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('earning', 'deduction')", name="ck_payroll_adjustments_kind"),
        sa.CheckConstraint(
            "status IN ('pending', 'included')", name="ck_payroll_adjustments_status"
        ),
        sa.CheckConstraint("amount > 0", name="ck_payroll_adjustments_amount_positive"),
    )
    op.create_index("ix_payroll_adjustments_company_id", "payroll_adjustments", ["company_id"])
    op.create_index(
        "ix_payroll_adjustments_company_month", "payroll_adjustments", ["company_id", "month"]
    )
    op.create_index("ix_payroll_adjustments_employee", "payroll_adjustments", ["employee_id"])
    enable_rls("payroll_adjustments")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON payroll_adjustments")
    op.drop_table("payroll_adjustments")
    op.drop_column("leave_balances", "encashed_paid")
