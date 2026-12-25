"""shift roster changes (package 22, ONBOARDING_VIEWS_SPEC O38)

One tenant table with its RLS policy here: ``shift_roster_changes`` — roster-grid drags
held as drafts until the roster is published, and swaps waiting for their approver.

Revision ID: c9e1a3b5d7f2
Revises: b8d4f0a2c6e3
Create Date: 2026-12-26 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "c9e1a3b5d7f2"
down_revision: str | None = "b8d4f0a2c6e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
NAME = "shift_roster_changes"


def upgrade() -> None:
    op.create_table(
        NAME,
        sa.Column("id", UUID, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("employee_id", UUID, nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("shift_id", UUID, nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("swap_id", UUID, nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("requested_by", UUID, nullable=True),
        sa.Column("decided_by", UUID, nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"]),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint("kind IN ('assign', 'swap')", name="ck_shift_roster_changes_kind"),
        sa.CheckConstraint(
            "status IN ('draft', 'pending', 'applied', 'rejected', 'discarded')",
            name="ck_shift_roster_changes_status",
        ),
        sa.CheckConstraint(
            "(kind = 'swap') = (swap_id IS NOT NULL)", name="ck_shift_roster_changes_swap"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{NAME}_company_id", NAME, ["company_id"])
    op.create_index(f"ix_{NAME}_swap_id", NAME, ["swap_id"])
    op.create_index(
        "uq_shift_roster_changes_open",
        NAME,
        ["employee_id", "date"],
        unique=True,
        postgresql_where=sa.text("status IN ('draft', 'pending') AND deleted_at IS NULL"),
    )
    enable_rls(NAME)


def downgrade() -> None:
    op.drop_table(NAME)
