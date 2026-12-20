"""statutory_configs.statutory_due_days (package 9, Part E)

Revision ID: b9d1f3a5c7e9
Revises: a7c9e1b3d5f8
Create Date: 2026-12-20 10:30:00.000000

A column on an existing tenant table (already under RLS). Empty by default: no statutory
due date is assumed; the company sets each one (Spec 12).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b9d1f3a5c7e9"
down_revision: str | Sequence[str] | None = "a7c9e1b3d5f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "statutory_configs",
        sa.Column(
            "statutory_due_days",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("statutory_configs", "statutory_due_days")
