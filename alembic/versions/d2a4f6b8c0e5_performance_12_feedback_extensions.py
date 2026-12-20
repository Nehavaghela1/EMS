"""performance package 12 Parts F & G: feedback and appraisal review extensions

Revision ID: d2a4f6b8c0e5
Revises: d2a4f6b8c0e4
Create Date: 2026-12-20 15:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "d2a4f6b8c0e5"
down_revision: str | Sequence[str] | None = "d2a4f6b8c0e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "performance_feedbacks",
        *_base(),
        sa.Column(
            "recipient_id",
            UUID,
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "giver_id",
            UUID,
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("feedback_type", sa.String(30), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("is_anonymous", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    enable_rls("performance_feedbacks")

    op.create_table(
        "appraisal_review_extensions",
        *_base(),
        sa.Column(
            "cycle_id",
            UUID,
            sa.ForeignKey("performance_cycles.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "requested_by",
            UUID,
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("requested_deadline", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", UUID, nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
    )
    enable_rls("appraisal_review_extensions")


def downgrade() -> None:
    op.drop_table("appraisal_review_extensions")
    op.drop_table("performance_feedbacks")
