"""specific setting overrides (WP41)

Revision ID: b8d2e4f6a1c3
Revises: a3e5c7b9d1f2
Create Date: 2026-12-14 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8d2e4f6a1c3"
down_revision: str | None = "a7c9e1f3b5d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_setting_overrides",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("scope_type", sa.String(length=30), nullable=False),
        sa.Column("scope_value", sa.String(length=120), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_company_setting_overrides_company_id",
        "company_setting_overrides",
        ["company_id"],
        unique=False,
    )
    op.create_index(
        "uq_company_setting_overrides_scope",
        "company_setting_overrides",
        ["company_id", "key", "scope_type", "scope_value"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute("ALTER TABLE company_setting_overrides ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE company_setting_overrides FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY company_isolation ON company_setting_overrides
        USING (company_id = current_setting('app.current_company_id', true)::uuid)
        WITH CHECK (company_id = current_setting('app.current_company_id', true)::uuid)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS company_isolation ON company_setting_overrides")
    op.drop_index(
        "uq_company_setting_overrides_scope",
        table_name="company_setting_overrides",
    )
    op.drop_index(
        "ix_company_setting_overrides_company_id",
        table_name="company_setting_overrides",
    )
    op.drop_table("company_setting_overrides")
