"""Onboarding (package 21, ONBOARDING_VIEWS_SPEC O1–O22): tables only, no logic.

Six tenant tables, each with its RLS policy in migration ``e5a7c9b1d3f6``:

- ``candidates``: a person offered a place who is not yet an employee (O4). Its own
  lifecycle (O5); kept and linked to the employee after conversion (O6).
- ``candidate_invites``: every invite, re-invite and scheduled invite, with its outcome
  (O11, O12, O14). The invite link's secret is never stored here, only on the candidate
  as a hash.
- ``onboarding_invite_templates``: named invite emails, one default (O15, O17).
- ``onboarding_task_templates``: the onboarding checklist (O19).
- ``candidate_tasks``: one candidate's tasks, created from the checklist.
- ``candidate_documents``: one candidate's document checklist (O21).
"""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


class CandidateStatus(str, enum.Enum):
    """O5, in order. ``withdrawn`` may follow any status but ``converted``."""

    draft = "draft"
    invited = "invited"
    details_submitted = "details_submitted"
    documents_verified = "documents_verified"
    converted = "converted"
    withdrawn = "withdrawn"


class InviteStatus(str, enum.Enum):
    scheduled = "scheduled"
    sent = "sent"
    failed = "failed"
    cancelled = "cancelled"


class TaskOwnerRole(str, enum.Enum):
    """Who does a task, by role (O19): the company's HR, the reporting manager, the new
    joiner, or the company admin (owner)."""

    hr = "hr"
    manager = "manager"
    new_joiner = "new_joiner"
    admin = "admin"


class TaskTrigger(str, enum.Enum):
    """When a checklist task is created for a candidate (O19)."""

    invite = "invite"
    conversion = "conversion"


class CandidateTaskStatus(str, enum.Enum):
    open = "open"
    done = "done"
    skipped = "skipped"


class CandidateDocumentStatus(str, enum.Enum):
    """O21: required → uploaded → verified, or rejected with a reason (and uploaded again)."""

    required = "required"
    uploaded = "uploaded"
    verified = "verified"
    rejected = "rejected"


def _in(column: str, enum_cls: type[enum.Enum]) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in enum_cls)})"


class Candidate(TenantBase):
    """RLS: Yes. O4–O8."""

    __tablename__ = "candidates"
    __table_args__ = (
        CheckConstraint(_in("status", CandidateStatus), name="ck_candidates_status"),
        Index("ix_candidates_status", "company_id", "status"),
        Index("uq_candidates_employee", "employee_id", unique=True),
        Index("ix_candidates_invite_token_hash", "invite_token_hash"),
    )

    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    #: Where invites go: the candidate's own address (they have no work inbox yet).
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    #: The work address the employee record gets; the personal one when empty.
    work_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    position: Mapped[str | None] = mapped_column(String(150), nullable=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    location_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("company_locations.id", ondelete="SET NULL"),
        nullable=True,
    )
    designation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("designations.id", ondelete="SET NULL"), nullable=True
    )
    employment_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="full_time"
    )
    reporting_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    buddy_employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    joining_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="draft")
    withdrawn_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: SHA-256 of the current invite link's secret; the secret itself is never stored.
    invite_token_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    invite_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: What the candidate submitted on the pre-joining form.
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    details_submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class CandidateInvite(TenantBase):
    """RLS: Yes. One invite event (O11, O12, O14)."""

    __tablename__ = "candidate_invites"
    __table_args__ = (
        CheckConstraint(_in("status", InviteStatus), name="ck_candidate_invites_status"),
        Index("ix_candidate_invites_candidate", "candidate_id"),
        Index("ix_candidate_invites_due", "status", "scheduled_for"),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    is_reinvite: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    #: A scheduled invite fires on this date (UTC); None for one sent at once.
    scheduled_for: Mapped[date | None] = mapped_column(Date, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_to: Mapped[str | None] = mapped_column(String(255), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("onboarding_invite_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class OnboardingInviteTemplate(TenantBase):
    """RLS: Yes. A named invite email (O15, O17). Rendered by the template engine
    (``app/core/template_catalogue.py``) with ``ONBOARDING_INVITE``'s merge fields."""

    __tablename__ = "onboarding_invite_templates"
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class OnboardingTaskTemplate(TenantBase):
    """RLS: Yes. One checklist task (O19). ``department_id`` / ``designation_id`` narrow
    it to candidates joining that department or designation (box 3)."""

    __tablename__ = "onboarding_task_templates"
    __table_args__ = (
        CheckConstraint(_in("owner_role", TaskOwnerRole), name="ck_onboarding_task_owner"),
        CheckConstraint(_in("trigger", TaskTrigger), name="ck_onboarding_task_trigger"),
        CheckConstraint(
            "due_offset_days BETWEEN -365 AND 365", name="ck_onboarding_task_due_offset"
        ),
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    owner_role: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Days from the joining date: -3 is three days before, 5 is five days after.
    due_offset_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    blocks_conversion: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    trigger: Mapped[str] = mapped_column(String(20), nullable=False, server_default="invite")
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE"), nullable=True
    )
    designation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("designations.id", ondelete="CASCADE"), nullable=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class CandidateTask(TenantBase):
    """RLS: Yes. One task on one candidate's checklist."""

    __tablename__ = "candidate_tasks"
    __table_args__ = (
        CheckConstraint(_in("status", CandidateTaskStatus), name="ck_candidate_tasks_status"),
        CheckConstraint(_in("owner_role", TaskOwnerRole), name="ck_candidate_tasks_owner"),
        Index("ix_candidate_tasks_candidate", "candidate_id"),
        Index("uq_candidate_tasks_template", "candidate_id", "template_id", unique=True),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("onboarding_task_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_role: Mapped[str] = mapped_column(String(20), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    blocks_conversion: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="open")
    completed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CandidateDocument(TenantBase):
    """RLS: Yes. One line of a candidate's document checklist (O21)."""

    __tablename__ = "candidate_documents"
    __table_args__ = (
        CheckConstraint(
            _in("status", CandidateDocumentStatus), name="ck_candidate_documents_status"
        ),
        Index("uq_candidate_documents_type", "candidate_id", "document_type", unique=True),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False
    )
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="required")
    file_object_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("file_objects.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
