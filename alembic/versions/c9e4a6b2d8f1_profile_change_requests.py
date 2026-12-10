"""profile_change_requests (phase 4, package 4.3)

Revision ID: c9e4a6b2d8f1
Revises: b6d2f8a4c1e7
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "c9e4a6b2d8f1"
down_revision: str | None = "b6d2f8a4c1e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    sa.Enum("pending", "approved", "rejected", "cancelled", name="profile_change_status").create(
        op.get_bind(), checkfirst=True
    )
    status = postgresql.ENUM(name="profile_change_status", create_type=False)
    op.create_table(
        "profile_change_requests",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("changes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("previous", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("status", status, nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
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
        "ix_profile_change_requests_company_id", "profile_change_requests", ["company_id"]
    )
    op.create_index(
        "ix_profile_change_requests_employee",
        "profile_change_requests",
        ["company_id", "employee_id"],
    )
    enable_rls("profile_change_requests")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON profile_change_requests")
    op.drop_table("profile_change_requests")
    sa.Enum(name="profile_change_status").drop(op.get_bind(), checkfirst=True)
