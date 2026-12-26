import unicodedata
import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.official_sources import SOURCE_URL_MESSAGE, is_official_url
from app.modules.payroll.schemas import PtSlabResponse, StatutoryRateResponse, TaxSlabResponse


# --- Existing Jobs / Audit / Dashboard / Notifications ---
class JobStatusResponse(BaseModel):
    job_id: str
    status: Literal["queued", "started", "success", "failure"]
    result: Any = None
    error: str | None = None


class JobQueuedResponse(BaseModel):
    job_id: str
    status: Literal["queued"] = "queued"


class AuditLogResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    action: str
    entity_type: str | None
    entity_id: uuid.UUID | None
    details: dict | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AuditLogExportRequest(BaseModel):
    action: str | None = Field(default=None, max_length=100)
    actor_email: str | None = Field(default=None, max_length=255)
    entity_type: str | None = Field(default=None, max_length=50)
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from cannot be after date_to.")
        return self


class DashboardResponse(BaseModel):
    role: str
    generated_at: datetime
    data: dict[str, Any]


class NotificationResponse(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    message: str
    is_read: bool
    read_at: datetime | None
    action_url: str | None
    entity_type: str | None
    entity_id: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}


class QuietHoursState(BaseModel):
    """Package 23 (box 16): the caller's own quiet hours, resolved by the server on the
    caller's own clock (Rule 13). ``active`` says whether pop-ups are held right now."""

    enabled: bool
    active: bool
    timezone: str
    start: str | None = None
    end: str | None = None
    days: str | None = None


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    page: int
    limit: int
    total: int
    pages: int
    has_next: bool
    unread_count: int


class MarkAllReadResponse(BaseModel):
    marked_read: int


# ── Announcements (routes 122-124) ──────────────────────────────
class AnnouncementCreate(BaseModel):
    title: str = Field(..., max_length=255)
    content: str = Field(..., min_length=1)
    target_role: str = Field("all", pattern="^(all|employee|manager|hr_admin)$")
    department_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    expires_at: datetime | None = None

    model_config = {"extra": "forbid"}

    @field_validator("title", mode="before")
    @classmethod
    def validate_title(cls, v: Any) -> str:
        if not isinstance(v, str):
            raise ValueError("Title must be a string.")
        s = v.strip()
        if not s or len(s) > 255:
            raise ValueError("Title must be between 1 and 255 characters after trimming.")
        return s

    @field_validator("content", mode="before")
    @classmethod
    def validate_content(cls, v: Any) -> str:
        if not isinstance(v, str):
            raise ValueError("Content must be a string.")
        s = v.strip()
        if not s or len(s) > 5000:
            raise ValueError("Content must be between 1 and 5000 characters after trimming.")
        for ch in s:
            if unicodedata.category(ch).startswith("C") and ch not in ("\n", "\r", "\t"):
                raise ValueError("Content cannot contain control characters.")
        return s

    @field_validator("expires_at")
    @classmethod
    def validate_expires_at(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return None
        if v.tzinfo is None:
            raise ValueError("expires_at must be timezone-aware.")
        if v <= datetime.now(UTC):
            raise ValueError("expires_at must be in the future.")
        return v

    @model_validator(mode="after")
    def validate_department_target_role(self) -> Self:
        if self.department_id is not None and self.target_role != "all":
            raise ValueError("A department announcement must have target_role 'all'.")
        return self


class AnnouncementResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    title: str
    content: str
    target_role: str
    department_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    created_by: uuid.UUID | None = None
    expires_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── File Uploads & Signed URLs (routes 130-131) ─────────────────
class FileUploadResponse(BaseModel):
    file_object_id: uuid.UUID
    file_name: str
    file_type: str
    file_size: int

    model_config = {"from_attributes": True}


class SignedUrlResponse(BaseModel):
    file_object_id: uuid.UUID
    file_name: str
    url: str
    expires_in_seconds: int = 3600


# ── Employee Documents (routes 132-133) ─────────────────────────
VALID_DOCUMENT_TYPES = {
    "id_proof",
    "address_proof",
    "kyc",
    "offer_letter",
    "contract",
    "certificate",
    "passport",
    "other",
}


class EmployeeDocumentResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    employee_id: uuid.UUID
    file_object_id: uuid.UUID
    document_type: str
    name: str
    created_at: datetime
    download_url: str | None = None

    model_config = {"from_attributes": True}


# ── Global Tenant Search (route 134) ────────────────────────────
class SearchResultItem(BaseModel):
    id: uuid.UUID
    type: Literal["employee", "project", "task"]
    title: str
    subtitle: str | None = None
    url: str | None = None


class GlobalSearchResponse(BaseModel):
    query: str
    total_results: int
    results: list[SearchResultItem]


# ── Countries and states (the one shared list, 5.2) ────────────────────────────
class RegionResponse(BaseModel):
    code: str
    name: str
    # Whether the country's statutory tables hold official rows, so payroll can run there.
    payroll_ready: bool
    states: list[str]
    # The defaults a new company in this country starts with (work prompt 34).
    currency: str = ""
    timezone: str = ""
    date_format: str = ""


# ── Platform rate updates (super admin, 5.9) ────────────────────────────
RateSchemeGroup = Literal["epf_esi", "professional_tax", "income_tax", "social_security", "other"]
RateDraftKind = Literal["statutory_rate", "pt_slabs", "tax_slabs", "no_numbers"]
RateDraftStatus = Literal["pending", "verified", "approved", "rejected"]


def _official_link(value: str) -> str:
    value = value.strip()
    if not is_official_url(value):
        raise ValueError(SOURCE_URL_MESSAGE)
    return value


OfficialLink = Annotated[str, AfterValidator(_official_link)]


class RateSourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country: str
    state: str | None = None
    scheme_group: RateSchemeGroup
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    source_url: OfficialLink
    interval_months: Annotated[int, Field(ge=1, le=24)]
    next_check_on: date
    active: bool = True


class RateSourceUpdate(BaseModel):
    """Only the fields a super admin may change; country, state and scheme group are fixed."""

    model_config = ConfigDict(extra="forbid")

    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
        | None
    ) = None
    source_url: OfficialLink | None = None
    interval_months: Annotated[int, Field(ge=1, le=24)] | None = None
    next_check_on: date | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> Self:
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null.")
        return self


