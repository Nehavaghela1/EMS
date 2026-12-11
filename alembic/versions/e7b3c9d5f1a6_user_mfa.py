"""multi-factor authentication columns on users (package 1.11)

Revision ID: e7b3c9d5f1a6
Revises: d6a2b8c4e0f3
Create Date: 2026-12-11

`users` is one of the tables scoped in the repository layer rather than by RLS (Spec 8);
these columns follow it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e7b3c9d5f1a6"
down_revision: str | None = "d6a2b8c4e0f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_secret_enc", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("mfa_pending_secret_enc", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("mfa_enabled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("mfa_last_step", sa.BigInteger(), nullable=True))
    op.add_column(
        "users",
        sa.Column("mfa_recovery_hashes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    for column in (
        "mfa_recovery_hashes",
        "mfa_last_step",
        "mfa_enabled_at",
        "mfa_pending_secret_enc",
        "mfa_secret_enc",
    ):
        op.drop_column("users", column)
