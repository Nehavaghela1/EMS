"""projects_15_client_portal

Revision ID: f3c5d7e9a1b3
Revises: f2b4c6d8e0a2
Create Date: 2026-12-20 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "f3c5d7e9a1b3"
down_revision: str | None = "f2b4c6d8e0a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "client_users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("client_org_name", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("portal_enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "user_id", name="uq_client_users_company_user"),
    )
    op.create_index("ix_client_users_company_id", "client_users", ["company_id"])
    op.create_index("ix_client_users_user_id", "client_users", ["user_id"])
    enable_rls("client_users")

    op.create_table(
        "client_project_access",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "modules_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default='{"tasks": true, "milestones": true, "forums": false, "documents": true, "invoices": false}',
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["client_user_id"], ["client_users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id", "client_user_id", "project_id", name="uq_client_project_access"
        ),
    )
    op.create_index("ix_client_project_access_company_id", "client_project_access", ["company_id"])
    enable_rls("client_project_access")


def downgrade() -> None:
    op.drop_index("ix_client_project_access_company_id", table_name="client_project_access")
    op.drop_table("client_project_access")
    op.drop_index("ix_client_users_user_id", table_name="client_users")
    op.drop_index("ix_client_users_company_id", table_name="client_users")
    op.drop_table("client_users")
