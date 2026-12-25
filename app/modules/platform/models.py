import enum
import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase, TimeStampedBase


class IndustryPreset(TimeStampedBase):
    """RLS: No — global seed data (Spec 7.8). Applied automatically when a
    company is approved (WP-05)."""

    __tablename__ = "industry_presets"
    __table_args__ = (Index("uq_industry_presets_industry_name", "industry_name", unique=True),)

    industry_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # [{"name": "Engineering", "description": "..."}, ...] — applied to
    # `departments` on approval (WP-05/WP-06).
    departments_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    # [{"name": "Annual Leave", "code": "annual", "annual_allowance": 18, ...}, ...]
    # — applied to `leave_types` once that table exists (WP-10).
    leave_types_json: Mapped[list] = mapped_column(JSONB, nullable=False)


class AuditLog(TimeStampedBase):
    """RLS: No — append-only (Spec 7.8). Does NOT inherit TenantBase:
    `company_id` here is nullable (platform-level events, e.g. a super-admin
    approving a company, genuinely have no tenant), and TenantBase's
    `company_id` is NOT NULL. Scoping is therefore enforced in
    AuditRepository, not by a policy — see the spec's own "why no RLS here"
    note (7.8) for the full reasoning: the standard policy's WITH CHECK
    would evaluate to NULL for a NULL company_id and make those rows
    impossible to insert at all.

    Append-only is enforced at the database level in the same migration
    that creates this table (`REVOKE UPDATE, DELETE ... FROM ems_app`), not
    merely by convention — see tests/integration/test_audit_log_append_only.py.
    """

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_company_id_created_at", "company_id", "created_at"),
        Index("ix_audit_logs_action", "action"),
    )

    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id"), nullable=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    # Denormalized so the log survives user deletion (Spec 7.8).
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    # Never contains a secret or full PII (Spec 7.8) — see AuditService.record's
    # docstring for how callers are expected to whitelist fields.
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)