class RateSourceResponse(BaseModel):
    id: uuid.UUID
    country: str
    state: str | None
    scheme_group: str
    title: str
    source_url: str
    interval_months: int
    next_check_on: date
    active: bool
    last_checked_on: date | None
    last_result: str
    content_hash: str | None

    model_config = {"from_attributes": True}


_Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class RateDraftCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: uuid.UUID | None = None
    country: str
    state: str | None = None
    kind: RateDraftKind
    reason: _Reason
    # Validated by the same schemas as the direct write routes; null for `no_numbers`.
    proposed: dict[str, Any] | None = None


class RateDraftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: RateDraftKind | None = None
    reason: _Reason | None = None
    proposed: dict[str, Any] | None = None


class RateDraftVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources_checked: Annotated[list[OfficialLink], Field(min_length=1, max_length=10)]


class RateDraftReject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class RateDraftApprove(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RateDraftListItem(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID | None
    country: str
    state: str | None
    kind: str
    status: str
    effective_from: date | None
    reason: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RateDraftSource(BaseModel):
    title: str | None = None
    url: str
    fetched_at: str | None = None
    hash: str | None = None


class RateDraftCurrent(BaseModel):
    """The rows in force today for the draft's country, state and scheme."""

    statutory_rates: list[StatutoryRateResponse] = []
    pt_slabs: list[PtSlabResponse] = []
    tax_slabs: list[TaxSlabResponse] = []


class RateDraftResponse(RateDraftListItem):
    proposed: dict[str, Any] | None
    fetched_sources: list[dict[str, Any]]
    created_by: uuid.UUID | None
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    sources_checked: list[str] | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    decision_note: str | None


class RateDraftDetail(RateDraftResponse):
    current: RateDraftCurrent
    sources: list[RateDraftSource]


# ── Platform payroll statistics (super admin, 5.8) ────────────────────────────
class PayrollMonthStats(BaseModel):
    """One month, all companies together. Never a company id or name, never a person."""

    month: str
    companies_with_runs: int
    runs_total: int
    runs_by_status: dict[str, int]
    employees_paid: int
    total_net_paid: Decimal


# ── Live Platform Stats (PART B) ──────────────────────────────────────────────
class PlatformStatsOverview(BaseModel):
    companies_by_status: dict[str, int]
    companies_created_this_month: int
    total_users: int
    total_employees: int
    total_net_paid_this_month: Decimal
    total_net_paid_last_month: Decimal


class CompanyStatsItem(BaseModel):
    company_id: uuid.UUID
    name: str
    code: str
    status: str
    created_at: datetime
    headcount: int
    active_user_count: int
    joiners_this_month: int
    leavers_this_month: int
    last_payroll_run_date: date | None = None
    most_recent_login: datetime | None = None


class CompanyMonthlyPayrollStats(BaseModel):
    company_id: uuid.UUID
    company_name: str
    company_code: str
    year: int
    month: int
    runs_by_status: dict[str, int]
    total_employees_in_run: int
    total_net_paid: Decimal
    total_employer_cost: Decimal
    total_statutory_contributions: Decimal
    currency: str = ""
    number_locale: str | None = None


class CompanyActivityStats(BaseModel):
    company_id: uuid.UUID
    company_name: str
    company_code: str
    punch_count: int
    leave_requests_by_status: dict[str, int]
    pending_approvals: int
    pending_regularizations: int
    active_projects: int
    approved_hours_logged: Decimal


class PlatformHealthStats(BaseModel):
    jobs_by_status: dict[str, int]
    job_failures_last_24h: int
    rate_drafts_awaiting_verification: int
    next_scheduled_rate_checks: dict[str, Any]
    storage_bytes_by_company: dict[str, int]
    notification_backlog: int


# --- Approval engine (phase 4) ---


class ApprovalLevelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["reporting_manager", "reporting_chain", "department_head", "role", "employee"]
    role: Literal["hr_admin", "owner", "manager"] | None = None
    employee_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if self.kind == "role" and self.role is None:
            raise ValueError("A role level needs a role.")
        if self.kind == "employee" and self.employee_id is None:
            raise ValueError("A named-person level needs an employee.")
        if self.kind != "role" and self.role is not None:
            raise ValueError("Only a role level takes a role.")
        if self.kind != "employee" and self.employee_id is not None:
            raise ValueError("Only a named-person level takes an employee.")
        return self


class ApprovalFlowWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    form: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=150)
    group_id: uuid.UUID | None = None
    position: int = Field(default=0, ge=0, le=1000)
    turnaround_days: int | None = Field(default=None, ge=1, le=90)
    escalate_after_days: int | None = Field(default=None, ge=1, le=90)
    hr_can_always_decide: bool = True
    levels: list[ApprovalLevelIn] = Field(min_length=1, max_length=5)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Flow name cannot be empty.")
        return v

    @model_validator(mode="after")
    def _escalation_after_reminder(self) -> Self:
        if (
            self.turnaround_days is not None
            and self.escalate_after_days is not None
            and self.escalate_after_days < self.turnaround_days
        ):
            raise ValueError("Escalation must come on or after the reminder.")
        return self


class ApprovalLevelOut(BaseModel):
    kind: str
    role: str | None
    employee_id: uuid.UUID | None
    employee_name: str | None = None


class ApprovalFlowOut(BaseModel):
    id: uuid.UUID
    form: str
    name: str
    group_id: uuid.UUID | None
    group_name: str | None
    position: int
    turnaround_days: int | None
    escalate_after_days: int | None
    hr_can_always_decide: bool
    levels: list[ApprovalLevelOut]


class ApprovalFormOut(BaseModel):
    key: str
    label: str
    description: str
    default_levels: list[ApprovalLevelOut]
    flows: list[ApprovalFlowOut]


class ApprovalInboxItem(BaseModel):
    id: uuid.UUID
    form: str
    form_label: str
    #: Set when the item is here only because someone handed their approvals over.
    on_behalf_of: str | None = None
    entity_id: uuid.UUID
    requester_employee_id: uuid.UUID
    requester_name: str
    requester_code: str
    summary: str
    level: int
    level_count: int
    created_at: datetime


class ApprovalDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool
    comment: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _reject_needs_reason(self) -> Self:
        # A rejection reaches the requester with its reason (package UI-03, Rule A7).
        if not self.approve and not (self.comment or "").strip():
            raise ValueError("A rejection needs a reason.")
        return self


class ApprovalDecisionOut(BaseModel):
    id: uuid.UUID
    outcome: str  # approved, rejected or advanced
    status: str


# --- Approval delegation (SETTINGS_SPEC S41, package 25 phase 3 finding 25) ---


class DelegationIn(BaseModel):
    """Hand my approvals to a colleague while I am away. ``approval_type`` is one form
    key (``app/core/approval_forms.py``) or ``all``; the service checks it."""

    model_config = ConfigDict(extra="forbid")

    delegate_id: uuid.UUID
    approval_type: str = Field(default="all", min_length=1, max_length=40)
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class DelegationOut(BaseModel):
    id: uuid.UUID
    delegator_id: uuid.UUID
    delegator_name: str
    delegate_id: uuid.UUID
    delegate_name: str
    approval_type: str
    approval_label: str
    start_date: date
    end_date: date
    ended_early_at: datetime | None
    #: "upcoming", "active", "ended" (past its end date or ended early)
    state: str
    created_at: datetime


# --- Templates (phase 5) ---


class MergeFieldOut(BaseModel):
    name: str
    description: str
    sample: str


class TemplateOut(BaseModel):
    key: str
    label: str
    description: str
    kind: str
    fields: list[MergeFieldOut]
    subject: str
    body: str
    default_subject: str
    default_body: str
    is_custom: bool


class TemplateWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1, max_length=20000)


