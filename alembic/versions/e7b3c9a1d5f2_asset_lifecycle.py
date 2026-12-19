"""asset lifecycle: categories, returns, damages, photos (package 6)

Revision ID: e7b3c9a1d5f2
Revises: d2a6c8e4f1b9
Create Date: 2026-12-19 06:00:00.000000

Every existing ``assets.category`` string becomes one ``asset_categories`` row per
company (matched case-insensitively after trimming) and ``assets.category_id`` points at
it. The old string column stays for one release.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "e7b3c9a1d5f2"
down_revision: str | Sequence[str] | None = "d2a6c8e4f1b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "asset_categories",
        *_base(),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("depreciation_rate_percent", sa.Numeric(5, 2), nullable=True),
        sa.Column("useful_life_months", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("company_id", "code", name="uq_asset_categories_company_code"),
        sa.UniqueConstraint("company_id", "name", name="uq_asset_categories_company_name"),
        sa.CheckConstraint(
            "depreciation_rate_percent IS NULL OR (depreciation_rate_percent >= 0"
            " AND depreciation_rate_percent <= 100)",
            name="ck_asset_categories_rate",
        ),
    )
    enable_rls("asset_categories")

    op.add_column(
        "assets",
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("asset_categories.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_assets_category_id", "assets", ["category_id"])

    # The three asset tables of f8b3c1d4e5a6 compared app.is_platform_admin with 'true',
    # but the app sets 'on', so the platform bypass never matched them. Replace their
    # policies with the standard one.
    for table in ("assets", "asset_assignments", "department_checklist_suppressions"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        enable_rls(table)

    # Backfill: one category per distinct (company, trimmed lower-case string); the first
    # spelling seen becomes its name, the code is derived from it. FORCE RLS applies to
    # the migration owner too, so the platform bypass is switched on for this transaction.
    op.execute("SELECT set_config('app.is_platform_admin', 'on', true)")
    op.execute(
        """
        WITH s AS (
            SELECT DISTINCT ON (company_id, lower(btrim(category)))
                   company_id, btrim(category) AS name,
                   upper(left(regexp_replace(lower(btrim(category)), '[^a-z0-9]+', '_', 'g'), 24))
                       AS base
            FROM assets
            WHERE btrim(category) <> ''
            ORDER BY company_id, lower(btrim(category)), created_at
        ), n AS (
            SELECT s.*, row_number() OVER (PARTITION BY company_id, base ORDER BY name) AS k
            FROM s
        )
        INSERT INTO asset_categories (id, company_id, name, code, is_active)
        SELECT gen_random_uuid(), company_id, name,
               CASE WHEN k = 1 THEN base ELSE base || '_' || k END, true
        FROM n
        """
    )
    op.execute(
        """
        UPDATE assets a SET category_id = c.id
        FROM asset_categories c
        WHERE c.company_id = a.company_id AND lower(c.name) = lower(btrim(a.category))
        """
    )
    op.execute("SELECT set_config('app.is_platform_admin', '', true)")

    op.create_table(
        "asset_returns",
        *_base(),
        sa.Column(
            "assignment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("asset_assignments.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "submitted_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "submitted_to_head",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("condition_note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="submitted"),
        sa.Column("responded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('submitted', 'approved', 'rejected')", name="ck_asset_returns_status"
        ),
    )
    enable_rls("asset_returns")

    op.create_table(
        "asset_damages",
        *_base(),
        sa.Column(
            "return_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("asset_returns.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("defect_level", sa.String(length=20), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("assessed_value", sa.Numeric(12, 2), nullable=False),
        sa.Column("proposed_recovery", sa.Numeric(12, 2), nullable=False),
        sa.Column("final_recovery", sa.Numeric(12, 2), nullable=True),
        sa.Column("override_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("recovery_mode", sa.String(length=20), nullable=True),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "payroll_adjustment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payroll_adjustments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "defect_level IN ('minor', 'moderate', 'major', 'beyond_repair')",
            name="ck_asset_damages_defect_level",
        ),
        sa.CheckConstraint(
            "recovery_mode IS NULL OR recovery_mode IN ('salary_deduction', 'fnf', 'waived')",
            name="ck_asset_damages_recovery_mode",
        ),
    )
    enable_rls("asset_damages")

    op.create_table(
        "asset_photos",
        *_base(),
        sa.Column(
            "return_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("asset_returns.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("stage", sa.String(length=20), nullable=False),
        sa.Column("file_url", sa.String(length=500), nullable=False),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stage IN ('submission', 'approval', 'rejection', 'damage')",
            name="ck_asset_photos_stage",
        ),
    )
    enable_rls("asset_photos")


def downgrade() -> None:
    op.drop_table("asset_photos")
    op.drop_table("asset_damages")
    op.drop_table("asset_returns")
    op.drop_index("ix_assets_category_id", table_name="assets")
    op.drop_column("assets", "category_id")
    op.drop_table("asset_categories")
