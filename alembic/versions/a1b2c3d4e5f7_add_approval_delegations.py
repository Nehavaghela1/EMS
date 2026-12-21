"""add approval_delegations table

Revision ID: a1b2c3d4e5f7
Revises: f4d6e8a0b2c4
Create Date: 2026-12-20 23:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "a1b2c3d4e5f7"
down_revision: str | Sequence[str] | None = "f4d6e8a0b2c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approval_delegations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "delegator_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "delegate_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("approval_type", sa.Text(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("ended_early_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("end_date >= start_date", name="ck_approval_delegations_dates"),
    )
    op.create_index(
        "ix_approval_delegations_company_id",
        "approval_delegations",
        ["company_id"],
    )
    op.create_index(
        "ix_approval_delegations_company_delegator",
        "approval_delegations",
        ["company_id", "delegator_id"],
    )
    op.create_index(
        "ix_approval_delegations_company_delegate",
        "approval_delegations",
        ["company_id", "delegate_id"],
    )
    enable_rls("approval_delegations")


def downgrade() -> None:
    op.drop_index("ix_approval_delegations_company_id", table_name="approval_delegations")
    op.drop_index("ix_approval_delegations_company_delegate", table_name="approval_delegations")
    op.drop_index("ix_approval_delegations_company_delegator", table_name="approval_delegations")
    op.drop_table("approval_delegations")