class TemplatePreviewOut(BaseModel):
    subject: str
    text: str
    html: str


# --- Notification registry (phase 5) ---


class NotificationSwitchOut(BaseModel):
    recipient: str
    in_app: bool
    email: bool


class NotificationEventOut(BaseModel):
    key: str
    module: str
    label: str
    has_in_app: bool
    has_email: bool
    email_template: str | None
    switches: list[NotificationSwitchOut]


class NotificationSwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: str = Field(min_length=1, max_length=100)
    recipient: str = Field(min_length=1, max_length=30)
    in_app: bool
    email: bool


class NotificationSwitchesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: list[NotificationSwitchIn] = Field(min_length=1, max_length=200)


# --- Bulk import and export (phase 6, package 6.6) ---


class ImportColumnOut(BaseModel):
    name: str
    label: str
    required: bool
    hint: str
    example: str


class ImportFormOut(BaseModel):
    key: str
    label: str
    note: str
    can_import: bool
    can_export: bool
    columns: list[ImportColumnOut]


class ImportRowError(BaseModel):
    row: int  # the line in the file; 1 is the header
    errors: list[str]


class ImportResultOut(BaseModel):
    rows: int
    imported: int
    failed: list[ImportRowError]


# --- Saved views (Zoho "Create View") ---

#: Every list screen that takes a saved view (package 20, O24). A new list adds its key
#: here and in ``frontend/src/shared/api/savedViews.ts``.
SavedViewEntity = Literal[
    "employees",
    "departments",
    "designations",
    "grades",
    "employment_types",
    "locations",
    "groups",
    "leaves",
    "attendance",
    "regularizations",
    "shifts",
    "holidays",
    "optional_holidays",
    "assets",
    "my_assets",
    "asset_requests",
    "asset_damage",
    "asset_depreciation",
    "asset_categories",
    "support_tickets",
    "payroll_runs",
    "payroll_inputs",
    "payroll_adjustments",
    "bonuses",
    "recoveries",
    "payroll_holds",
    "payslips",
    "payments",
    "payment_records",
    "reimbursements",
    "raises",
    "settlements",
    "letters",
    "letter_requests",
    "profile_changes",
    "clearance_items",
    "clearance_queue",
    "resignations",
    "projects",
    "tasks",
    "task_lists",
    "issues",
    "timesheets",
    "time_entries",
    "performance_cycles",
    "appraisal_cycles",
    "appraisal_templates",
    "reviews",
    "cycle_approvals",
    "goals",
    "team_goals",
    "kras",
    "skills",
    "feedback",
    "performance_summaries",
    "approvals",
    "approval_workflows",
    "audit_log",
    "people",
    "candidates",
    "shift_schedule",
    "attendance_report",
]
SavedViewDensity = Literal["comfortable", "compact"]
#: Widest a person may drag a column, and the narrowest, in pixels.
MIN_COLUMN_WIDTH = 48
MAX_COLUMN_WIDTH = 800
#: Leading columns that may stay in place while the table scrolls sideways.
MAX_FROZEN_COLUMNS = 2
#: Rows one view export may carry; a larger list is narrowed with the view's conditions.
MAX_EXPORT_ROWS = 10_000
SavedViewVisibilityValue = Literal["private", "everyone", "specific"]
SavedViewOperator = Literal[
    "equals",
    "not_equals",
    "contains",
    "starts_with",
    "greater_than",
    "less_than",
    "is_empty",
    "is_not_empty",
]
#: Operators that take no value: the value may be empty for these only.
VALUELESS_OPERATORS = frozenset({"is_empty", "is_not_empty"})
SavedViewShareRole = Literal["owner", "hr_admin", "manager", "employee"]
#: A column or criteria field key: identifier-like, dots allowed for nested keys.
ViewFieldKey = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_.]*$"
    ),
]
ViewName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
MAX_VIEW_COLUMNS = 60
MAX_VIEW_CRITERIA = 20


