import datetime as dt
import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.modules.time_leave.models import AttendanceStatus, LeaveStatus, PunchDirection, PunchSource


class AttendanceRegularizationResponse(BaseModel):
    id: uuid.UUID
    attendance_id: uuid.UUID
    employee_id: uuid.UUID
    manager_id: uuid.UUID | None = None
    requested_check_in: datetime | None = None
    requested_check_out: datetime | None = None
    reason: str
    attachment_url: str | None = None
    admin_notes: str | None = None
    status: str
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    rejection_reason: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AttendancePunchResponse(BaseModel):
    id: uuid.UUID
    attendance_id: uuid.UUID
    employee_id: uuid.UUID
    punched_at: datetime
    direction: PunchDirection
    source: PunchSource
    created_at: datetime

    model_config = {"from_attributes": True}


# Attendance (routes 43-49)
class AttendanceResponse(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str | None = None
    employee_code: str | None = None
    department_name: str | None = None
    date: date
    check_in: datetime | None
    check_out: datetime | None
    status: AttendanceStatus
    hours_worked: Decimal | None
    worked_hours: Decimal | None = None
    span_hours: Decimal | None = None
    outside_hours: Decimal | None = None
    source: str
    notes: str | None
    active_regularization: AttendanceRegularizationResponse | None = None
    punches: list[AttendancePunchResponse] = []
    created_at: datetime

    model_config = {"from_attributes": True}


class AttendanceRegularizeRequest(BaseModel):
    """Route 47, HR only. `reason` is required — it and the previous values
    are what go to audit_logs (structurally logged for now; WP-11 delivers
    the real table)."""

    check_in: datetime | None = None
    check_out: datetime | None = None
    status: AttendanceStatus | None = None
    notes: str | None = None
    # The reason is what the audit row keeps for this correction: never blank.
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @field_validator("check_in", "check_out")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value)


