"""chat_user_settings: a person's chat theme (package 9A, G5)

Revision ID: d9e2f4a6b8c1
Revises: c7d1e9a3b5f2
Create Date: 2026-12-20 08:30:00.000000

One row per employee who changed a chat setting; no row means the plain theme.
Tenant table with its RLS policy here.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "d9e2f4a6b8c1"
down_revision: str | Sequence[str] | None = "c7d1e9a3b5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chat_user_settings",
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
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("theme", sa.String(30), nullable=False, server_default="plain"),
        sa.UniqueConstraint("employee_id", name="uq_chat_user_settings_employee"),
    )
    enable_rls("chat_user_settings")


def downgrade() -> None:
    op.drop_table("chat_user_settings")