def _check_columns(columns: list[str]) -> list[str]:
    if not columns:
        raise ValueError("Choose at least one column.")
    if len(columns) > MAX_VIEW_COLUMNS:
        raise ValueError(f"A view has at most {MAX_VIEW_COLUMNS} columns.")
    if len(set(columns)) != len(columns):
        raise ValueError("A column is listed twice.")
    return columns


class SavedViewCriterion(BaseModel):
    field: ViewFieldKey
    operator: SavedViewOperator
    value: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _value_needed(self) -> Self:
        if self.operator not in VALUELESS_OPERATORS and self.value == "":
            raise ValueError(f"The {self.operator} condition needs a value.")
        return self


class SavedViewShareIn(BaseModel):
    """Exactly one of the four keys."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    role: SavedViewShareRole | None = None
    location_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        given = [self.user_id, self.department_id, self.role, self.location_id]
        if sum(v is not None for v in given) != 1:
            raise ValueError("A share names exactly one user, department, role or location.")
        return self


class SavedViewShareOut(BaseModel):
    user_id: uuid.UUID | None
    department_id: uuid.UUID | None
    role: str | None
    location_id: uuid.UUID | None


class SavedViewLayout(BaseModel):
    """How the table is drawn (O29, O30): column widths in pixels by column key, how
    many leading columns stay put while scrolling sideways, and the row density."""

    model_config = ConfigDict(extra="forbid")

    widths: dict[ViewFieldKey, Annotated[int, Field(ge=MIN_COLUMN_WIDTH, le=MAX_COLUMN_WIDTH)]] = (
        Field(default_factory=dict, max_length=MAX_VIEW_COLUMNS)
    )
    frozen: int = Field(default=0, ge=0, le=MAX_FROZEN_COLUMNS)
    density: SavedViewDensity = "comfortable"


class SavedViewCreate(BaseModel):
    entity: SavedViewEntity
    name: ViewName
    is_default: bool = False
    visibility: SavedViewVisibilityValue = "private"
    columns: list[ViewFieldKey]
    criteria: list[SavedViewCriterion] = Field(default_factory=list, max_length=MAX_VIEW_CRITERIA)
    shares: list[SavedViewShareIn] = Field(default_factory=list)
    layout: SavedViewLayout = Field(default_factory=SavedViewLayout)

    @field_validator("columns")
    @classmethod
    def _columns(cls, v: list[str]) -> list[str]:
        return _check_columns(v)

    @model_validator(mode="after")
    def _shares_match_visibility(self) -> Self:
        if self.visibility == "specific" and not self.shares:
            raise ValueError("Choose who the view is shared with.")
        if self.visibility != "specific" and self.shares:
            raise ValueError("Only a view shared with specific people has shares.")
        return self


class SavedViewUpdate(BaseModel):
    """Every field optional. ``entity`` may be sent but never changes."""

    entity: SavedViewEntity | None = None
    name: ViewName | None = None
    is_default: bool | None = None
    visibility: SavedViewVisibilityValue | None = None
    columns: list[ViewFieldKey] | None = None
    criteria: list[SavedViewCriterion] | None = Field(default=None, max_length=MAX_VIEW_CRITERIA)
    shares: list[SavedViewShareIn] | None = None
    layout: SavedViewLayout | None = None

    @field_validator("columns")
    @classmethod
    def _columns(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _check_columns(v)


class SavedViewOut(BaseModel):
    id: uuid.UUID
    entity: str
    name: str
    is_default: bool
    is_company_default: bool
    visibility: str
    columns: list[str]
    criteria: list[SavedViewCriterion]
    layout: SavedViewLayout
    shares: list[SavedViewShareOut]
    created_by: uuid.UUID
    is_mine: bool
    created_at: datetime
    updated_at: datetime


ExportCell = Annotated[str, StringConstraints(max_length=2000)]


class SavedViewExportColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: ViewFieldKey
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class SavedViewExportIn(BaseModel):
    """The list as it is on screen (O31): the view's columns in order, and the rows that
    meet its conditions, each read as the text its cell shows. The server masks the
    sensitive columns and makes every cell spreadsheet-safe; it never adds a column."""

    model_config = ConfigDict(extra="forbid")

    entity: SavedViewEntity
    view_id: uuid.UUID | None = None
    columns: list[SavedViewExportColumn] = Field(min_length=1, max_length=MAX_VIEW_COLUMNS)
    rows: list[list[ExportCell]] = Field(default_factory=list, max_length=MAX_EXPORT_ROWS)

    @field_validator("columns")
    @classmethod
    def _distinct(cls, v: list[SavedViewExportColumn]) -> list[SavedViewExportColumn]:
        if len({c.key for c in v}) != len(v):
            raise ValueError("A column is listed twice.")
        return v


# --- Dashboard layouts and calendar (package UI-03) ---

DashboardType = Literal["employee", "manager", "hr", "owner"]
CalendarEventKind = Literal["note", "task", "reminder", "meeting", "deadline"]
MAX_DASHBOARD_CARDS = 40

CardId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[a-z_]+$")
]


class DashboardCardIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: CardId
    visible: bool = True


class DashboardLayoutIn(BaseModel):
    """The whole arrangement, in display order. Replaces what was stored."""

    model_config = ConfigDict(extra="forbid")

    cards: list[DashboardCardIn] = Field(max_length=MAX_DASHBOARD_CARDS)

    @field_validator("cards")
    @classmethod
    def _unique(cls, v: list[DashboardCardIn]) -> list[DashboardCardIn]:
        ids = [c.id for c in v]
        if len(ids) != len(set(ids)):
            raise ValueError("Each card may appear once.")
        return v


class DashboardCardOut(BaseModel):
    id: str
    visible: bool


class DashboardLayoutOut(BaseModel):
    dashboard_type: str
    # Empty when the user never saved one: the page draws its own default order.
    cards: list[DashboardCardOut]
    updated_at: datetime | None


EventTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
EventNotes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class CalendarEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: EventTitle
    notes: EventNotes | None = None
    event_date: date
    event_time: time | None = None
    kind: CalendarEventKind
    remind_at: datetime | None = None
    # 9A H6: None means the default: on for a reminder more than an hour ahead.
    email_fallback: bool | None = None

    @field_validator("remind_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("remind_at must carry a time zone.")
        return v.astimezone(UTC) if v is not None else None


class CalendarEventUpdate(BaseModel):
    """Every field optional; ``null`` clears notes, event_time or remind_at. A new
    ``remind_at`` arms the reminder again."""

    model_config = ConfigDict(extra="forbid")

    title: EventTitle | None = None
    notes: EventNotes | None = None
    event_date: date | None = None
    event_time: time | None = None
    kind: CalendarEventKind | None = None
    remind_at: datetime | None = None
    email_fallback: bool | None = None

    @field_validator("remind_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("remind_at must carry a time zone.")
        return v.astimezone(UTC) if v is not None else None


class CalendarEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    notes: str | None
    event_date: date
    event_time: time | None
    kind: str
    remind_at: datetime | None
    reminded_at: datetime | None
    email_fallback: bool
    created_at: datetime
    updated_at: datetime
