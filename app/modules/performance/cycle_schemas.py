"""Request and response shapes for running an appraisal cycle (package 10).

No logic. The one rule that lives here on purpose is D3: an anonymous form never
serialises its author, so no endpoint can leak it by accident (section 56).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer

CycleKind = Literal["appraisal", "hike"]
FormType = Literal["self", "multi_rater", "manager"]
PeriodName = Literal[
    "process",
    "self",
    "multi_rater_selection",
    "multi_rater_feedback",
    "manager",
    "normalization",
    "hike",
    "publish",
]


class PeriodIn(BaseModel):
    start: date
    end: date


class Criterion(BaseModel):
    """One applicability rule. ``field`` is hire_date, employment_type_id, designation_id,
    location_id, department_id, role, or ``custom:<key>`` for a custom date field."""

    field: str = Field(min_length=1, max_length=80)
    op: Literal["in", "on_or_before", "on_or_after"]
    values: list[str] = Field(default_factory=list, max_length=200)


class CycleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    kind: CycleKind = "appraisal"
    template_id: uuid.UUID | None = None
    start_date: date
    end_date: date
    note: str | None = Field(default=None, max_length=2000)


class CycleUpdate(BaseModel):
    """Every field optional. After Submit only the D6 'still editable' ones are accepted."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    note: str | None = Field(default=None, max_length=2000)
    start_date: date | None = None
    end_date: date | None = None
    guideline_document_url: str | None = Field(default=None, max_length=500)
    applicability: list[Criterion] | None = None
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    default_hike_percent: Decimal | None = Field(default=None, ge=0, le=100)
    periods: dict[PeriodName, PeriodIn | None] | None = None
    hike_push_at: datetime | None = None
    anonymity_allowed: bool | None = None
    rating_lock: bool | None = None
    #: Steps 3 to 9: a partial copy of the configuration; keys absent stay as they are.
    config: dict[str, Any] | None = None

    @field_validator("guideline_document_url")
    @classmethod
    def _guideline_link(cls, v: str | None) -> str | None:
        # A link to a file stored through /files: a relative app path, or https.
        if v is None or not v.strip():
            return None
        v = v.strip()
        bad = any(c.isspace() or ord(c) < 32 for c in v) or "\\" in v
        relative = v.startswith("/") and not v.startswith("//")
        if bad or not (relative or v.startswith("https://")):
            raise ValueError("The guideline document must be a stored file link.")
        return v


class StepOut(BaseModel):
    key: str
    number: int
    title: str
    completed: bool
    reason: str | None = None


class CycleOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    source: str | None
    template_id: uuid.UUID | None
    start_date: date
    end_date: date
    note: str | None
    guideline_document_url: str | None
    applicability: list[dict[str, Any]]
    salary_currency: str | None
    default_hike_percent: Decimal | None
    periods: dict[str, Any]
    hike_push_at: datetime | None
    hike_pushed_at: datetime | None
    anonymity_allowed: bool
    rating_lock: bool
    config: dict[str, Any]
    state: Literal["draft", "submitted", "running", "published", "closed"]
    submitted_at: datetime | None
    started_at: datetime | None
    published_at: datetime | None
    steps: list[StepOut]
    can_submit: bool
    submit_blocked_reason: str | None
    population: int
    progress: dict[str, int]


