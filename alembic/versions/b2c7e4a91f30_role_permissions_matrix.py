"""role_permissions matrix (package 1.1)

Creates the permission matrix table. No route reads it yet — packages 1.3 to 1.8
switch the routes over, and 1.2 seeds it from the existing guards.

The role column reuses the existing user_role enum, which contains super_admin.
A CHECK constraint keeps that value out of this table rather than relying on
nobody inserting it: super_admin is a platform role, refused on every company
route.

Revision ID: b2c7e4a91f30
Revises: a1b5103e2124
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b2c7e4a91f30"
down_revision: str | None = "a1b5103e2124"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    sa.Enum("none", "view", "operate", "configure", name="permission_level").create(
        op.get_bind(), checkfirst=True
    )
    sa.Enum("own", "team", "department", "location", "company", name="permission_scope").create(
        op.get_bind(), checkfirst=True
    )
    sa.Enum("direct", "request", name="permission_mode").create(op.get_bind(), checkfirst=True)
    permission_level = postgresql.ENUM(name="permission_level", create_type=False)
    permission_scope = postgresql.ENUM(name="permission_scope", create_type=False)
    permission_mode = postgresql.ENUM(name="permission_mode", create_type=False)

    op.create_table(
        "role_permissions",
        sa.Column(
            "role",
            postgresql.ENUM(name="user_role", create_type=False),
            nullable=False,
        ),
        sa.Column("permission_key", sa.String(length=100), nullable=False),
        sa.Column("level", permission_level, nullable=False),
        sa.Column("scope", permission_scope, nullable=False),
        sa.Column("mode", permission_mode, server_default=sa.text("'direct'"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("role <> 'super_admin'", name="ck_role_permissions_no_super_admin"),
    )
    op.create_index(
        op.f("ix_role_permissions_company_id"), "role_permissions", ["company_id"], unique=False
    )
    op.create_index(
        "uq_role_permissions_company_role_key",
        "role_permissions",
        ["company_id", "role", "permission_key"],
        unique=True,
    )

    op.execute("ALTER TABLE role_permissions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE role_permissions FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation_role_permissions ON role_permissions "
        "USING (company_id = current_setting('app.current_company_id', true)::uuid) "
        "WITH CHECK (company_id = current_setting('app.current_company_id', true)::uuid)"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP POLICY IF EXISTS tenant_isolation_role_permissions ON role_permissions")
    op.drop_index("uq_role_permissions_company_role_key", table_name="role_permissions")
    op.drop_index(op.f("ix_role_permissions_company_id"), table_name="role_permissions")
    op.drop_table("role_permissions")
    sa.Enum(name="permission_mode").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="permission_scope").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="permission_level").drop(op.get_bind(), checkfirst=True)
