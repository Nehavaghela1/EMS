"""shift margins and automatic check-out (phase 7)

Revision ID: d9a5b1c7e3f6
Revises: c8f4a0b6d2e5
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9a5b1c7e3f6"
down_revision: str | None = "c8f4a0b6d2e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("shifts", sa.Column("margin_before_minutes", sa.Integer(), nullable=True))
    op.add_column("shifts", sa.Column("margin_after_minutes", sa.Integer(), nullable=True))
    op.add_column("shifts", sa.Column("auto_checkout_after_minutes", sa.Integer(), nullable=True))
    op.execute("ALTER TYPE punch_source ADD VALUE IF NOT EXISTS 'system'")


def downgrade() -> None:
    op.drop_column("shifts", "auto_checkout_after_minutes")
    op.drop_column("shifts", "margin_after_minutes")
    op.drop_column("shifts", "margin_before_minutes")
