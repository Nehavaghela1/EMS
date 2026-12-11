"""payroll_holds and payroll_items.on_hold (phase 8, package 8.4)

Revision ID: a3d9e5f1b7c0
Revises: f2c8d4e0a6b9
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "a3d9e5f1b7c0"
down_revision: str | None = "f2c8d4e0a6b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "payroll_items",
        sa.Column("on_hold", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "payroll_holds",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column(
            "created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "released_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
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
    )
    op.create_index("ix_payroll_holds_company_id", "payroll_holds", ["company_id"])
    op.create_index("ix_payroll_holds_company_month", "payroll_holds", ["company_id", "month"])
    op.create_index(
        "uq_payroll_holds_employee_month",
        "payroll_holds",
        ["employee_id", "month"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("payroll_holds")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON payroll_holds")
    op.drop_table("payroll_holds")
    op.drop_column("payroll_items", "on_hold")