class CycleListItem(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    state: str
    start_date: date
    end_date: date
    population: int
    progress: dict[str, int]


class RosterRow(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    name: str
    source: str
    excluded: bool


class RosterAdd(BaseModel):
    employee_id: uuid.UUID


class ReviewerRow(BaseModel):
    employee_id: uuid.UUID
    level_order: int
    reviewer_employee_id: uuid.UUID
    reviewer_name: str
    assigned_by: str


class ReviewerReassign(BaseModel):
    level_order: int = Field(ge=1, le=10)
    reviewer_employee_id: uuid.UUID


class HikeBudgetIn(BaseModel):
    percent: Decimal = Field(ge=0, le=100)


class HikeBudgetOut(BaseModel):
    population: int
    without_salary: int
    total_salary: Decimal
    total_hike: Decimal
    total_after: Decimal
    currency: str | None


class HikeRow(BaseModel):
    employee_id: uuid.UUID
    name: str
    current_ctc: Decimal
    hike_percent: Decimal
    new_ctc: Decimal
    status: str
    push_error: str | None


class HikePropose(BaseModel):
    hike_percent: Decimal = Field(ge=0, le=100)


class HikeApproveIn(BaseModel):
    """Package 25 (finding 12): a reason is needed only to approve hikes over the budget."""

    over_budget_reason: str | None = Field(default=None, max_length=500)


class HikeBudgetStatus(BaseModel):
    """The cycle's hike budget (its default percentage on each hike row's current salary)
    against what the hike rows now give. ``budget`` is None when no default is set."""

    budget_set: bool
    budget: Decimal | None
    allocated: Decimal
    over_by: Decimal
    currency: str | None


class EntryIn(BaseModel):
    method: Literal["kra", "goals", "competency", "review_questions"]
    item_key: str = Field(min_length=1, max_length=64)
    rating: Decimal | None = Field(default=None, ge=0, le=100)
    is_na: bool = False
    comment: str | None = Field(default=None, max_length=5000)


class FormSave(BaseModel):
    entries: list[EntryIn] = Field(default_factory=list, max_length=500)
    overall_comment: str | None = Field(default=None, max_length=5000)
    document_url: str | None = Field(default=None, max_length=500)
    #: Package 25 (finding 21): the final reviewer's chosen band, refused while the
    #: cycle's rating lock is on. Blank keeps the calculated band.
    final_band: str | None = Field(default=None, max_length=100)


class FormSubmit(FormSave):
    is_anonymous: bool = False


class FormReturn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class ItemOut(BaseModel):
    item_key: str
    label: str
    rating: Decimal | None = None
    is_na: bool = False
    comment: str | None = None


class SectionOut(BaseModel):
    method: str
    title: str
    has_ratings: bool
    has_comments: bool
    ratings_mandatory: bool
    comments_mandatory: bool
    allow_na: bool
    items: list[ItemOut]


class FormView(BaseModel):
    """A form as someone other than its author sees it. The author is dropped from the
    output whenever the form is anonymous: the field is absent, not null."""

    id: uuid.UUID
    form_type: str
    level_order: int
    status: str
    is_anonymous: bool
    author_employee_id: uuid.UUID | None = None
    author_name: str | None = None
    submitted_at: datetime | None
    overall_comment: str | None
    score: Decimal | None
    score_hidden: bool = False
    sections: list[SectionOut]

    @model_serializer(mode="wrap")
    def _hide_anonymous_author(self, handler: Any) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.is_anonymous:
            data.pop("author_employee_id", None)
            data.pop("author_name", None)
        return data


class FormOut(BaseModel):
    """The form its author is filling in, with what the author may read beside it."""

    id: uuid.UUID
    cycle_id: uuid.UUID
    cycle_name: str
    employee_id: uuid.UUID
    employee_name: str
    form_type: str
    level_order: int
    status: str
    is_final_level: bool
    approval_required: bool
    deadline: date | None
    locked: bool
    locked_reason: str | None
    anonymity_allowed: bool
    may_override_band: bool = False
    band_names: list[str] = Field(default_factory=list)
    final_band: str | None = None
    is_anonymous: bool
    guideline_document_url: str | None
    document_url: str | None
    overall_comment: str | None
    return_reason: str | None
    rating_max: Decimal
    rating_step: Decimal
    min_comment_length: int
    score: Decimal | None
    score_hidden: bool
    sections: list[SectionOut]
    self_appraisal: FormView | None = None
    self_appraisal_hidden_reason: str | None = None
    multi_rater_inputs: list[FormView] = Field(default_factory=list)
    earlier_levels: list[FormView] = Field(default_factory=list)
    summary: dict[str, Any] | None = None


class QueueRow(BaseModel):
    cycle_id: uuid.UUID
    cycle_name: str
    employee_id: uuid.UUID
    employee_name: str
    form_type: str
    level_order: int
    deadline: date | None
    status: str
    locked: bool
    #: On my own self-appraisal row: may I choose who gives me feedback here.
    can_choose_raters: bool = False


class TeamStripRow(BaseModel):
    employee_id: uuid.UUID
    name: str
    self_status: str
    multi_rater_in: int
    multi_rater_total: int
    my_review_status: str
    final_score: Decimal | None
    band_name: str | None
    #: The reviewer level this viewer holds for the employee, so the screen opens the right form.
    my_level: int


class OverdueRow(BaseModel):
    employee_id: uuid.UUID
    name: str
    activity: str
    deadline: date
    extension_requested: bool


class TeamDashboardOut(BaseModel):
    cycle_id: uuid.UUID | None
    cycle_name: str | None
    cycles: list[dict[str, Any]]
    team_size: int
    progress: dict[str, int]
    waiting_on_me: dict[str, int]
    overdue: list[OverdueRow]
    spread: list[dict[str, Any]]
    strip: list[TeamStripRow]


class MonitorOut(BaseModel):
    cycle_id: uuid.UUID
    population: int
    stages: list[dict[str, Any]]
    overdue: list[OverdueRow]


class NormalizationRow(BaseModel):
    band_name: str
    target_percent: Decimal
    target_count: int
    actual_count: int


class NormalizeIn(BaseModel):
    band_name: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=1000)
