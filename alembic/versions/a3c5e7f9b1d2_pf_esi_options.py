"""pf and esi options: company PF options, PF top-up components, ESI contribution
periods, employee PF settings (WP45)

Revision ID: a3c5e7f9b1d2
Revises: f2a4c6e8b0d1
Create Date: 2026-12-15

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "a3c5e7f9b1d2"
down_revision: str | None = "f2a4c6e8b0d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("statutory_configs", sa.Column("pf_employer_in_ctc", sa.Boolean(), nullable=True))
    op.add_column(
        "statutory_configs",
        sa.Column("pf_edli_in_ctc", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "statutory_configs",
        sa.Column("pf_prorate_ceiling", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "salary_components",
        sa.Column(
            "pf_below_ceiling_only", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "statutory_rates",
        sa.Column(
            "contribution_period_starts", postgresql.ARRAY(sa.SmallInteger()), nullable=True
        ),
    )

    op.create_table(
        "employee_pf_settings",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pf_exempt", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pf_wage_rule", sa.String(20), nullable=True),
        sa.Column(
            "updated_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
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
        sa.UniqueConstraint("company_id", "employee_id", name="uq_employee_pf_settings_employee"),
        sa.CheckConstraint(
            "pf_wage_rule IS NULL OR pf_wage_rule IN ('actual', 'restricted')",
            name="ck_employee_pf_settings_wage_rule",
        ),
    )
    op.create_index("ix_employee_pf_settings_company_id", "employee_pf_settings", ["company_id"])
    enable_rls("employee_pf_settings")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON employee_pf_settings")
    op.drop_table("employee_pf_settings")
    op.drop_column("statutory_rates", "contribution_period_starts")
    op.drop_column("salary_components", "pf_below_ceiling_only")
    op.drop_column("statutory_configs", "pf_prorate_ceiling")
    op.drop_column("statutory_configs", "pf_edli_in_ctc")
    op.drop_column("statutory_configs", "pf_employer_in_ctc")
