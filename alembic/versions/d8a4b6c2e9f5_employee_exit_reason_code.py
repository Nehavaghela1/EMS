"""employees.exit_reason_code (phase 6, offboarding)

Revision ID: d8a4b6c2e9f5
Revises: c7f3a9d5e1b8
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8a4b6c2e9f5"
down_revision: str | None = "c7f3a9d5e1b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("exit_reason_code", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("employees", "exit_reason_code")
