"""company_setting_values: the settings registry (phase 2, package 2.1)

One row per company and setting key the company has changed; no row means the
catalogue default applies. RLS forced, same policy shape as every tenant table.

Revision ID: c4e1f7a2b9d3
Revises: b2c7e4a91f30
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4e1f7a2b9d3"
down_revision: str | None = "b2c7e4a91f30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_setting_values",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_company_setting_values_company_id"),
        "company_setting_values",
        ["company_id"],
        unique=False,
    )
    op.create_index(
        "uq_company_setting_values_company_key",
        "company_setting_values",
        ["company_id", "key"],
        unique=True,
    )
    op.execute("ALTER TABLE company_setting_values ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE company_setting_values FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation_company_setting_values ON company_setting_values "
        "USING (company_id = current_setting('app.current_company_id', true)::uuid) "
        "WITH CHECK (company_id = current_setting('app.current_company_id', true)::uuid)"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS tenant_isolation_company_setting_values ON company_setting_values"
    )
    op.drop_index("uq_company_setting_values_company_key", table_name="company_setting_values")
    op.drop_index(
        op.f("ix_company_setting_values_company_id"), table_name="company_setting_values"
    )
    op.drop_table("company_setting_values")
