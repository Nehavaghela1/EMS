"""overtime_policies (phase 8, package 8.8)

Revision ID: d6a2b8c4e0f3
Revises: c5f1a7b3d9e2
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "d6a2b8c4e0f3"
down_revision: str | None = "c5f1a7b3d9e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "overtime_policies",
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("multiplier", sa.Numeric(3, 1), nullable=False),
        sa.Column("wage_base", sa.String(30), nullable=False),
        sa.Column("group_id", sa.UUID(), sa.ForeignKey("employee_groups.id"), nullable=True),
        sa.Column("priority", sa.SmallInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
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
        sa.CheckConstraint(
            "wage_base IN ('basic', 'basic_da', 'basic_da_retaining', 'gross')",
            name="ck_overtime_policies_wage_base",
        ),
        sa.CheckConstraint("multiplier IN (1.0, 1.5, 2.0)", name="ck_overtime_policies_multiplier"),
    )
    op.create_index("ix_overtime_policies_company_id", "overtime_policies", ["company_id"])
    op.create_index(
        "uq_overtime_policies_company_default",
        "overtime_policies",
        ["company_id"],
        unique=True,
        postgresql_where=sa.text("group_id IS NULL AND deleted_at IS NULL"),
    )
    op.create_index(
        "uq_overtime_policies_company_lower_name",
        "overtime_policies",
        ["company_id", sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("overtime_policies")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON overtime_policies")
    op.drop_table("overtime_policies")
