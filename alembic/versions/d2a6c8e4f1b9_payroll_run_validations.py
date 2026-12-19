"""payroll_run_validations: the run gate's validation log (package 5)

Revision ID: d2a6c8e4f1b9
Revises: b8e3f1a2c4d5
Create Date: 2026-12-19 02:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "d2a6c8e4f1b9"
down_revision: str | Sequence[str] | None = "b8e3f1a2c4d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payroll_run_validations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_year", sa.SmallInteger(), nullable=False),
        sa.Column("period_month", sa.SmallInteger(), nullable=False),
        sa.Column("run_type", sa.String(length=20), nullable=False),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payroll_runs.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(length=200), nullable=False),
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("entity_type", sa.String(length=40), nullable=True),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_overridable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "overridden_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("overridden_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.UniqueConstraint(
            "company_id",
            "period_year",
            "period_month",
            "run_type",
            "fingerprint",
            name="uq_payroll_run_validations_finding",
        ),
        sa.CheckConstraint(
            "severity IN ('error', 'warning')", name="ck_payroll_run_validations_severity"
        ),
        sa.CheckConstraint(
            "run_type IN ('regular', 'off_cycle')", name="ck_payroll_run_validations_run_type"
        ),
    )
    op.create_index(
        "ix_payroll_run_validations_period",
        "payroll_run_validations",
        ["company_id", "period_year", "period_month"],
    )
    enable_rls("payroll_run_validations")


def downgrade() -> None:
    op.drop_index("ix_payroll_run_validations_period", table_name="payroll_run_validations")
    op.drop_table("payroll_run_validations")
