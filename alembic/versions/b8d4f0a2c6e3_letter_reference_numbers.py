"""Issued letters carry a reference number (package 23, box 17)

letter_requests gains reference_number (LTR-2027-0001), reference_period ("", "2027" or
"2027-01") and reference_seq, all empty for letters already issued. A reference is
unique within a company. letter_requests already has row level security; nothing new
is a table.

Revision ID: b8d4f0a2c6e3
Revises: a7c3e9f1b5d2
Create Date: 2026-12-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8d4f0a2c6e3"
down_revision: str | None = "a7c3e9f1b5d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("letter_requests", sa.Column("reference_number", sa.String(40), nullable=True))
    op.add_column("letter_requests", sa.Column("reference_period", sa.String(7), nullable=True))
    op.add_column("letter_requests", sa.Column("reference_seq", sa.Integer(), nullable=True))
    op.create_index(
        "uq_letter_requests_reference",
        "letter_requests",
        ["company_id", "reference_number"],
        unique=True,
        postgresql_where=sa.text("reference_number IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_letter_requests_reference", table_name="letter_requests")
    op.drop_column("letter_requests", "reference_seq")
    op.drop_column("letter_requests", "reference_period")
    op.drop_column("letter_requests", "reference_number")
