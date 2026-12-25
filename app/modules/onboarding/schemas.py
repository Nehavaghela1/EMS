"""Onboarding request and response shapes (package 21). No logic.

No response here carries an invite secret or its hash (O13): the secret only ever
reaches the candidate's email, and the public pre-joining routes take it in the request
body, never in the URL.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.modules.hr.models import EmploymentType

CandidateStatusLiteral = Literal[
    "draft", "invited", "details_submitted", "documents_verified", "converted", "withdrawn"
]
InviteTiming = Literal["now", "week_before_joining", "day_before_joining", "on_date"]
InviteOutcome = Literal["sent", "scheduled", "failed", "skipped"]
OwnerRole = Literal["hr", "manager", "new_joiner", "admin"]
Trigger = Literal["invite", "conversion"]

#: The most candidates one invite request may name (a server cap the bulk bar shows).
MAX_INVITE_BATCH = 500


def _strip_required(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("This field is required.")
    return value


# -- candidates ---------------------------------------------------------------------


class CandidateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(..., max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    email: EmailStr
    work_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=20)
    position: str | None = Field(default=None, max_length=150)
    department_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    employment_type: EmploymentType = EmploymentType.full_time
    reporting_manager_id: uuid.UUID | None = None
    joining_date: date

    _first = field_validator("first_name")(_strip_required)


class CandidateUpdate(BaseModel):
    """Every field optional: only what is sent changes."""

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    work_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=20)
    position: str | None = Field(default=None, max_length=150)
    department_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    employment_type: EmploymentType | None = None
    reporting_manager_id: uuid.UUID | None = None
    buddy_employee_id: uuid.UUID | None = None
    joining_date: date | None = None


class CandidateOut(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str | None
    full_name: str
    email: str
    work_email: str | None
    phone: str | None
    position: str | None
    department_id: uuid.UUID | None
    department_name: str | None
    location_id: uuid.UUID | None
    location_name: str | None
    designation_id: uuid.UUID | None
    employment_type: str
    reporting_manager_id: uuid.UUID | None
    reporting_manager_name: str | None
    buddy_employee_id: uuid.UUID | None
    buddy_name: str | None
    joining_date: date
    status: CandidateStatusLiteral
    withdrawn_reason: str | None
    invite_count: int
    last_invited_at: datetime | None
    #: The next scheduled invite, if one is waiting.
    scheduled_invite_on: date | None
    invite_link_expires_at: datetime | None
    details_submitted_at: datetime | None
    employee_id: uuid.UUID | None
    converted_at: datetime | None
    #: Mandatory documents verified, out of the mandatory documents (backend computed).
    documents_verified: int
    documents_mandatory: int
    tasks_open: int
    created_at: datetime


class WithdrawRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., max_length=500)

    _reason = field_validator("reason")(_strip_required)


class ConvertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Under a "warn" setting, conversion goes ahead only once HR has seen the warnings.
    confirm_warnings: bool = False


class ConversionCheck(BaseModel):
    """Whether Convert may go ahead now, and why not (all computed by the backend)."""

    allowed: bool
    opens_on: date | None
    blockers: list[str]
    warnings: list[str]


class ConvertResponse(BaseModel):
    candidate_id: uuid.UUID
    employee_id: uuid.UUID
    employee_code: str
    activation_sent_to: str


# -- documents and tasks -------------------------------------------------------------


class CandidateDocumentOut(BaseModel):
    id: uuid.UUID
    document_type: str
    label: str
    is_mandatory: bool
    status: Literal["required", "uploaded", "verified", "rejected"]
    file_name: str | None
    uploaded_at: datetime | None
    rejection_reason: str | None
    reviewed_at: datetime | None


class RejectDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., max_length=500)

    _reason = field_validator("reason")(_strip_required)


class CandidateTaskOut(BaseModel):
    id: uuid.UUID
    candidate_id: uuid.UUID
    candidate_name: str
    title: str
    owner_role: OwnerRole
    due_date: date
    blocks_conversion: bool
    status: Literal["open", "done", "skipped"]
    completed_at: datetime | None
    #: Whether the caller may change this task's status (Rule 14).
    can_update: bool


class TaskStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["open", "done", "skipped"]


class InviteOut(BaseModel):
    id: uuid.UUID
    candidate_id: uuid.UUID
    candidate_name: str
    status: Literal["scheduled", "sent", "failed", "cancelled"]
    is_reinvite: bool
    scheduled_for: date | None
    sent_at: datetime | None
    sent_to: str | None
    failure_reason: str | None
    template_name: str | None
    created_at: datetime
    cancelled_at: datetime | None


class CandidateDetailOut(CandidateOut):
    details: dict[str, str]
    #: Label for every detail key the form can hold.
    detail_fields: dict[str, str]
    documents: list[CandidateDocumentOut]
    tasks: list[CandidateTaskOut]
    invites: list[InviteOut]
    conversion: ConversionCheck
    #: What the caller may do here (Rule 14: a control is drawn only when it works).
    can_edit: bool
    can_invite: bool
    can_verify_documents: bool


# -- invites --------------------------------------------------------------------------


class InviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=MAX_INVITE_BATCH)
    timing: InviteTiming = "now"
    #: Only with ``timing="on_date"``.
    send_on: date | None = None
    #: A template for this batch; omitted means each candidate's own (setting + overrides).
    template_id: uuid.UUID | None = None


class InviteRowResult(BaseModel):
    candidate_id: uuid.UUID
    candidate_name: str | None
    outcome: InviteOutcome
    reason: str | None
    invite_count: int | None
    last_invited_at: datetime | None
    scheduled_for: date | None


class InviteBatchResult(BaseModel):
    """O12: one line per candidate named, and the counts the backend computed from them."""

    requested: int
    sent: int
    scheduled: int
    failed: int
    skipped: int
    results: list[InviteRowResult]


# -- templates ------------------------------------------------------------------------


class MergeFieldOut(BaseModel):
    name: str
    description: str


class InviteTemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., max_length=100)
    subject: str = Field(..., max_length=255)
    body: str = Field(..., max_length=20000)

    _name = field_validator("name", "subject", "body")(_strip_required)


class InviteTemplateOut(BaseModel):
    id: uuid.UUID
    name: str
    subject: str
    body: str
    is_default: bool
    updated_at: datetime | None


class InviteTemplateList(BaseModel):
    fields: list[MergeFieldOut]
    #: The built-in wording, used while the company has no default template of its own.
    builtin_subject: str
    builtin_body: str
    templates: list[InviteTemplateOut]


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: uuid.UUID
    subject: str = Field(..., max_length=255)
    body: str = Field(..., max_length=20000)


class PreviewOut(BaseModel):
    to: str
    subject: str
    body: str


class TaskTemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    owner_role: OwnerRole
    due_offset_days: int = Field(default=0, ge=-365, le=365)
    blocks_conversion: bool = False
    trigger: Trigger = "invite"
    department_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True

    _title = field_validator("title")(_strip_required)


class TaskTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None
    owner_role: OwnerRole
    due_offset_days: int
    blocks_conversion: bool
    trigger: Trigger
    department_id: uuid.UUID | None
    designation_id: uuid.UUID | None
    sort_order: int
    is_active: bool


class OnboardingConfigOut(BaseModel):
    """The company's onboarding settings the screens need to draw the right controls."""

    default_invite_timing: str
    buddy_rule: str
    document_verifier: str
    document_types: dict[str, str]
    max_invite_batch: int


# -- the candidate's own pre-joining form (public, token in the body) -----------------


class JoinTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=10, max_length=200)


class JoinDetailsRequest(JoinTokenRequest):
    phone: str | None = Field(default=None, max_length=20)
    details: dict[str, str] = Field(default_factory=dict)


class JoinDocumentOut(BaseModel):
    id: uuid.UUID
    document_type: str
    label: str
    is_mandatory: bool
    status: Literal["required", "uploaded", "verified", "rejected"]
    rejection_reason: str | None


class JoinView(BaseModel):
    first_name: str
    company_name: str
    joining_date: date
    position: str | None
    status: CandidateStatusLiteral
    phone: str | None
    details: dict[str, str]
    #: Every field the form offers, with its label, and which ones are required.
    detail_fields: dict[str, str]
    required_details: list[str]
    documents: list[JoinDocumentOut]
    #: False once the candidate is converted or withdrawn: the form is read-only.
    can_submit: bool
