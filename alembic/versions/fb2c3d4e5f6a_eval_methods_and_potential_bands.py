"""eval methods (KRA, skill, competency) and potential bands

Revision ID: fb2c3d4e5f6a
Revises: f8b3c1d4e5a6
Create Date: 2026-12-17 11:36:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "fb2c3d4e5f6a"
down_revision: str | Sequence[str] | None = "f8b3c1d4e5a6"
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


def _base_cols() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "performance_kras",
        *_base_cols(),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("weightage", sa.Numeric(precision=5, scale=2), nullable=False, server_default="0.00"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    _enable_rls("performance_kras")

    op.create_table(
        "performance_skills",
        *_base_cols(),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("skill_level", sa.String(length=50), nullable=False, server_default="intermediate"),
        sa.Column("weightage", sa.Numeric(precision=5, scale=2), nullable=False, server_default="0.00"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    _enable_rls("performance_skills")

    op.create_table(
        "performance_competencies",
        *_base_cols(),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=False, server_default="core"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    _enable_rls("performance_competencies")

    op.create_table(
        "potential_bands",
        *_base_cols(),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("min_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("max_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
    )
    _enable_rls("potential_bands")


def downgrade() -> None:
    op.drop_table("potential_bands")
    op.drop_table("performance_competencies")
    op.drop_table("performance_skills")
    op.drop_table("performance_kras")
