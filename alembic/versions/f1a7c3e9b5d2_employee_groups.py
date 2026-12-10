"""employee_groups, employee_group_conditions, employee_group_members (phase 3, 3.1)

Saved audiences: conditions on employee fields (all or any of them), plus people
named directly to include or exclude. All three tables are tenant tables with the
standard RLS policy (Spec 8.3).

Revision ID: f1a7c3e9b5d2
Revises: e5b9d2f4a6c8
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "f1a7c3e9b5d2"
down_revision: str | None = "e5b9d2f4a6c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("employee_group_members", "employee_group_conditions", "employee_groups")


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("company_id", sa.UUID(), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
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
    sa.Enum("all", "any", name="group_match").create(op.get_bind(), checkfirst=True)
    sa.Enum("include", "exclude", name="group_member_mode").create(op.get_bind(), checkfirst=True)
    group_match = postgresql.ENUM(name="group_match", create_type=False)
    member_mode = postgresql.ENUM(name="group_member_mode", create_type=False)

    op.create_table(
        "employee_groups",
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("match", group_match, nullable=False, server_default=sa.text("'all'")),
        sa.Column("system_key", sa.String(100), nullable=True),
        sa.Column(
            "created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        *_base_columns(),
    )
    op.create_index("ix_employee_groups_company_id", "employee_groups", ["company_id"])
    op.create_index(
        "uq_employee_groups_company_name",
        "employee_groups",
        ["company_id", sa.literal_column("lower(name)")],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_employee_groups_company_system_key",
        "employee_groups",
        ["company_id", "system_key"],
        unique=True,
        postgresql_where=sa.text("system_key IS NOT NULL AND deleted_at IS NULL"),
    )

    op.create_table(
        "employee_group_conditions",
        sa.Column(
            "group_id",
            sa.UUID(),
            sa.ForeignKey("employee_groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("field", sa.String(50), nullable=False),
        sa.Column("operator", sa.String(20), nullable=False),
        sa.Column("values", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default=sa.text("0")),
        *_base_columns(),
    )
    op.create_index(
        "ix_employee_group_conditions_company_id", "employee_group_conditions", ["company_id"]
    )
    op.create_index(
        "ix_employee_group_conditions_group_id", "employee_group_conditions", ["group_id"]
    )

    op.create_table(
        "employee_group_members",
        sa.Column(
            "group_id",
            sa.UUID(),
            sa.ForeignKey("employee_groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mode", member_mode, nullable=False),
        *_base_columns(),
    )
    op.create_index(
        "ix_employee_group_members_company_id", "employee_group_members", ["company_id"]
    )
    op.create_index("ix_employee_group_members_group_id", "employee_group_members", ["group_id"])
    op.create_index(
        "uq_employee_group_members_group_employee",
        "employee_group_members",
        ["group_id", "employee_id"],
        unique=True,
    )

    for table in reversed(_TABLES):
        enable_rls(table)


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.drop_table(table)
    sa.Enum(name="group_member_mode").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="group_match").drop(op.get_bind(), checkfirst=True)
