"""employee field settings, sections and custom fields (work prompt 25)

Four tenant tables, each with RLS: overrides for the standard employee fields, the
company's own section list, its custom fields (at most 50) and their values, one row
per employee and field in a typed column, never a JSON blob on employees.

Nothing to backfill: no row means the shipped default.

Revision ID: d5e9f3a7b2c4
Revises: c4d8e2f6a1b3
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "d5e9f3a7b2c4"
down_revision: str | None = "c4d8e2f6a1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list[sa.Column]:
    return [
        sa.Column(
            "company_id",
            sa.UUID(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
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
    ]


def upgrade() -> None:
    op.create_table(
        "employee_field_settings",
        sa.Column("field_key", sa.String(50), nullable=False),
        sa.Column("visible", sa.Boolean(), nullable=False),
        sa.Column("mandatory", sa.Boolean(), nullable=False),
        sa.Column("section", sa.String(50), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        *_base(),
    )
    op.create_index(
        "ix_employee_field_settings_company_id", "employee_field_settings", ["company_id"]
    )
    op.create_index(
        "uq_employee_field_settings_company_key",
        "employee_field_settings",
        ["company_id", "field_key"],
        unique=True,
    )
    enable_rls("employee_field_settings")

    op.create_table(
        "employee_field_sections",
        sa.Column("key", sa.String(50), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        *_base(),
    )
    op.create_index(
        "ix_employee_field_sections_company_id", "employee_field_sections", ["company_id"]
    )
    op.create_index(
        "uq_employee_field_sections_company_key",
        "employee_field_sections",
        ["company_id", "key"],
        unique=True,
    )
    enable_rls("employee_field_sections")

    op.create_table(
        "employee_custom_fields",
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("key", sa.String(50), nullable=False),
        sa.Column("field_type", sa.String(20), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("section", sa.String(50), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("mandatory", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_base(),
        sa.CheckConstraint(
            "field_type IN ('text', 'number', 'date', 'dropdown', 'checkbox', 'file')",
            name="ck_employee_custom_fields_type",
        ),
    )
    op.create_index(
        "ix_employee_custom_fields_company_id", "employee_custom_fields", ["company_id"]
    )
    op.create_index(
        "uq_employee_custom_fields_company_key",
        "employee_custom_fields",
        ["company_id", "key"],
        unique=True,
    )
    enable_rls("employee_custom_fields")

    op.create_table(
        "employee_custom_field_values",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "field_id",
            sa.UUID(),
            sa.ForeignKey("employee_custom_fields.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("value_number", sa.Numeric(18, 4), nullable=True),
        sa.Column("value_date", sa.Date(), nullable=True),
        sa.Column("value_bool", sa.Boolean(), nullable=True),
        *_base(),
    )
    op.create_index(
        "ix_employee_custom_field_values_company_id",
        "employee_custom_field_values",
        ["company_id"],
    )
    op.create_index(
        "ix_employee_custom_field_values_field_id", "employee_custom_field_values", ["field_id"]
    )
    op.create_index(
        "uq_employee_custom_field_values_employee_field",
        "employee_custom_field_values",
        ["employee_id", "field_id"],
        unique=True,
    )
    enable_rls("employee_custom_field_values")


def downgrade() -> None:
    for table in (
        "employee_custom_field_values",
        "employee_custom_fields",
        "employee_field_sections",
        "employee_field_settings",
    ):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.drop_table(table)
