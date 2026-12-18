"""saved views

Revision ID: a7d4e2c9b1f3
Revises: f9c4d2e1a3b7
Create Date: 2026-12-18 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7d4e2c9b1f3"
down_revision: str | Sequence[str] | None = "f9c4d2e1a3b7"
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


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
    ]


def _time_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    sa.Enum("private", "everyone", "specific", name="saved_view_visibility").create(
        bind, checkfirst=True
    )
    visibility = postgresql.ENUM(name="saved_view_visibility", create_type=False)

    op.create_table(
        "saved_views",
        *_base_columns(),
        sa.Column("entity", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("visibility", visibility, nullable=False),
        sa.Column("columns_json", postgresql.JSONB(), nullable=False),
        sa.Column("criteria_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        *_time_columns(),
    )
    op.create_index("ix_saved_views_company_entity", "saved_views", ["company_id", "entity"])
    op.create_index(
        "uq_saved_views_one_default",
        "saved_views",
        ["company_id", "created_by", "entity"],
        unique=True,
        postgresql_where=sa.text("is_default AND deleted_at IS NULL"),
    )
    _enable_rls("saved_views")

    op.create_table(
        "saved_view_shares",
        *_base_columns(),
        sa.Column(
            "view_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("saved_views.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "department_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("departments.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("role", sa.Text(), nullable=True),
        sa.Column(
            "location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("company_locations.id", ondelete="CASCADE"),
            nullable=True,
        ),
        *_time_columns(),
        sa.CheckConstraint(
            "num_nonnulls(user_id, department_id, role, location_id) = 1",
            name="ck_saved_view_shares_exactly_one",
        ),
        sa.CheckConstraint(
            "role IS NULL OR role IN ('owner', 'hr_admin', 'manager', 'employee')",
            name="ck_saved_view_shares_role",
        ),
    )
    _enable_rls("saved_view_shares")


def downgrade() -> None:
    op.drop_table("saved_view_shares")
    op.drop_index("uq_saved_views_one_default", table_name="saved_views")
    op.drop_index("ix_saved_views_company_entity", table_name="saved_views")
    op.drop_table("saved_views")
    sa.Enum(name="saved_view_visibility").drop(op.get_bind(), checkfirst=True)
