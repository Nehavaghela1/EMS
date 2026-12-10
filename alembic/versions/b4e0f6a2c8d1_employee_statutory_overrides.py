"""employee_statutory_overrides (phase 8, package 8.5)

Revision ID: b4e0f6a2c8d1
Revises: a3d9e5f1b7c0
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "b4e0f6a2c8d1"
down_revision: str | None = "a3d9e5f1b7c0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "employee_statutory_overrides",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pf_enabled", sa.Boolean(), nullable=True),
        sa.Column("esi_enabled", sa.Boolean(), nullable=True),
        sa.Column("pt_enabled", sa.Boolean(), nullable=True),
        sa.Column("tax_regime", sa.String(10), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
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
            "tax_regime IS NULL OR tax_regime IN ('old', 'new')",
            name="ck_employee_statutory_overrides_regime",
        ),
    )
    op.create_index(
        "ix_employee_statutory_overrides_company_id",
        "employee_statutory_overrides",
        ["company_id"],
    )
    op.create_index(
        "uq_employee_statutory_overrides_employee",
        "employee_statutory_overrides",
        ["employee_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("employee_statutory_overrides")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON employee_statutory_overrides")
    op.drop_table("employee_statutory_overrides")
