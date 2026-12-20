"""performance package 12 Part A: continuous review programs, check-ins, and extensions

Revision ID: d2a4f6b8c0e2
Revises: c1e3a5b7d9f2
Create Date: 2026-12-20 14:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "d2a4f6b8c0e2"
down_revision: str | Sequence[str] | None = "c1e3a5b7d9f2"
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
        "continuous_review_programs",
        *_base(),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column(
            "frequency",
            sa.String(20),
            nullable=False,
            server_default="monthly",
        ),
        sa.Column("custom_interval_days", sa.Integer(), nullable=True),
        sa.Column(
            "self_review_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "publish_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("rating_scale_max", sa.Integer(), nullable=False, server_default=sa.text("5")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", UUID, nullable=True),
    )
    enable_rls("continuous_review_programs")

    op.create_table(
        "continuous_review_checkins",
        *_base(),
        sa.Column(
            "program_id",
            UUID,
            sa.ForeignKey("continuous_review_programs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "employee_id",
            UUID,
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "reviewer_id",
            UUID,
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column(
            "self_entries",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("self_overall_comment", sa.Text(), nullable=True),
        sa.Column("self_submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reviewer_entries",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("reviewer_overall_rating", sa.Numeric(5, 2), nullable=True),
        sa.Column("reviewer_overall_comment", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    enable_rls("continuous_review_checkins")

    op.create_table(
        "continuous_review_extensions",
        *_base(),
        sa.Column(
            "checkin_id",
            UUID,
            sa.ForeignKey("continuous_review_checkins.id", ondelete="CASCADE"),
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
        sa.Column(
            "reviewed_by",
            UUID,
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
    )
    enable_rls("continuous_review_extensions")


def downgrade() -> None:
    op.drop_table("continuous_review_extensions")
    op.drop_table("continuous_review_checkins")
    op.drop_table("continuous_review_programs")
