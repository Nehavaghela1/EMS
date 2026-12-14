"""holidays per location, descriptions, optional holiday claims (WP38)

- holidays.applies_to_location_id: a holiday for one branch only. The uniqueness index
  now includes it, so two branches can each have their own holiday on the same date.
- holidays.description: free text shown to employees.
- optional_holiday_claims: an employee taking an optional holiday. Tenant table, RLS
  in this migration.

Revision ID: e5a7c3d9f1b4
Revises: d4f9b2c6e8a1
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.rls import enable_rls

revision: str = "e5a7c3d9f1b4"
down_revision: str | None = "d4f9b2c6e8a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("holidays", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "holidays",
        sa.Column(
            "applies_to_location_id",
            sa.UUID(),
            sa.ForeignKey("company_locations.id"),
            nullable=True,
        ),
    )
    op.drop_index("uq_holidays_company_date_department", table_name="holidays")
    op.create_index(
        "uq_holidays_company_date_department",
        "holidays",
        ["company_id", "date", "applies_to_department_id", "applies_to_location_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        postgresql_nulls_not_distinct=True,
    )

    op.create_table(
        "optional_holiday_claims",
        sa.Column("holiday_id", sa.UUID(), sa.ForeignKey("holidays.id"), nullable=False),
        sa.Column("employee_id", sa.UUID(), sa.ForeignKey("employees.id"), nullable=False),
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
    op.create_index(
        "ix_optional_holiday_claims_company_id", "optional_holiday_claims", ["company_id"]
    )
    op.create_index(
        "ix_optional_holiday_claims_employee_id", "optional_holiday_claims", ["employee_id"]
    )
    op.create_index(
        "uq_optional_holiday_claims_holiday_employee",
        "optional_holiday_claims",
        ["holiday_id", "employee_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("optional_holiday_claims")


def downgrade() -> None:
    op.drop_table("optional_holiday_claims")
    op.drop_index("uq_holidays_company_date_department", table_name="holidays")
    op.create_index(
        "uq_holidays_company_date_department",
        "holidays",
        ["company_id", "date", "applies_to_department_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        postgresql_nulls_not_distinct=True,
    )
    op.drop_column("holidays", "applies_to_location_id")
    op.drop_column("holidays", "description")