class Notification(TenantBase):
    """RLS: Yes (Spec 7.8)."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_is_read", "user_id", "is_read"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    action_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)


class Announcement(TenantBase):
    """RLS: Yes (Spec 7.8)."""

    __tablename__ = "announcements"
    __table_args__ = (
        Index("ix_announcements_company_id_expires_at", "company_id", "expires_at"),
        Index("ix_announcements_department_id", "department_id"),
        Index("ix_announcements_group_id", "group_id"),
    )

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    target_role: Mapped[str] = mapped_column(
        String(50), nullable=False, default="all"
    )  # all, employee, manager, hr_admin
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    # Phase 3: the audience. A department post points at that department's
    # product-kept group; any other targeted post at the group HR chose.
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_groups.id", ondelete="RESTRICT"), nullable=True
    )


class FileObject(TenantBase):
    """RLS: Yes (Spec 7.8, 9.9)."""

    __tablename__ = "file_objects"
    __table_args__ = (Index("ix_file_objects_company_id", "company_id"),)

    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


RATE_SCHEME_GROUPS = ("epf_esi", "professional_tax", "income_tax", "social_security", "other")
RATE_CHECK_RESULTS = ("never", "baseline", "unchanged", "changed", "fetch_failed")
RATE_DRAFT_KINDS = ("statutory_rate", "pt_slabs", "tax_slabs", "no_numbers")
RATE_DRAFT_STATUSES = ("pending", "verified", "approved", "rejected")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class RateSource(TimeStampedBase):
    """RLS: No — platform data (5.9), like `statutory_rates`. A government page the daily
    check reads: when it changed, a draft is made. Scoped by the super_admin-only routes."""

    __tablename__ = "rate_sources"
    __table_args__ = (
        CheckConstraint(_in_list("scheme_group", RATE_SCHEME_GROUPS), name="ck_rate_sources_group"),
        CheckConstraint(_in_list("last_result", RATE_CHECK_RESULTS), name="ck_rate_sources_result"),
        CheckConstraint("interval_months BETWEEN 1 AND 24", name="ck_rate_sources_interval_months"),
        Index(
            "uq_rate_sources_country_state_group_url",
            "country",
            text("coalesce(state, '')"),
            "scheme_group",
            "source_url",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    country: Mapped[str] = mapped_column(String(2), nullable=False)
    state: Mapped[str | None] = mapped_column(String(50), nullable=True)
    scheme_group: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    interval_months: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    next_check_on: Mapped[date] = mapped_column(Date, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_checked_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_result: Mapped[str] = mapped_column(String(20), nullable=False, default="never")
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class RateChangeDraft(TimeStampedBase):
    """RLS: No — platform data (5.9). A proposed change to live rates: pending -> verified ->
    approved (or rejected). Only approval changes a rate row."""

    __tablename__ = "rate_change_drafts"
    __table_args__ = (
        CheckConstraint(_in_list("kind", RATE_DRAFT_KINDS), name="ck_rate_change_drafts_kind"),
        CheckConstraint(
            _in_list("status", RATE_DRAFT_STATUSES), name="ck_rate_change_drafts_status"
        ),
        Index("ix_rate_change_drafts_status", "status"),
    )

    source_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("rate_sources.id"), nullable=True, index=True
    )
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    state: Mapped[str | None] = mapped_column(String(50), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    proposed: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    # [{"url": ..., "fetched_at": ..., "hash": ...}] — what the page check read.
    fetched_sources: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sources_checked: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class RateReminderLog(TimeStampedBase):
    """RLS: No — platform data (5.9). One row per stale rate row and reminder, so the same
    row is reminded at most once per 30 days."""

    __tablename__ = "rate_reminder_log"
    __table_args__ = (Index("ix_rate_reminder_log_row", "row_kind", "row_id"),)

    row_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    row_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    reminded_on: Mapped[date] = mapped_column(Date, nullable=False)


class EmployeeDocument(TenantBase):
    """RLS: Yes (Spec 7.8)."""

    __tablename__ = "employee_documents"
    __table_args__ = (Index("ix_employee_documents_employee_id", "employee_id"),)

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    file_object_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("file_objects.id", ondelete="CASCADE"), nullable=False
    )
    document_type: Mapped[str] = mapped_column(
        String(100), nullable=False
    )  # kyc, offer_letter, passport, certificate, contract
    name: Mapped[str] = mapped_column(String(255), nullable=False)


# --- Approval engine (phase 4) ---


class ApprovalLevelKind(str, enum.Enum):
    """Who acts at one level of a flow."""

    reporting_manager = "reporting_manager"  # the requester's direct manager
    reporting_chain = "reporting_chain"  # any active manager up the chain (the rule before 4.x)
    department_head = "department_head"  # head of the requester's department
    role = "role"  # anyone holding a role (hr_admin includes owner)
    employee = "employee"  # one named person


class ApprovalStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class ApprovalStepAction(str, enum.Enum):
    approved = "approved"
    rejected = "rejected"
    skipped = "skipped"
    reminded = "reminded"
    escalated = "escalated"
    cancelled = "cancelled"


class ApprovalFlow(TenantBase):
    """RLS: Yes. One way a form gets approved. A form may have several flows; the first
    one (by position) whose group holds the requester is used, else the form's shipped
    default (``app/core/approval_forms.py``)."""

    __tablename__ = "approval_flows"
    __table_args__ = (Index("ix_approval_flows_company_form", "company_id", "form"),)

    form: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_groups.id", ondelete="RESTRICT"), nullable=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    turnaround_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    escalate_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hr_can_always_decide: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )


class ApprovalFlowLevel(TenantBase):
    """RLS: Yes. One level of a flow, in order."""

    __tablename__ = "approval_flow_levels"

    flow_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("approval_flows.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[ApprovalLevelKind] = mapped_column(
        Enum(ApprovalLevelKind, name="approval_level_kind"), nullable=False
    )
    role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=True
    )


class ApprovalRequest(TenantBase):
    """RLS: Yes. One running approval. The flow's levels are copied in when it starts
    (``levels``), so editing a flow never reroutes requests already in progress.
    ``current_level`` is an index into ``levels``; equal to ``len(levels)`` means the
    request fell through to HR level (no level resolved to anyone, or it escalated past
    the last one)."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        Index("uq_approval_requests_form_entity", "company_id", "form", "entity_id", unique=True),
        Index("ix_approval_requests_company_status", "company_id", "status"),
    )

    form: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    requester_employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    flow_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("approval_flows.id", ondelete="SET NULL"), nullable=True
    )
    levels: Mapped[list] = mapped_column(JSONB, nullable=False)
    hr_can_always_decide: Mapped[bool] = mapped_column(Boolean, nullable=False)
    turnaround_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    escalate_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_level: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    level_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(ApprovalStatus, name="approval_status"), nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApprovalRequestStep(TenantBase):
    """RLS: Yes. The history of a request: every decision, skip, reminder and escalation."""

    __tablename__ = "approval_request_steps"

    request_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[ApprovalStepAction] = mapped_column(
        Enum(ApprovalStepAction, name="approval_step_action"), nullable=False
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    comment: Mapped[str | None] = mapped_column(String(500), nullable=True)


# --- Templates (phase 5) ---


class MessageTemplate(TenantBase):
    """RLS: Yes. A company's own wording for one template in
    ``app/core/template_catalogue.py``. No row means the shipped default applies;
    resetting a template deletes the row."""

    __tablename__ = "message_templates"
    __table_args__ = (Index("uq_message_templates_company_key", "company_id", "key", unique=True),)

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class NotificationPreference(TenantBase):
    """RLS: Yes. A company's switches for one (event, recipient) of the notification
    registry (``app/core/notification_events.py``). No row means on, as always."""

    __tablename__ = "notification_preferences"
    __table_args__ = (
        Index(
            "uq_notification_preferences_company_event_recipient",
            "company_id",
            "event",
            "recipient",
            unique=True,
        ),
    )

    event: Mapped[str] = mapped_column(String(100), nullable=False)
    recipient: Mapped[str] = mapped_column(String(30), nullable=False)
    in_app: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    email: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


# --- Saved views (Zoho "Create View") ---


class SavedViewVisibility(str, enum.Enum):
    private = "private"  # the creator only
    everyone = "everyone"  # every user of the company
    specific = "specific"  # users matching any row of saved_view_shares


class SavedView(TenantBase):
    """RLS: Yes. One user's named column set and filter for one list screen."""

    __tablename__ = "saved_views"
    __table_args__ = (
        Index("ix_saved_views_company_entity", "company_id", "entity"),
        Index(
            "uq_saved_views_one_default",
            "company_id",
            "created_by",
            "entity",
            unique=True,
            postgresql_where=text("is_default AND deleted_at IS NULL"),
        ),
        # Package 20 (O33): at most one company default view per list.
        Index(
            "uq_saved_views_one_company_default",
            "company_id",
            "entity",
            unique=True,
            postgresql_where=text("is_company_default AND deleted_at IS NULL"),
        ),
        CheckConstraint(
            "NOT is_company_default OR visibility = 'everyone'",
            name="ck_saved_views_company_default_everyone",
        ),
    )

    entity: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    #: What everyone in the company sees on this list before choosing a view of their own.
    is_company_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    visibility: Mapped[SavedViewVisibility] = mapped_column(
        Enum(SavedViewVisibility, name="saved_view_visibility"), nullable=False
    )
    columns_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    criteria_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    #: Package 20 (O29, O30): column widths, frozen leading columns and row density.
    layout_json: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


class SavedViewShare(TenantBase):
    """RLS: Yes. One audience of a ``specific`` view: exactly one of a user, a department,
    a role or a location."""

    __tablename__ = "saved_view_shares"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(user_id, department_id, role, location_id) = 1",
            name="ck_saved_view_shares_exactly_one",
        ),
        CheckConstraint(
            "role IS NULL OR role IN ('owner', 'hr_admin', 'manager', 'employee')",
            name="ck_saved_view_shares_role",
        ),
    )

    view_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("saved_views.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE"), nullable=True
    )
    role: Mapped[str | None] = mapped_column(Text, nullable=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("company_locations.id", ondelete="CASCADE"), nullable=True
    )


