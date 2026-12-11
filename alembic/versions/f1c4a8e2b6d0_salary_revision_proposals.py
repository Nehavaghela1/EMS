"""salary_revision_proposals (phase 9, package 9.1)

Revision ID: f1c4a8e2b6d0
Revises: e7b3c9d5f1a6
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.rls import enable_rls

revision: str = "f1c4a8e2b6d0"
down_revision: str | None = "e7b3c9d5f1a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "salary_revision_proposals",
        sa.Column("employee_id", sa.UUID(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column(
            "base_salary_id", sa.UUID(), sa.ForeignKey("employee_salaries.id"), nullable=False
        ),
        sa.Column(
            "summary_id", sa.UUID(), sa.ForeignKey("performance_summaries.id"), nullable=True
        ),
        sa.Column("current_ctc", sa.Numeric(14, 2), nullable=False),
        sa.Column("increment_percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("proposed_ctc", sa.Numeric(14, 2), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("proposed_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("salary_id", sa.UUID(), sa.ForeignKey("employee_salaries.id"), nullable=True),
        sa.Column(
            "company_id",
            sa.UUID(),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_salary_revision_proposals_status",
        ),
        sa.CheckConstraint("proposed_ctc > current_ctc", name="ck_salary_revision_proposals_raise"),
    )
    op.create_index(
        "ix_salary_revision_proposals_company_id", "salary_revision_proposals", ["company_id"]
    )
    op.create_index(
        "ix_salary_revision_proposals_employee",
        "salary_revision_proposals",
        ["company_id", "employee_id"],
    )
    op.create_index(
        "uq_salary_revision_proposals_one_pending",
        "salary_revision_proposals",
        ["company_id", "employee_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    enable_rls("salary_revision_proposals")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON salary_revision_proposals")
    op.drop_table("salary_revision_proposals")
