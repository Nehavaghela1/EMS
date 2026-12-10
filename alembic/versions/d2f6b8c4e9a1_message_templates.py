"""message_templates (phase 5, package 5.1)

Revision ID: d2f6b8c4e9a1
Revises: c9e4a6b2d8f1
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "d2f6b8c4e9a1"
down_revision: str | None = "c9e4a6b2d8f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "message_templates",
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "updated_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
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
    op.create_index("ix_message_templates_company_id", "message_templates", ["company_id"])
    op.create_index(
        "uq_message_templates_company_key", "message_templates", ["company_id", "key"], unique=True
    )
    enable_rls("message_templates")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON message_templates")
    op.drop_table("message_templates")
