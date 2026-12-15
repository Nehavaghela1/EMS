"""document_templates: payslip and payroll letter templates

Revision ID: d4a6c8e0f2b1
Revises: c9e1f3a5b7d2
Create Date: 2026-12-15

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "d4a6c8e0f2b1"
down_revision: str | None = "c9e1f3a5b7d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "document_templates",
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("layout", sa.String(30), nullable=False),
        sa.Column(
            "options",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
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
        sa.UniqueConstraint(
            "company_id", "kind", "layout", name="uq_document_templates_kind_layout"
        ),
    )
    op.create_index("ix_document_templates_company_id", "document_templates", ["company_id"])
    op.create_index(
        "uq_document_templates_one_default",
        "document_templates",
        ["company_id", "kind"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    enable_rls("document_templates")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON document_templates")
    op.drop_table("document_templates")
