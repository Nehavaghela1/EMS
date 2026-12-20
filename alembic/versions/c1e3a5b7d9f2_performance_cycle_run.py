"""performance cycle run: wizard columns + roster, reviewers, forms, entries, hikes (package 10)

Revision ID: c1e3a5b7d9f2
Revises: b9d1f3a5c7e9
Create Date: 2026-12-20 12:00:00.000000

Five tenant tables, each with its RLS policy in this migration (Rule 1). The cycle
stores its resolved configuration in ``config`` so it never reads the template live
(PERFORMANCE_SPEC 55).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "c1e3a5b7d9f2"
down_revision: str | Sequence[str] | None = "b9d1f3a5c7e9"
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
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def _fk(name: str, target: str, ondelete: str | None = "CASCADE", nullable: bool = False):
    return sa.Column(
        name, UUID, sa.ForeignKey(target, ondelete=ondelete), nullable=nullable, index=True
    )


def upgrade() -> None:
    cols = [
        sa.Column("kind", sa.String(10), nullable=False, server_default="appraisal"),
        sa.Column("source", sa.String(10), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("guideline_document_url", sa.String(500), nullable=True),
        sa.Column(
            "applicability",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("salary_currency", sa.String(3), nullable=True),
        sa.Column("config", postgresql.JSONB(), nullable=True),
        sa.Column(
            "periods", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("default_hike_percent", sa.Numeric(5, 2), nullable=True),
        sa.Column("hike_push_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hike_pushed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "anonymity_allowed", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("rating_lock", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    ]
    for col in cols:
        op.add_column("performance_cycles", col)

    op.create_table(
        "performance_cycle_members",
        *_base(),
        _fk("cycle_id", "performance_cycles.id"),
        _fk("employee_id", "employees.id"),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("excluded", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("final_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("band_name", sa.String(100), nullable=True),
        sa.Column("extension_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("cycle_id", "employee_id", name="uq_performance_cycle_members"),
    )
    enable_rls("performance_cycle_members")

    op.create_table(
        "performance_cycle_reviewers",
        *_base(),
        _fk("cycle_id", "performance_cycles.id"),
        _fk("employee_id", "employees.id"),
        sa.Column("level_order", sa.Integer(), nullable=False),
        _fk("reviewer_employee_id", "employees.id"),
        sa.Column(
            "requires_approval", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("assigned_by", sa.String(10), nullable=False),
        sa.UniqueConstraint(
            "cycle_id", "employee_id", "level_order", name="uq_performance_cycle_reviewers"
        ),
    )
    enable_rls("performance_cycle_reviewers")

    op.create_table(
        "appraisal_forms",
        *_base(),
        _fk("cycle_id", "performance_cycles.id"),
        _fk("employee_id", "employees.id"),
        sa.Column("form_type", sa.String(12), nullable=False),
        _fk("author_employee_id", "employees.id"),
        sa.Column("level_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "rater_assignment_id",
            UUID,
            sa.ForeignKey("review_raters.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("is_anonymous", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("document_url", sa.String(500), nullable=True),
        sa.Column("overall_comment", sa.Text(), nullable=True),
        sa.Column("return_reason", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("score", sa.Numeric(6, 2), nullable=True),
        sa.UniqueConstraint(
            "cycle_id",
            "employee_id",
            "form_type",
            "author_employee_id",
            "level_order",
            name="uq_appraisal_forms_one_per_author",
        ),
        sa.CheckConstraint(
            "form_type IN ('self', 'multi_rater', 'manager')", name="ck_appraisal_forms_type"
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'submitted', 'pending_approval', 'returned', 'approved')",
            name="ck_appraisal_forms_status",
        ),
    )
    enable_rls("appraisal_forms")

    op.create_table(
        "appraisal_form_entries",
        *_base(),
        _fk("form_id", "appraisal_forms.id"),
        sa.Column("method", sa.String(30), nullable=False),
        sa.Column("item_key", sa.String(64), nullable=False),
        sa.Column("item_label", sa.String(500), nullable=False),
        sa.Column("rating", sa.Numeric(5, 2), nullable=True),
        sa.Column("is_na", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.UniqueConstraint("form_id", "method", "item_key", name="uq_appraisal_form_entries_item"),
    )
    enable_rls("appraisal_form_entries")

    op.create_table(
        "performance_cycle_hikes",
        *_base(),
        _fk("cycle_id", "performance_cycles.id"),
        _fk("employee_id", "employees.id"),
        sa.Column("current_ctc", sa.Numeric(14, 2), nullable=False),
        sa.Column("hike_percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("new_ctc", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("proposed_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("salary_id", UUID, sa.ForeignKey("employee_salaries.id"), nullable=True),
        sa.Column("pushed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("push_error", sa.String(300), nullable=True),
        sa.UniqueConstraint("cycle_id", "employee_id", name="uq_performance_cycle_hikes"),
        sa.CheckConstraint(
            "status IN ('proposed', 'approved', 'pushed', 'failed')",
            name="ck_performance_cycle_hikes_status",
        ),
    )
    enable_rls("performance_cycle_hikes")


def downgrade() -> None:
    for table in (
        "performance_cycle_hikes",
        "appraisal_form_entries",
        "appraisal_forms",
        "performance_cycle_reviewers",
        "performance_cycle_members",
    ):
        op.drop_table(table)
    for col in (
        "published_at",
        "started_at",
        "submitted_at",
        "rating_lock",
        "anonymity_allowed",
        "hike_pushed_at",
        "hike_push_at",
        "default_hike_percent",
        "periods",
        "config",
        "salary_currency",
        "applicability",
        "guideline_document_url",
        "note",
        "source",
        "kind",
    ):
        op.drop_column("performance_cycles", col)