def _as_utc(value: datetime | None) -> datetime | None:
    """A time without a zone is taken as UTC (the server stores UTC only)."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value


_ReasonStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
_OptionalNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None


class AttendanceRegularizationCreate(BaseModel):
    """The attachment is never part of this body: it is a separate file part of the multipart
    request, validated and stored by the server (the client cannot set a link)."""

    model_config = ConfigDict(extra="forbid")

    requested_check_in: datetime | None = None
    requested_check_out: datetime | None = None
    reason: _ReasonStr

    @field_validator("requested_check_in", "requested_check_out")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value)


class AttendanceRegularizationApprove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["approved", "rejected"]
    adjusted_check_in: datetime | None = None
    adjusted_check_out: datetime | None = None
    admin_notes: _OptionalNote = None
    rejection_reason: _OptionalNote = None

    @field_validator("adjusted_check_in", "adjusted_check_out")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value)


class AttendanceExportRequest(BaseModel):
    employee_id: uuid.UUID | None = None
    date_from: date | None = None
    date_to: date | None = None
    status: AttendanceStatus | None = None
    department_id: uuid.UUID | None = None


class JobQueuedResponse(BaseModel):
    job_id: str
    status: Literal["queued"] = "queued"


# Shifts (routes 50-54)
def _shift_duration_minutes(start: time, end: time) -> int:
    start_min = start.hour * 60 + start.minute
    end_min = end.hour * 60 + end.minute
    if end_min <= start_min:
        end_min += 24 * 60
    return end_min - start_min


def _weekdays(value: list[int] | None, *, allow_all: bool = False) -> list[int] | None:
    """ISO weekdays (1 = Monday ... 7 = Sunday), each once, sorted."""
    if value is None:
        return None
    if any(d < 1 or d > 7 for d in value) or len(set(value)) != len(value):
        raise ValueError("Weekdays are 1 (Monday) to 7 (Sunday), each once.")
    if not allow_all and len(value) == 7:
        raise ValueError("At least one day of the week must be a working day.")
    return sorted(value)


class ShiftCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    start_time: time
    end_time: time
    break_minutes: int = Field(default=60, ge=0, le=240)
    night_allowance: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("99999.99"))
    shift_allowance: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("99999.99"))
    # 7.2: the shift's own weekly offs; None follows the location calendar or company.
    weekend_days: list[int] | None = None
    margin_before_minutes: int | None = Field(default=None, ge=0, le=720)
    margin_after_minutes: int | None = Field(default=None, ge=0, le=720)
    auto_checkout_after_minutes: int | None = Field(default=None, ge=0, le=720)

    @field_validator("weekend_days")
    @classmethod
    def _check_weekend(cls, value: list[int] | None) -> list[int] | None:
        return _weekdays(value)

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Shift name cannot be blank")
        if len(trimmed) > 100:
            raise ValueError("Shift name cannot exceed 100 characters")
        return trimmed

    @model_validator(mode="after")
    def _validate_shift_times(self) -> "ShiftCreateRequest":
        if self.start_time == self.end_time:
            raise ValueError("Start and end times must differ")
        duration = _shift_duration_minutes(self.start_time, self.end_time)
        if self.break_minutes >= duration:
            raise ValueError("Break minutes must be shorter than shift duration")
        return self


class ShiftUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    start_time: time | None = None
    end_time: time | None = None
    break_minutes: int | None = Field(default=None, ge=0, le=240)
    night_allowance: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("99999.99"))
    shift_allowance: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("99999.99"))
    is_active: bool | None = None
    weekend_days: list[int] | None = None
    margin_before_minutes: int | None = Field(default=None, ge=0, le=720)
    margin_after_minutes: int | None = Field(default=None, ge=0, le=720)
    auto_checkout_after_minutes: int | None = Field(default=None, ge=0, le=720)

    @field_validator("weekend_days")
    @classmethod
    def _check_weekend(cls, value: list[int] | None) -> list[int] | None:
        return _weekdays(value)

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Shift name cannot be blank")
        if len(trimmed) > 100:
            raise ValueError("Shift name cannot exceed 100 characters")
        return trimmed

    @model_validator(mode="after")
    def _no_nulls_on_required_fields(self) -> "ShiftUpdateRequest":
        clearable = {
            "weekend_days",
            "margin_before_minutes",
            "margin_after_minutes",
            "auto_checkout_after_minutes",
        }
        for field in self.model_fields_set - clearable:  # these clear with null
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.start_time is not None and self.end_time is not None:
            if self.start_time == self.end_time:
                raise ValueError("Start and end times must differ")
        return self


class ShiftResponse(BaseModel):
    id: uuid.UUID
    name: str
    start_time: time
    end_time: time
    break_minutes: int
    # Pay data: None for plain employees (BUG-036).
    night_allowance: Decimal | None
    shift_allowance: Decimal | None = None
    is_active: bool
    weekend_days: list[int] | None = None
    margin_before_minutes: int | None = None
    margin_after_minutes: int | None = None
    auto_checkout_after_minutes: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ShiftAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def _validate_dates(self) -> "ShiftAssignRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot be before effective_from")
        return self


class ShiftAssignmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_to: date | None = None


class EmployeeShiftResponse(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    shift_id: uuid.UUID
    effective_from: date
    effective_to: date | None

    model_config = {"from_attributes": True}


class AssignedShiftDetailResponse(BaseModel):
    assignment_id: uuid.UUID | None = None
    shift: ShiftResponse
    effective_from: date
    effective_to: date | None = None


# Holidays (routes 55-57)
HOLIDAY_MIN_DATE = date(2000, 1, 1)
HOLIDAY_MAX_DATE = date(2100, 12, 31)


class HolidayCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    date: date
    is_optional: bool = False
    applies_to_department_id: uuid.UUID | None = None
    applies_to_location_id: uuid.UUID | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = (
        None
    )

    @field_validator("date")
    @classmethod
    def _date_in_range(cls, value: dt.date) -> dt.date:
        if not HOLIDAY_MIN_DATE <= value <= HOLIDAY_MAX_DATE:
            raise ValueError("date must be between 2000-01-01 and 2100-12-31")
        return value


class HolidayUpdateRequest(HolidayCreateRequest):
    """WP38: PUT replaces every field, the same rules as create."""


class HolidayResponse(BaseModel):
    id: uuid.UUID
    name: str
    date: date
    is_optional: bool
    applies_to_department_id: uuid.UUID | None
    applies_to_location_id: uuid.UUID | None = None
    description: str | None = None

    model_config = {"from_attributes": True}


class HolidayCopyYearRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_year: int = Field(ge=2000, le=2100)
    to_year: int = Field(ge=2000, le=2100)


class HolidayCopyYearResponse(BaseModel):
    copied: int
    skipped: int


class OptionalHolidayItem(BaseModel):
    holiday: HolidayResponse
    taken: bool
    claim_id: uuid.UUID | None


class OptionalHolidayTakeRequest(BaseModel):
    """Empty for yourself; HR may name an employee."""

    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID | None = None


class MyOptionalHolidaysResponse(BaseModel):
    year: int
    allowed: int
    used: int
    holidays: list[OptionalHolidayItem]


class OptionalHolidayClaimResponse(BaseModel):
    id: uuid.UUID
    holiday_id: uuid.UUID
    employee_id: uuid.UUID
    holiday_name: str
    holiday_date: date
    employee_name: str
    created_at: dt.datetime


class HolidayImportRegionalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country: str = "IN"
    state: str = "Gujarat"
    year: int = Field(default=2026, ge=2000, le=2100)


class HolidayImportResponse(BaseModel):
    message: str
    imported_count: int
    total_holidays: int
    holidays: list[HolidayResponse]


# Leave types (routes 58-60)
_NameStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
_CodeStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=2, max_length=10, pattern=r"^[A-Za-z0-9]+$"
    ),
]
_DaysDecimal = Annotated[Decimal, Field(ge=0, le=365, allow_inf_nan=False)]
_MaxDays = Annotated[int, Field(ge=1, le=365)]


def _check_half_steps(*values: Decimal | None) -> None:
    for value in values:
        if value is not None and (value * 2) % 1 != 0:
            raise ValueError("must be a multiple of 0.5")


class LeaveTypeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _NameStr
    code: _CodeStr
    annual_allowance: _DaysDecimal = Decimal("0")
    carry_forward_limit: _DaysDecimal = Decimal("0")
    max_consecutive_days: _MaxDays | None = None
    requires_approval: bool = True
    is_paid: bool = True
    is_encashable: bool = False
    accrual: Literal["yearly", "monthly"] = "yearly"
    year_end_action: Literal["carry_forward_cap", "carry_forward", "lapse", "encash"] = (
        "carry_forward_cap"
    )
    carry_expiry_months: int | None = Field(default=None, ge=1, le=12)
    negative_balance_limit: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("30"))
    sandwich_rule: bool = False
    group_id: uuid.UUID | None = None

    @field_validator("code")
    @classmethod
    def _upper_code(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def _check_allowances(self) -> "LeaveTypeCreateRequest":
        _check_half_steps(
            self.annual_allowance, self.carry_forward_limit, self.negative_balance_limit
        )
        if self.carry_forward_limit > self.annual_allowance:
            raise ValueError("carry_forward_limit cannot be more than annual_allowance")
        return self


class LeaveTypeUpdateRequest(BaseModel):
    """Only `max_consecutive_days` may be set to null (to clear it); every other
    field is either left out or given a value."""

    model_config = ConfigDict(extra="forbid")

    name: _NameStr | None = None
    code: _CodeStr | None = None
    annual_allowance: _DaysDecimal | None = None
    carry_forward_limit: _DaysDecimal | None = None
    max_consecutive_days: _MaxDays | None = None
    requires_approval: bool | None = None
    is_paid: bool | None = None
    is_encashable: bool | None = None
    is_active: bool | None = None
    accrual: Literal["yearly", "monthly"] | None = None
    year_end_action: Literal["carry_forward_cap", "carry_forward", "lapse", "encash"] | None = None
    carry_expiry_months: int | None = Field(default=None, ge=1, le=12)
    negative_balance_limit: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("30"))
    sandwich_rule: bool | None = None
    group_id: uuid.UUID | None = None

    @field_validator("code")
    @classmethod
    def _upper_code(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @model_validator(mode="after")
    def _no_nulls_on_required_fields(self) -> "LeaveTypeUpdateRequest":
        nullable = {"max_consecutive_days", "carry_expiry_months", "group_id"}
        for field in self.model_fields_set - nullable:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        _check_half_steps(
            self.annual_allowance, self.carry_forward_limit, self.negative_balance_limit
        )
        return self


class LeaveTypeResponse(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    annual_allowance: Decimal
    carry_forward_limit: Decimal
    max_consecutive_days: int | None
    requires_approval: bool
    is_paid: bool
    is_encashable: bool
    is_active: bool
    accrual: str = "yearly"
    year_end_action: str = "carry_forward_cap"
    carry_expiry_months: int | None = None
    negative_balance_limit: Decimal = Decimal("0")
    sandwich_rule: bool = False
    group_id: uuid.UUID | None = None

    model_config = {"from_attributes": True}


# Leaves (routes 61-66)
class LeaveApplyRequest(BaseModel):
    """Route 62. `employee_id` is optional: omitted for an employee applying
    for themselves; a manager applying for a direct report or HR applying
    for anyone must supply it."""

    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID | None = None
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    is_half_day: bool = False
    half_day_session: Literal["first_half", "second_half"] | None = None
    reason: _ReasonStr


class LeaveDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["approved", "rejected"]
    rejection_reason: _OptionalNote = None


class LeaveResponse(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    total_days: Decimal
    is_half_day: bool
    half_day_session: str | None = None
    reason: str
    status: LeaveStatus
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    rejection_reason: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class LeaveBalanceResponse(BaseModel):
    leave_type_id: uuid.UUID
    leave_type_name: str
    year: int
    opening_balance: Decimal
    allocated: Decimal
    used: Decimal
    encashed: Decimal
    available: Decimal


class LeaveSeedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    year: int | None = Field(default=None, ge=2000, le=2100)


class CheckInRequest(BaseModel):
    """Optional body for POST /attendance/check-in.  When the frontend
    captures GPS coordinates they are forwarded here; when the browser
    denies access the client may omit them (the backend will check whether
    the employee's assigned location has a geofence configured and raise
    GeolocationPermissionError if it does)."""

    model_config = ConfigDict(extra="forbid")

    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    # `accuracy` is meters of GPS uncertainty reported by the browser;
    # logged to notes for audit, not used in the fence calculation.
    device_accuracy: float | None = Field(default=None, ge=0.0)


class CalendarDayResponse(BaseModel):
    """A single day cell in the attendance calendar matrix."""

    date: date
    day_of_week: int  # 0 = Monday … 6 = Sunday (Python isoweekday - 1)
    status: str  # AttendanceStatus value, or "no_record"
    work_duration_hours: Decimal | None = None
    check_in: datetime | None = None
    check_out: datetime | None = None
    badge_label: str | None = None  # "On Leave", "Diwali", etc.
    holiday_name: str | None = None
    leave_type_name: str | None = None
    is_today: bool = False
    is_future: bool = False


class CalendarResponse(BaseModel):
    employee_id: uuid.UUID
    month: int
    year: int
    days: list[CalendarDayResponse]
    summary: dict[str, int]  # {"present": 18, "absent": 2, …}


# --- Attendance policies (phase 7, package 7.1) ---

PenaltyDays = Literal["0", "0.5", "1"]
PolicyRole = Literal["owner", "hr_admin", "manager", "employee"]
POLICY_TARGET_FIELDS = (
    "employee_id",
    "department_id",
    "designation_id",
    "grade_id",
    "location_id",
    "user_role",
    "group_id",
)


class AttendancePolicyWrite(BaseModel):
    """Create or replace a policy. Every rule is off at 0."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # Who it applies to: at most one of these; none means everyone.
    group_id: uuid.UUID | None = None
    employee_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    grade_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    user_role: PolicyRole | None = None
    priority: int = Field(default=100, ge=1, le=1000)
    late_grace_minutes: int = Field(default=0, ge=0, le=240)
    late_marks_per_penalty: int = Field(default=0, ge=0, le=31)
    late_penalty_days: Decimal = Field(default=Decimal("0"))
    short_marks_per_penalty: int = Field(default=0, ge=0, le=31)
    short_penalty_days: Decimal = Field(default=Decimal("0"))
    missed_punch_penalty_days: Decimal = Field(default=Decimal("0"))
    deduct_leave_type_id: uuid.UUID | None = None

    @field_validator("late_penalty_days", "short_penalty_days", "missed_punch_penalty_days")
    @classmethod
    def _half_or_whole(cls, v: Decimal) -> Decimal:
        if v not in (Decimal("0"), Decimal("0.5"), Decimal("1")):
            raise ValueError("A penalty is 0, 0.5 or 1 day.")
        return v

    @model_validator(mode="after")
    def _one_target(self) -> "AttendancePolicyWrite":
        if sum(getattr(self, f) is not None for f in POLICY_TARGET_FIELDS) > 1:
            raise ValueError(
                "A policy applies to one thing: a person, a department, a role, a level, "
                "a location or a group."
            )
        return self


class AttendancePolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    group_id: uuid.UUID | None
    employee_id: uuid.UUID | None
    department_id: uuid.UUID | None
    designation_id: uuid.UUID | None
    grade_id: uuid.UUID | None
    location_id: uuid.UUID | None
    user_role: str | None
    priority: int
    late_grace_minutes: int
    late_marks_per_penalty: int
    late_penalty_days: Decimal
    short_marks_per_penalty: int
    short_penalty_days: Decimal
    missed_punch_penalty_days: Decimal
    deduct_leave_type_id: uuid.UUID | None


class SettleMonthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)


class AttendancePenaltyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    employee_id: uuid.UUID
    employee_name: str | None = None
    employee_code: str | None = None
    policy_id: uuid.UUID | None
    kind: str
    marks: int
    dates: list[str]
    days: Decimal
    leave_type_id: uuid.UUID | None
    leave_days: Decimal
    lop_days: Decimal


class SettleMonthResult(BaseModel):
    month: int
    year: int
    employees: int
    penalties: list[AttendancePenaltyOut]


# --- Work calendars (phase 7, package 7.2) ---


class WorkCalendarWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    location_id: uuid.UUID
    weekend_days: list[int] = Field(default_factory=lambda: [6, 7])
    saturday_off_weeks: list[int] = Field(default_factory=list)
    half_day_weekdays: list[int] = Field(default_factory=list)

    @field_validator("weekend_days", "half_day_weekdays")
    @classmethod
    def _days(cls, value: list[int]) -> list[int]:
        return _weekdays(value) or []

    @field_validator("saturday_off_weeks")
    @classmethod
    def _weeks(cls, value: list[int]) -> list[int]:
        if any(w < 1 or w > 5 for w in value) or len(set(value)) != len(value):
            raise ValueError("Saturdays of the month are 1 to 5, each once.")
        return sorted(value)

    @model_validator(mode="after")
    def _no_overlap(self) -> "WorkCalendarWrite":
        if set(self.weekend_days) & set(self.half_day_weekdays):
            raise ValueError("A weekend day cannot also be a half day.")
        return self


class WorkCalendarOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    location_id: uuid.UUID
    weekend_days: list[int]
    saturday_off_weeks: list[int]
    half_day_weekdays: list[int]


# --- Changing the leave year (phase 7, package 7.3) ---


class LeaveYearChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_month: int = Field(ge=1, le=12)


class LeaveYearClosingRow(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    leave_type: str
    unused: Decimal
    action: str
    carried: Decimal
    encashed: Decimal
    lapsed: Decimal


class LeaveYearChangePreview(BaseModel):
    current_start_month: int
    start_month: int
    current_year: int
    effect: Literal["unchanged", "continues", "closes_now", "refused"]
    current_year_ends: date | None = None
    next_year_starts: date | None = None
    possible_from: date | None = None
    closing: list[LeaveYearClosingRow]


class ShiftDepartmentAssignRequest(BaseModel):
    """Phase 7: assign a shift to every active employee of a department at once."""

    model_config = ConfigDict(extra="forbid")

    department_id: uuid.UUID
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def _order(self) -> "ShiftDepartmentAssignRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must be on or after effective_from")
        return self


class ShiftDepartmentAssignResult(BaseModel):
    assigned: list[uuid.UUID]
    skipped: list[dict[str, str]]


# ── WP37: shift rotation, roster and day overrides ──────────────────────────────────


class ShiftRotationWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    # 1-62 days, each a shift id or null for a day off.
    pattern: list[uuid.UUID | None] = Field(min_length=1, max_length=62)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v


class ShiftRotationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    pattern: list[uuid.UUID | None]
    is_active: bool
    created_at: datetime


class RotationAssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rotation_id: uuid.UUID
    employee_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    anchor_date: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def _one_target(self) -> "RotationAssignmentCreate":
        targets = [self.employee_id, self.department_id, self.group_id]
        if sum(t is not None for t in targets) != 1:
            raise ValueError("Choose exactly one of employee, department or group")
        if self.effective_to is not None and self.effective_to < self.anchor_date:
            raise ValueError("The end date cannot be before the start date")
        return self


class RotationAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rotation_id: uuid.UUID
    employee_id: uuid.UUID | None
    department_id: uuid.UUID | None
    group_id: uuid.UUID | None
    anchor_date: date
    effective_to: date | None


class ShiftOverrideWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    date: dt.date
    shift_id: uuid.UUID | None = None  # null: a day off
    note: str | None = Field(default=None, max_length=500)


class ShiftOverrideResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    date: dt.date
    shift_id: uuid.UUID | None
    note: str | None


class RosterChangeView(BaseModel):
    """A draft or pending change laid over a roster cell (package 22, O38)."""

    id: uuid.UUID
    kind: Literal["assign", "swap"]
    status: Literal["draft", "pending"]
    shift_id: uuid.UUID | None
    shift_name: str | None
    swap_id: uuid.UUID | None
    #: The caller may approve or reject it (Rule 14: the screen shows the buttons only then).
    can_decide: bool


