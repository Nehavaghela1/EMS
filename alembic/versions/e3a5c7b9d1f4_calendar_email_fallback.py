"""calendar_events.email_fallback: email a reminder too (package 9A, H6)

Revision ID: e3a5c7b9d1f4
Revises: d9e2f4a6b8c1
Create Date: 2026-12-20 09:00:00.000000

Existing reminders keep today's behaviour (no email); new ones more than an hour
ahead start with email on. No new table, so the existing RLS policy covers it.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e3a5c7b9d1f4"
down_revision: str | Sequence[str] | None = "d9e2f4a6b8c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "calendar_events",
        sa.Column("email_fallback", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("calendar_events", "email_fallback")
