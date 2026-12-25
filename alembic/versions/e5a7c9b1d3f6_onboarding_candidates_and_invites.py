"""onboarding (package 21, ONBOARDING_VIEWS_SPEC O1–O22)

Six tenant tables, each with its RLS policy here: ``candidates``,
``onboarding_invite_templates``, ``candidate_invites``, ``onboarding_task_templates``,
``candidate_tasks`` and ``candidate_documents``.

Revision ID: e5a7c9b1d3f6
Revises: d4f6a8c0e2b4
Create Date: 2026-12-25 21:00:00.000000
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "e5a7c9b1d3f6"
down_revision: str | None = "d4f6a8c0e2b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("company_id", UUID, nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    ]


def _users_fk(column: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], ["users.id"], ondelete="SET NULL")


def _tenant_table(name: str, *columns: Any) -> None:
    op.create_table(name, *_base(), *columns)
    op.create_index(f"ix_{name}_company_id", name, ["company_id"])
    enable_rls(name)


def upgrade() -> None:
    _tenant_table(
        "candidates",
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("work_email", sa.String(255), nullable=True),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("position", sa.String(150), nullable=True),
        sa.Column("department_id", UUID, nullable=True),
        sa.Column("location_id", UUID, nullable=True),
        sa.Column("designation_id", UUID, nullable=True),
        sa.Column("employment_type", sa.String(20), nullable=False, server_default="full_time"),
        sa.Column("reporting_manager_id", UUID, nullable=True),
        sa.Column("buddy_employee_id", UUID, nullable=True),
        sa.Column("joining_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
        sa.Column("withdrawn_reason", sa.String(500), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invite_token_hash", sa.Text(), nullable=True),
        sa.Column("invite_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invite_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_invited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("details_submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("employee_id", UUID, nullable=True),
        sa.Column("converted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", UUID, nullable=True),
        sa.CheckConstraint(
            "status IN ('draft', 'invited', 'details_submitted', 'documents_verified', "
            "'converted', 'withdrawn')",
            name="ck_candidates_status",
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["location_id"], ["company_locations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["designation_id"], ["designations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reporting_manager_id"], ["employees.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["buddy_employee_id"], ["employees.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="RESTRICT"),
        _users_fk("created_by"),
    )
    op.create_index("ix_candidates_status", "candidates", ["company_id", "status"])
    op.create_index("uq_candidates_employee", "candidates", ["employee_id"], unique=True)
    op.create_index("ix_candidates_invite_token_hash", "candidates", ["invite_token_hash"])

    _tenant_table(
        "onboarding_invite_templates",
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("updated_by", UUID, nullable=True),
        _users_fk("updated_by"),
    )

    _tenant_table(
        "candidate_invites",
        sa.Column("candidate_id", UUID, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("is_reinvite", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("scheduled_for", sa.Date(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_to", sa.String(255), nullable=True),
        sa.Column("failure_reason", sa.String(300), nullable=True),
        sa.Column("template_id", UUID, nullable=True),
        sa.Column("requested_by", UUID, nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", UUID, nullable=True),
        sa.CheckConstraint(
            "status IN ('scheduled', 'sent', 'failed', 'cancelled')",
            name="ck_candidate_invites_status",
        ),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["template_id"], ["onboarding_invite_templates.id"], ondelete="SET NULL"
        ),
        _users_fk("requested_by"),
        _users_fk("cancelled_by"),
    )
    op.create_index("ix_candidate_invites_candidate", "candidate_invites", ["candidate_id"])
    op.create_index("ix_candidate_invites_due", "candidate_invites", ["status", "scheduled_for"])

    _tenant_table(
        "onboarding_task_templates",
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("owner_role", sa.String(20), nullable=False),
        sa.Column("due_offset_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "blocks_conversion", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("trigger", sa.String(20), nullable=False, server_default="invite"),
        sa.Column("department_id", UUID, nullable=True),
        sa.Column("designation_id", UUID, nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.CheckConstraint(
            "owner_role IN ('hr', 'manager', 'new_joiner', 'admin')",
            name="ck_onboarding_task_owner",
        ),
        sa.CheckConstraint(
            "trigger IN ('invite', 'conversion')", name="ck_onboarding_task_trigger"
        ),
        sa.CheckConstraint(
            "due_offset_days BETWEEN -365 AND 365", name="ck_onboarding_task_due_offset"
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["designation_id"], ["designations.id"], ondelete="CASCADE"),
    )

    _tenant_table(
        "candidate_tasks",
        sa.Column("candidate_id", UUID, nullable=False),
        sa.Column("template_id", UUID, nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("owner_role", sa.String(20), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column(
            "blocks_conversion", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("completed_by", UUID, nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'done', 'skipped')", name="ck_candidate_tasks_status"
        ),
        sa.CheckConstraint(
            "owner_role IN ('hr', 'manager', 'new_joiner', 'admin')",
            name="ck_candidate_tasks_owner",
        ),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["template_id"], ["onboarding_task_templates.id"], ondelete="SET NULL"
        ),
        _users_fk("completed_by"),
    )
    op.create_index("ix_candidate_tasks_candidate", "candidate_tasks", ["candidate_id"])
    op.create_index(
        "uq_candidate_tasks_template",
        "candidate_tasks",
        ["candidate_id", "template_id"],
        unique=True,
    )

    _tenant_table(
        "candidate_documents",
        sa.Column("candidate_id", UUID, nullable=False),
        sa.Column("document_type", sa.String(50), nullable=False),
        sa.Column("is_mandatory", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(20), nullable=False, server_default="required"),
        sa.Column("file_object_id", UUID, nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("reviewed_by", UUID, nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('required', 'uploaded', 'verified', 'rejected')",
            name="ck_candidate_documents_status",
        ),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["file_object_id"], ["file_objects.id"], ondelete="SET NULL"),
        _users_fk("reviewed_by"),
    )
    op.create_index(
        "uq_candidate_documents_type",
        "candidate_documents",
        ["candidate_id", "document_type"],
        unique=True,
    )


def downgrade() -> None:
    for name in (
        "candidate_documents",
        "candidate_tasks",
        "onboarding_task_templates",
        "candidate_invites",
        "onboarding_invite_templates",
        "candidates",
    ):
        op.drop_table(name)
