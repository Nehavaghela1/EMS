"""notification_preferences (phase 5, package 5.2)

Revision ID: e8a3c1d5f7b2
Revises: d2f6b8c4e9a1
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "e8a3c1d5f7b2"
down_revision: str | None = "d2f6b8c4e9a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_preferences",
        sa.Column("event", sa.String(100), nullable=False),
        sa.Column("recipient", sa.String(30), nullable=False),
        sa.Column("in_app", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("email", sa.Boolean(), nullable=False, server_default=sa.text("true")),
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
        "ix_notification_preferences_company_id", "notification_preferences", ["company_id"]
    )
    op.create_index(
        "uq_notification_preferences_company_event_recipient",
        "notification_preferences",
        ["company_id", "event", "recipient"],
        unique=True,
    )
    enable_rls("notification_preferences")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON notification_preferences")
    op.drop_table("notification_preferences")