class RosterDay(BaseModel):
    date: dt.date
    shift_id: uuid.UUID | None
    shift_name: str | None
    start_time: dt.time | None = None
    end_time: dt.time | None = None
    #: O37: the shift ends the next day; drawn as one bar.
    crosses_midnight: bool = False
    source: Literal["override", "direct", "rotation"] | None
    day_off: bool
    #: Set when a day override decided this day: the id a correction is cleared by.
    override_id: uuid.UUID | None = None
    change: RosterChangeView | None = None


class RosterRow(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str | None
    department_id: uuid.UUID | None = None
    days: list[RosterDay]


class RosterWarning(BaseModel):
    """O39, computed by the server: ``no_cover`` (hours nobody is rostered), ``min_rest``,
    ``max_consecutive`` or ``unpublished`` (a draft too close to its day)."""

    kind: Literal["no_cover", "min_rest", "max_consecutive", "unpublished"]
    date: dt.date
    employee_id: uuid.UUID | None
    employee_name: str | None
    from_hour: int | None = None
    to_hour: int | None = None
    detail: str


class RosterShift(BaseModel):
    id: uuid.UUID
    name: str
    start_time: dt.time
    end_time: dt.time
    crosses_midnight: bool


class RosterResponse(BaseModel):
    start: dt.date
    end: dt.date
    rows: list[RosterRow]
    warnings: list[RosterWarning] = []
    shifts: list[RosterShift] = []
    change_mode: Literal["batch", "immediate"] = "batch"
    draft_count: int = 0
    can_publish: bool = False
    night_window_start: str | None = None
    night_window_end: str | None = None


class RosterChangeCreate(BaseModel):
    """O38: drag to assign (``shift_id``; null is a day off) or drag to swap
    (``other_employee_id``: the two people trade that day's shifts)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["assign", "swap"]
    employee_id: uuid.UUID
    date: dt.date
    shift_id: uuid.UUID | None = None
    other_employee_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class RosterChangeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    date: dt.date
    shift_id: uuid.UUID | None
    kind: str
    swap_id: uuid.UUID | None
    status: str


class RosterPublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: dt.date = Field(alias="from")
    end: dt.date = Field(alias="to")


class RosterPublishResult(BaseModel):
    applied: int
    pending: int


class RosterDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool
    note: str | None = Field(default=None, max_length=500)


# ── Package 22 Part B: the HR attendance report ───────────────────────────────────────

ReportState = Literal[
    "present",
    "half_day",
    "absent",
    "leave",
    "holiday",
    "week_off",
    "missed_punch",
    "awaiting_correction",
    "not_employed",
]


class ReportCell(BaseModel):
    date: dt.date
    state: ReportState
    code: str
    hours: Decimal | None
    lop: Decimal
    #: After the attendance cut-off: its loss of pay is settled by next month's correction.
    deferred: bool


class ReportRowTotals(BaseModel):
    present: Decimal
    absent: Decimal
    leave: Decimal
    lop: Decimal
    hours: Decimal
    overtime_hours: Decimal


class ReportRow(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str | None
    department_id: uuid.UUID | None
    cells: list[ReportCell]
    totals: ReportRowTotals
    #: O47: the loss of pay in the month's approved or paid run, when there is one.
    run_lop_days: Decimal | None
    lop_differs: bool


class ReportLegendEntry(BaseModel):
    state: ReportState
    code: str
    label: str


class ReportColumnTotal(BaseModel):
    date: dt.date
    present: Decimal


class AttendanceReportResponse(BaseModel):
    year: int
    month: int
    start: dt.date
    end: dt.date
    legend: list[ReportLegendEntry]
    rows: list[ReportRow]
    column_totals: list[ReportColumnTotal]
    finalized_run: bool
    total: int
    page: int
    limit: int
    pages: int


class ReportPunch(BaseModel):
    at: datetime
    direction: str
    source: str


class ReportCorrection(BaseModel):
    requested_at: datetime
    check_in: datetime | None
    check_out: datetime | None
    reason: str
    status: str
    decided_by: str | None
    decided_at: datetime | None


class ReportLeave(BaseModel):
    leave_type: str
    status: str
    start_date: dt.date
    end_date: dt.date
    is_half_day: bool
    decided_by: str | None
    decided_at: datetime | None


class ReportTrailEntry(BaseModel):
    at: datetime
    event: str
    by: str | None
    note: str | None


class AttendanceReportDay(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    date: dt.date
    state: ReportState
    code: str
    hours: Decimal | None
    lop: Decimal
    paid_leave: Decimal
    deferred: bool
    check_in: datetime | None
    check_out: datetime | None
    punches: list[ReportPunch]
    corrections: list[ReportCorrection]
    leaves: list[ReportLeave]
    trail: list[ReportTrailEntry]
