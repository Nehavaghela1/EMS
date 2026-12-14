"""performance question bank, cycle questions, answers and cycle settings (work prompt 26)

Three tenant tables, each with RLS: the question bank (every version of every
question), the question versions a cycle asks, and the answers. Six settings columns
on performance_cycles, each with a server default so existing cycles keep working
as they did: scale 1-5, self review on, both reviewers, no minimum service.

Nothing to backfill: a company's bank is seeded the first time it is used.

Revision ID: e6f1a4b8c3d5
Revises: d5e9f3a7b2c4
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "e6f1a4b8c3d5"
down_revision: str | None = "d5e9f3a7b2c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list[sa.Column]:
    return [
        sa.Column(
            "company_id",
            sa.UUID(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), primary_key=True),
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
    ]


def upgrade() -> None:
    op.add_column(
        "performance_cycles",
        sa.Column("rating_scale", sa.String(20), nullable=False, server_default="one_to_five"),
    )
    op.add_column(
        "performance_cycles",
        sa.Column(
            "rating_labels",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "performance_cycles",
        sa.Column(
            "self_review_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
    )
    op.add_column(
        "performance_cycles",
        sa.Column("reviewers", sa.String(10), nullable=False, server_default="both"),
    )
    op.add_column(
        "performance_cycles",
        sa.Column("min_service_months", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "performance_cycles",
        sa.Column(
            "section_weightages",
            postgresql.JSONB(),
            nullable=False,
            # Existing cycles were scored on goals alone.
            server_default=sa.text("""'{"Goals": 100}'::jsonb"""),
        ),
    )

    op.create_table(
        "performance_questions",
        sa.Column("root_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("competency", sa.String(100), nullable=False),
        sa.Column("answer_type", sa.String(10), nullable=False),
        sa.Column("applies_to", sa.String(10), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_base(),
    )
    op.create_index("ix_performance_questions_company_id", "performance_questions", ["company_id"])
    op.create_index(
        "ix_performance_questions_company_root", "performance_questions", ["company_id", "root_id"]
    )
    enable_rls("performance_questions")

    op.create_table(
        "performance_cycle_questions",
        sa.Column(
            "cycle_id",
            sa.UUID(),
            sa.ForeignKey("performance_cycles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.UUID(),
            sa.ForeignKey("performance_questions.id"),
            nullable=False,
        ),
        sa.Column("display_order", sa.Integer(), nullable=False),
        *_base(),
        sa.UniqueConstraint("cycle_id", "question_id", name="uq_performance_cycle_questions"),
    )
    op.create_index(
        "ix_performance_cycle_questions_company_id", "performance_cycle_questions", ["company_id"]
    )
    op.create_index(
        "ix_performance_cycle_questions_cycle_id", "performance_cycle_questions", ["cycle_id"]
    )
    enable_rls("performance_cycle_questions")

    op.create_table(
        "performance_answers",
        sa.Column(
            "cycle_id",
            sa.UUID(),
            sa.ForeignKey("performance_cycles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reviewer_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reviewer_role", sa.String(10), nullable=False),
        sa.Column(
            "question_id",
            sa.UUID(),
            sa.ForeignKey("performance_questions.id"),
            nullable=False,
        ),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("yes_no", sa.Boolean(), nullable=True),
        sa.Column("text_answer", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        *_base(),
        sa.UniqueConstraint(
            "cycle_id",
            "employee_id",
            "reviewer_role",
            "question_id",
            name="uq_performance_answers_one_per_question",
        ),
    )
    op.create_index("ix_performance_answers_company_id", "performance_answers", ["company_id"])
    op.create_index("ix_performance_answers_cycle_id", "performance_answers", ["cycle_id"])
    enable_rls("performance_answers")


def downgrade() -> None:
    op.drop_table("performance_answers")
    op.drop_table("performance_cycle_questions")
    op.drop_table("performance_questions")
    for column in (
        "section_weightages",
        "min_service_months",
        "reviewers",
        "self_review_enabled",
        "rating_labels",
        "rating_scale",
    ):
        op.drop_column("performance_cycles", column)
