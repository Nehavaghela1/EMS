"""assets and department checklist suppressions

Revision ID: f8b3c1d4e5a6
Revises: 9fc0ad247297
Create Date: 2026-12-16 20:40:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f8b3c1d4e5a6"
down_revision: str | Sequence[str] | None = "9fc0ad247297"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enable_rls(table_name: str) -> None:
    op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation_{table_name} ON {table_name}
        USING (
            current_setting('app.is_platform_admin', true) = 'true'
            OR company_id = NULLIF(current_setting('app.current_company_id', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.is_platform_admin', true) = 'true'
            OR company_id = NULLIF(current_setting('app.current_company_id', true), '')::uuid
        )
        """
    )


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("asset_code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("purchase_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("warranty_expiry", sa.Date(), nullable=True),
        sa.Column("condition", sa.String(length=50), nullable=False, server_default="good"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="available"),
        sa.Column("location_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("company_id", "asset_code", name="uq_assets_company_code"),
    )
    _enable_rls("assets")

    op.create_table(
        "asset_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("assigned_on", sa.Date(), nullable=False),
        sa.Column("assigned_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("returned_on", sa.Date(), nullable=True),
        sa.Column("condition_out", sa.String(length=50), nullable=False, server_default="good"),
        sa.Column("condition_in", sa.String(length=50), nullable=True),
        sa.Column("outcome", sa.String(length=30), nullable=True),
        sa.Column("recovery_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("waived", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("waived_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("waived_reason", sa.Text(), nullable=True),
        sa.Column("fnf_override_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("fnf_override_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("fnf_override_reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_asset_assignments_open_asset",
        "asset_assignments",
        ["asset_id"],
        unique=True,
        postgresql_where=sa.text("returned_on IS NULL"),
    )
    _enable_rls("asset_assignments")

    op.create_table(
        "department_checklist_suppressions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "department_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("departments.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "checklist_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clearance_checklist_items.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "company_id",
            "department_id",
            "checklist_item_id",
            name="uq_dept_checklist_suppression",
        ),
    )
    _enable_rls("department_checklist_suppressions")


def downgrade() -> None:
    op.drop_table("department_checklist_suppressions")
    op.drop_index("uq_asset_assignments_open_asset", table_name="asset_assignments")
    op.drop_table("asset_assignments")
    op.drop_table("assets")