# --- Dashboards and calendar (package UI-03) ---

DASHBOARD_TYPES = ("employee", "manager", "hr", "owner")
CALENDAR_EVENT_KINDS = ("note", "task", "reminder", "meeting", "deadline")


class DashboardLayout(TenantBase):
    """RLS: Yes. One user's arrangement of one dashboard: which cards show, in what order.
    Kept on the server so it follows the user to a new device."""

    __tablename__ = "dashboard_layouts"
    __table_args__ = (
        Index(
            "uq_dashboard_layouts_user_type",
            "company_id",
            "user_id",
            "dashboard_type",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(
            "dashboard_type IN ('employee', 'manager', 'hr', 'owner')",
            name="ck_dashboard_layouts_type",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    dashboard_type: Mapped[str] = mapped_column(Text, nullable=False)
    # [{"id": "leave_balance", "visible": true}, ...] in display order.
    cards_json: Mapped[list] = mapped_column(JSONB, nullable=False)


class CalendarEvent(TenantBase):
    """RLS: Yes. A note, task or reminder a user puts on their own calendar. A reminder
    with ``remind_at`` is fired once by the beat sweep, which sets ``reminded_at``."""

    __tablename__ = "calendar_events"
    __table_args__ = (
        Index("ix_calendar_events_owner_date", "company_id", "owner_user_id", "event_date"),
        Index(
            "ix_calendar_events_due",
            "remind_at",
            postgresql_where=text("reminded_at IS NULL AND deleted_at IS NULL"),
        ),
        CheckConstraint(
            "kind IN ('note', 'task', 'reminder', 'meeting', 'deadline')",
            name="ck_calendar_events_kind",
        ),
    )

    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    event_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    remind_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 9A H6: also email the owner when the reminder fires.
    email_fallback: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )


class ApprovalDelegation(TenantBase):
    """Manager-to-delegate approval routing window (Package 18, S41)."""

    __tablename__ = "approval_delegations"
    __table_args__ = (
        Index("ix_approval_delegations_company_delegator", "company_id", "delegator_id"),
        Index("ix_approval_delegations_company_delegate", "company_id", "delegate_id"),
        CheckConstraint("end_date >= start_date", name="ck_approval_delegations_dates"),
    )

    delegator_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    delegate_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    approval_type: Mapped[str] = mapped_column(Text, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    ended_early_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


# -- support (package 19, SETTINGS_SPEC S46–S52) ----------------------------------------

SUPPORT_TICKET_STATUSES = ("open", "in_progress", "waiting_on_company", "resolved", "closed")
SUPPORT_DELIVERY_STATUSES = ("pending", "sent", "failed")
SUPPORT_MESSAGE_SIDES = ("company", "support")


class SupportTicket(TenantBase):
    """RLS: Yes. A ticket a company admin raised to the product's support team (S46).
    Saved before any send is tried, so a failed send never loses it (A3); the delivery
    columns record what happened and drive the retry."""

    __tablename__ = "support_tickets"
    __table_args__ = (
        Index("ix_support_tickets_company_id", "company_id"),
        Index("uq_support_tickets_company_number", "company_id", "number", unique=True),
        Index("ix_support_tickets_delivery_status", "delivery_status"),
        CheckConstraint(
            _in_list("status", SUPPORT_TICKET_STATUSES), name="ck_support_tickets_status"
        ),
        CheckConstraint(
            _in_list("delivery_status", SUPPORT_DELIVERY_STATUSES),
            name="ck_support_tickets_delivery_status",
        ),
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="open")
    raised_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    attachment_file_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    delivery_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    delivery_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    #: Why the last send failed, in words safe to show the super admin (never a secret).
    delivery_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SupportTicketMessage(TenantBase):
    """RLS: Yes. One reply in a ticket's thread (S51), from the company or from support."""

    __tablename__ = "support_ticket_messages"
    __table_args__ = (
        Index("ix_support_ticket_messages_company_id", "company_id"),
        Index("ix_support_ticket_messages_ticket", "ticket_id"),
        CheckConstraint(
            _in_list("side", SUPPORT_MESSAGE_SIDES), name="ck_support_ticket_messages_side"
        ),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    side: Mapped[str] = mapped_column(String(10), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)


class SupportDestination(TimeStampedBase):
    """RLS: No — platform configuration (S48), read and written only through the super
    admin's platform routes and the delivery task; no company route selects it. The row
    with ``company_id`` NULL is the platform default; a row with a company is that
    company's override (S49)."""

    __tablename__ = "support_destinations"
    __table_args__ = (
        Index(
            "uq_support_destinations_company",
            "company_id",
            unique=True,
            postgresql_where=text("company_id IS NOT NULL"),
        ),
    )

    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=True
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    subject_template: Mapped[str | None] = mapped_column(String(255), nullable=True)
    body_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
