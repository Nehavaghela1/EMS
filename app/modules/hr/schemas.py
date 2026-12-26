import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    TypeAdapter,
    field_validator,
    model_serializer,
    model_validator,
)

from app.core.regions import canonical_nationality
from app.core.validators import clean_phone
from app.modules.hr.models import (
    EmploymentType,
    GroupMatch,
    GroupMemberMode,
    InvitationStatus,
    ProfileChangeStatus,
)

#: Never echoes the value typed: a nationality is personal data (work prompt 32).
NATIONALITY_MESSAGE = "Nationality must be a two-letter country code from the country list."


def _nationality(v: str | None) -> str | None:
    if v is None or not str(v).strip():
        return None
    code = canonical_nationality(str(v))
    if code is None:
        raise ValueError(NATIONALITY_MESSAGE)
    return code


class DepartmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,20}$")
    parent_id: uuid.UUID | None = None
    name: str = Field(..., max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    head_employee_id: uuid.UUID | None = None
    clearance_function: Literal["it", "finance", "hr"] | None = None
    deputy_head_employee_id: uuid.UUID | None = None
    cost_centre: str | None = Field(default=None, max_length=30)
    headcount_limit: int | None = Field(default=None, ge=1, le=100000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        s = v.strip()
        if not (2 <= len(s) <= 150):
            raise ValueError("Department name must be between 2 and 150 characters.")
        return s


class DepartmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,20}$")
    parent_id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    head_employee_id: uuid.UUID | None = None
    clearance_function: Literal["it", "finance", "hr"] | None = None
    deputy_head_employee_id: uuid.UUID | None = None
    cost_centre: str | None = Field(default=None, max_length=30)
    headcount_limit: int | None = Field(default=None, ge=1, le=100000)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("Department name cannot be null.")
        s = v.strip()
        if not (2 <= len(s) <= 150):
            raise ValueError("Department name must be between 2 and 150 characters.")
        return s


class DepartmentResponse(BaseModel):
    id: uuid.UUID
    name: str
    code: str | None = None
    parent_id: uuid.UUID | None = None
    description: str | None
    head_employee_id: uuid.UUID | None
    clearance_function: Literal["it", "finance", "hr"] | None = None
    employee_count: int
    is_active: bool = True
    deputy_head_employee_id: uuid.UUID | None = None
    cost_centre: str | None = None
    headcount_limit: int | None = None
    over_limit: bool = False
    created_at: datetime


# Employees (Spec 7.3, 10.3 routes 19-26)


class EmployeeCreateRequest(BaseModel):
    """Route 20, HR only. `employee_code` is never client-supplied — it is
    generated server-side under a row lock (11.2)."""

    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(..., max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    email: EmailStr
    personal_email: EmailStr | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    gender: str | None = Field(default=None, max_length=50)
    avatar_url: str | None = None
    avatar_raw_url: str | None = None
    avatar_crop_data: dict | None = None
    avatar_visibility: Literal["everyone", "company", "only_me"] | None = "company"
    department_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    position: str | None = Field(default=None, max_length=150)
    # A grade code from the company's grades (L1, L2 and L3 ship ticked).
    level: str | None = Field(default=None, max_length=10)
    designation_id: uuid.UUID | None = None
    grade_id: uuid.UUID | None = None
    employment_type_id: uuid.UUID | None = None
    reporting_manager_id: uuid.UUID | None = None
    second_reporting_manager_id: uuid.UUID | None = None
    employment_type: EmploymentType = EmploymentType.full_time
    hire_date: date
    probation_end_date: date | None = None
    notice_period_days: int | None = Field(default=None, ge=0, le=365)
    is_attendance_exempt: bool = False
    # Work prompt 32: ISO 3166-1 alpha-2, optional.
    nationality: str | None = None
    # Work prompt 25: the company's custom fields, by key.
    custom_fields: dict[str, Any] | None = None

    _check_nationality = field_validator("nationality")(_nationality)

    @model_validator(mode="after")
    def _probation_not_before_hire(self) -> "EmployeeCreateRequest":
        # Same rule the edit route already applies.
        if self.probation_end_date and self.probation_end_date < self.hire_date:
            raise ValueError("Probation end date cannot be earlier than hire date.")
        return self

    @field_validator("first_name")
    @classmethod
    def validate_first_name(cls, v: str) -> str:
        s = v.strip()
        if not (1 <= len(s) <= 100):
            raise ValueError("First name cannot be empty.")
        return s

    @field_validator("last_name")
    @classmethod
    def validate_last_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        return s or None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not v.strip():
            raise ValueError("Phone cannot be empty string.")
        return clean_phone(v)

    @field_validator("position")
    @classmethod
    def validate_position(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("Position cannot be empty string.")
        return s

    @field_validator("email", mode="before")
    @classmethod
    def validate_and_normalize_email(cls, v: str) -> str:
        if isinstance(v, str):
            v = v.strip().lower()
        return v

    @field_validator("personal_email", mode="before")
    @classmethod
    def validate_and_normalize_personal_email(cls, v: str | None) -> str | None:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None
            v = v.lower()
        return v


class EmployeeUpdateRequest(BaseModel):
    """Route 23. One schema for both HR and Own callers — the service
    rejects (403) a non-HR caller who sets anything outside the contact
    fields (`last_name`, `personal_email`, `phone`); department, level,
    manager, dates and employment_type are HR-only (Spec 10.3 route 23).
    """

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=255)
    personal_email: EmailStr | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    gender: str | None = Field(default=None, max_length=50)
    avatar_url: str | None = None
    avatar_raw_url: str | None = None
    avatar_crop_data: dict | None = None
    avatar_visibility: Literal["everyone", "company", "only_me"] | None = "company"
    department_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    position: str | None = Field(default=None, max_length=150)
    # A grade code from the company's grades (L1, L2 and L3 ship ticked).
    level: str | None = Field(default=None, max_length=10)
    designation_id: uuid.UUID | None = None
    grade_id: uuid.UUID | None = None
    employment_type_id: uuid.UUID | None = None
    reporting_manager_id: uuid.UUID | None = None
    second_reporting_manager_id: uuid.UUID | None = None
    employment_type: EmploymentType | None = None
    hire_date: date | None = None
    probation_end_date: date | None = None
    notice_period_days: int | None = Field(default=None, ge=0, le=365)
    attendance_pay_mode: Literal["fixed", "hourly_prorata"] | None = None
    is_attendance_exempt: bool | None = None
    #: WP34: the tax identifier (India: PAN). Its format is the company country's, checked by
    #: the service from the pack; "pan" is still accepted from older clients.
    tax_id: str | None = Field(default=None, validation_alias=AliasChoices("tax_id", "pan"))
    # Work prompt 32: HR only (not a contact field); null clears it.
    nationality: str | None = None
    custom_fields: dict[str, Any] | None = None

    _check_nationality = field_validator("nationality")(_nationality)

    @field_validator("tax_id")
    @classmethod
    def validate_tax_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip().upper()
        if not s:
            return None
        if len(s) > 30:
            raise ValueError("The tax identifier must be at most 30 characters.")
        return s

    @model_validator(mode="before")
    @classmethod
    def check_non_empty_and_reject_nulls_on_non_nullable(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if not data:
            raise ValueError("At least one field must be provided for update.")

        non_nullable_fields = {
            "first_name",
            "email",
            "hire_date",
            "employment_type",
            "notice_period_days",
            "is_attendance_exempt",
        }
        for field in non_nullable_fields:
            if field in data and data[field] is None:
                raise ValueError(f"Field '{field}' cannot be null.")

        return data

    @field_validator("first_name")
    @classmethod
    def validate_first_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not (1 <= len(s) <= 100):
            raise ValueError("First name cannot be empty.")
        return s

    @field_validator("last_name")
    @classmethod
    def validate_last_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("Last name cannot be empty string.")
        return s

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not v.strip():
            raise ValueError("Phone cannot be empty string.")
        return clean_phone(v)

    @field_validator("position")
    @classmethod
    def validate_position(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("Position cannot be empty string.")
        return s

    @field_validator("email", mode="before")
    @classmethod
    def validate_and_normalize_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if isinstance(v, str):
            v = v.strip().lower()
        # Validate format using Pydantic's EmailStr adapter
        TypeAdapter(EmailStr).validate_python(v)
        return v

    @field_validator("personal_email", mode="before")
    @classmethod
    def validate_and_normalize_personal_email(cls, v: str | None) -> str | None:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None
            v = v.lower()
        return v


def _custom_value(v: Any) -> Any:
    t = v.field.field_type
    if t == "number":
        return None if v.value_number is None else format(v.value_number.normalize(), "f")
    if t == "date":
        return None if v.value_date is None else v.value_date.isoformat()
    if t == "checkbox":
        return v.value_bool
    return v.value_text


class EmployeeResponse(BaseModel):
    """Work prompt 25: a field the company hides is not in this JSON at all (the
    serializer drops it for the request's company, set by the employees router), and
    ``custom_fields`` holds the active custom fields' values by key."""

    @model_serializer(mode="wrap")
    def _drop_hidden(self, handler: Any) -> Any:
        from app.core.employee_fields import hidden_employee_keys

        data = handler(self)
        if isinstance(data, dict):
            for key in hidden_employee_keys.get():
                data.pop(key, None)
        return data

    @field_validator("custom_fields", mode="before")
    @classmethod
    def _custom_from_values(cls, v: Any) -> Any:
        if isinstance(v, dict) or v is None:
            return v or {}
        return {x.field.key: _custom_value(x) for x in v if x.field.is_active}

    custom_fields: dict[str, Any] = Field(
        default_factory=dict, validation_alias=AliasChoices("custom_fields", "custom_values")
    )
    id: uuid.UUID
    user_id: uuid.UUID | None
    system_role: str | None = None
    employee_code: str
    first_name: str
    last_name: str | None
    email: str
    personal_email: str | None
    phone: str | None
    gender: str | None = None
    avatar_url: str | None = None
    avatar_raw_url: str | None = None
    avatar_crop_data: dict | None = None
    avatar_visibility: str = "company"
    department_id: uuid.UUID | None
    location_id: uuid.UUID | None
    department: DepartmentResponse | None = None
    position: str | None
    level: str | None
    designation_id: uuid.UUID | None = None
    grade_id: uuid.UUID | None = None
    employment_type_id: uuid.UUID | None = None
    reporting_manager_id: uuid.UUID | None
    second_reporting_manager_id: uuid.UUID | None = None
    employment_type: EmploymentType
    hire_date: date
    probation_end_date: date | None
    probation_status: str = "pending"
    notice_period_days: int
    attendance_pay_mode: str | None = None
    is_active: bool
    is_attendance_exempt: bool = False
    invitation_status: InvitationStatus
    resignation_status: str
    resignation_date: date | None = None
    resignation_reason: str | None = None
    exit_reason_code: str | None = None
    last_working_date: date | None = None
    notice_waived: bool = False
    notice_recovery_days: int = 0
    pending_separation: bool = False
    separation_type: str | None = None
    termination_reason: str | None = None
    termination_notes: str | None = None
    severance_pay: Decimal | None = None
    pending_reimbursements: Decimal | None = None
    gratuity_bonus: Decimal | None = None
    asset_deductions: Decimal | None = None
    it_clearance: bool = False
    hr_clearance: bool = False
    finance_clearance: bool = False
    fnf_settled_at: datetime | None = None
    company_id: uuid.UUID | None = None
    company_name: str | None = None
    manager_name: str | None = None
    manager_email: str | None = None
    manager_position: str | None = None
    second_manager_name: str | None = None
    #: WP34: the last three characters of the tax identifier (India: PAN), from the column.
    tax_id_last3: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class EmployeeInviteInfo(BaseModel):
    """The raw activation token is never returned here (CLAUDE.md rule 10) —
    it goes out by email instead (Spec 13, WP-26). `sent_to` is the address
    it was sent to (the employee's personal email, or their work email if
    no personal one was given), so HR can confirm at a glance where to tell
    the employee to check."""

    sent_to: str
    expires_at: datetime


class EmployeeCreateResponse(EmployeeResponse):
    invite: EmployeeInviteInfo


class EmployeePanRevealResponse(BaseModel):
    employee_id: uuid.UUID
    tax_id: str
    tax_id_last3: str


class EmployeeNationalityOut(BaseModel):
    """Work prompt 32: the one response that carries a nationality. The employee reads
    their own; anyone else only an employee their reach covers (route 22's rule)."""

    employee_id: uuid.UUID
    nationality: str | None
    nationality_name: str | None


class NationalityOption(BaseModel):
    code: str
    name: str


class ManagerSearchResponse(BaseModel):
    id: uuid.UUID
    employee_code: str
    first_name: str
    last_name: str | None
    email: str
    position: str | None = None
    department_name: str | None = None

    model_config = {"from_attributes": True}


# Resignation & FnF (Routes 27-30)
class ResignationSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resignation_date: date
    last_working_date: date
    reason: str | None = None
    reason_code: str | None = Field(default=None, max_length=40)

    @field_validator("reason", mode="before")
    @classmethod
    def validate_reason(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            return str(v)
        s = v.strip()
        if len(s) > 500:
            raise ValueError("Reason must be at most 500 characters.")
        return s or None


class ResignationApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool
    last_working_date: date | None = None
    notice_waived: bool = False
    notice_recovery_days: int = Field(default=0, ge=0, le=365)


class TerminationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    termination_date: date
    reason: str = Field(..., max_length=255)
    reason_code: str | None = Field(default=None, max_length=40)
    severance_pay: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), le=Decimal("99999999999.99")
    )
    notice_pay_in_lieu: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), le=Decimal("99999999999.99")
    )
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        s = v.strip()
        if not (1 <= len(s) <= 255):
            raise ValueError("Reason must be between 1 and 255 characters.")
        return s

    @field_validator("notes")
    @classmethod
    def validate_notes(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if len(s) > 1000:
            raise ValueError("Notes must be at most 1000 characters.")
        return s or None


class FnFClearanceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    it_clearance: bool | None = None
    hr_clearance: bool | None = None
    finance_clearance: bool | None = None
    severance_pay: Decimal | None = Field(
        default=None, ge=Decimal("0.00"), le=Decimal("99999999999.99")
    )
    pending_reimbursements: Decimal | None = Field(
        default=None, ge=Decimal("0.00"), le=Decimal("99999999999.99")
    )
    gratuity_bonus: Decimal | None = Field(
        default=None, ge=Decimal("0.00"), le=Decimal("99999999999.99")
    )
    asset_deductions: Decimal | None = Field(
        default=None, ge=Decimal("0.00"), le=Decimal("99999999999.99")
    )
    mark_settled: bool | None = None
    remark: str | None = Field(default=None, max_length=255)

    @field_validator("remark")
    @classmethod
    def validate_remark(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if len(s) > 255:
            raise ValueError("Remark must be at most 255 characters.")
        return s or None


class ClearanceQueueItemResponse(BaseModel):
    id: uuid.UUID
    employee_code: str
    name: str
    department_name: str | None = None
    last_working_date: date | None = None
    it_clearance: bool = False
    hr_clearance: bool = False
    finance_clearance: bool = False
    own_clearance_flag: bool = False

    model_config = ConfigDict(from_attributes=True)


class FnFCaseResponse(BaseModel):
    id: uuid.UUID
    employee_code: str
    name: str
    department_name: str | None = None
    last_working_date: date | None = None
    separation_type: str | None = None
    it_clearance: bool = False
    hr_clearance: bool = False
    finance_clearance: bool = False


class FnFHRClearanceResponse(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    last_working_date: date
    separation_type: str | None = "voluntary"
    notice_days_required: int
    notice_days_served: int
    notice_waived: bool
    notice_recovery_days: int
    it_clearance: bool = False
    hr_clearance: bool = False
    finance_clearance: bool = False
    fnf_settled_at: datetime | None = None
    resignation_status: str = "none"
    is_active: bool = True

    model_config = ConfigDict(from_attributes=True)


class FnFITClearanceResponse(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    last_working_date: date
    separation_type: str | None = "voluntary"
    it_clearance: bool = False
    hr_clearance: bool = False
    finance_clearance: bool = False
    asset_deductions: Decimal = Decimal("0.00")
    fnf_settled_at: datetime | None = None
    resignation_status: str = "none"
    is_active: bool = True

    model_config = ConfigDict(from_attributes=True)


class FnFFinanceClearanceResponse(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    last_working_date: date
    separation_type: str | None = "voluntary"
    notice_days_required: int
    notice_days_served: int
    notice_waived: bool
    notice_recovery_days: int
    notice_recovery_amount: Decimal
    encashable_leave_days: Decimal
    leave_encashment_amount: Decimal
    unpaid_salary_days: int
    unpaid_salary_amount: Decimal
    severance_pay: Decimal = Decimal("0.00")
    pending_reimbursements: Decimal = Decimal("0.00")
    gratuity_bonus: Decimal = Decimal("0.00")
    #: WP27: the statutory end-of-service gratuity where the country has one (UAE); 0 else.
    end_of_service_gratuity: Decimal = Decimal("0.00")
    asset_deductions: Decimal = Decimal("0.00")
    it_clearance: bool = False
    hr_clearance: bool = False
    finance_clearance: bool = False
    can_release_settlement: bool = False
    fnf_settled_at: datetime | None = None
    resignation_status: str = "none"
    is_active: bool = True
    total_settlement_amount: Decimal

    model_config = ConfigDict(from_attributes=True)


class FnFSettlementResponse(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    last_working_date: date
    separation_type: str | None = "voluntary"
    termination_reason: str | None = None
    notice_days_required: int
    notice_days_served: int
    notice_waived: bool
    notice_recovery_days: int
    notice_recovery_amount: Decimal
    encashable_leave_days: Decimal
    leave_encashment_amount: Decimal
    unpaid_salary_days: int
    unpaid_salary_amount: Decimal
    monthly_gross_salary: Decimal = Decimal("0.00")
    per_day_salary: Decimal = Decimal("0.00")
    severance_pay: Decimal = Decimal("0.00")
    pending_reimbursements: Decimal = Decimal("0.00")
    gratuity_bonus: Decimal = Decimal("0.00")
    #: WP27: the statutory end-of-service gratuity where the country has one (UAE); 0 else.
    end_of_service_gratuity: Decimal = Decimal("0.00")
    asset_deductions: Decimal = Decimal("0.00")
    it_clearance: bool = False
    hr_clearance: bool = False
    finance_clearance: bool = False
    can_release_settlement: bool = False
    fnf_settled_at: datetime | None = None
    resignation_status: str = "none"
    is_active: bool = True
    total_settlement_amount: Decimal
    #: Package 25: the statement's own subtotals, so no screen adds money up. None on a
    #: snapshot saved before they existed.
    total_additions: Decimal | None = None
    total_deductions: Decimal | None = None

    model_config = ConfigDict(from_attributes=True)


class ProbationDecisionRequest(BaseModel):
    outcome: Literal["confirmed", "extended", "not_confirmed"]
    new_end_date: date | None = None
    reason: str | None = None


class ProbationDecisionResponse(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    outcome: str
    previous_end_date: date
    new_end_date: date | None = None
    reason: str | None = None
    decided_by: uuid.UUID
    decided_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Section Schemas: addresses, emergency-contacts, skills, education, experience
# ---------------------------------------------------------------------------


def _strip_str(v: Any) -> Any:
    if isinstance(v, str):
        s = v.strip()
        return s
    return v


# 1. Addresses
class EmployeeAddressCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["current", "permanent"]
    line1: str = Field(..., min_length=1, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(..., min_length=1, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    country: str = Field(..., min_length=1, max_length=100)

    @field_validator("line1", "line2", "city", "state", "postal_code", "country", mode="before")
    @classmethod
    def strip_and_validate(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("String field cannot be empty.")
            return s
        return v


class EmployeeAddressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["current", "permanent"] | None = None
    line1: str | None = Field(default=None, min_length=1, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    country: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("line1", "line2", "city", "state", "postal_code", "country", mode="before")
    @classmethod
    def strip_and_validate(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Field cannot be null.")
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("String field cannot be empty.")
            return s
        return v

    @model_validator(mode="before")
    @classmethod
    def check_not_empty(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data:
            raise ValueError("Update body cannot be empty.")
        return data


class EmployeeAddressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    company_id: uuid.UUID
    kind: str
    line1: str
    line2: str | None = None
    city: str
    state: str | None = None
    postal_code: str | None = None
    country: str
    created_at: datetime
    updated_at: datetime


# 2. Emergency Contacts
class EmployeeEmergencyContactCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    relationship: str = Field(..., min_length=1, max_length=100)
    phone: str = Field(..., min_length=1, max_length=30)
    alt_phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None

    @field_validator("name", "relationship", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Text field cannot be empty.")
            return s
        return v

    @field_validator("phone", "alt_phone", mode="before")
    @classmethod
    def validate_phone_field(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Phone cannot be empty.")
            return clean_phone(s)
        return v


class EmployeeEmergencyContactUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    relationship: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=1, max_length=30)
    alt_phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None

    @field_validator("name", "relationship", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Field cannot be null.")
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Text field cannot be empty.")
            return s
        return v

    @field_validator("phone", "alt_phone", mode="before")
    @classmethod
    def validate_phone_field(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Field cannot be null.")
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Phone cannot be empty.")
            return clean_phone(s)
        return v

    @model_validator(mode="before")
    @classmethod
    def check_not_empty(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data:
            raise ValueError("Update body cannot be empty.")
        return data


class EmployeeEmergencyContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    company_id: uuid.UUID
    name: str
    relationship: str
    phone: str
    alt_phone: str | None = None
    email: str | None = None
    created_at: datetime
    updated_at: datetime


# 3. Skills
class EmployeeSkillCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=80)
    level: Literal["beginner", "intermediate", "advanced", "expert"]
    years_experience: int | None = Field(default=None, ge=0, le=60)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Skill name cannot be empty.")
            return s
        return v


class EmployeeSkillUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=80)
    level: Literal["beginner", "intermediate", "advanced", "expert"] | None = None
    years_experience: int | None = Field(default=None, ge=0, le=60)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Field cannot be null.")
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Skill name cannot be empty.")
            return s
        return v

    @model_validator(mode="before")
    @classmethod
    def check_not_empty(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data:
            raise ValueError("Update body cannot be empty.")
        return data


class EmployeeSkillResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    company_id: uuid.UUID
    name: str
    level: str
    years_experience: int | None = None
    created_at: datetime
    updated_at: datetime


# 4. Education
class EmployeeEducationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution: str = Field(..., min_length=1, max_length=150)
    degree: str = Field(..., min_length=1, max_length=150)
    field_of_study: str | None = Field(default=None, max_length=150)
    start_date: date
    end_date: date | None = None
    grade: str | None = Field(default=None, max_length=50)

    @field_validator("institution", "degree", "field_of_study", "grade", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Field cannot be empty.")
            return s
        return v

    @model_validator(mode="after")
    def check_end_after_start(self) -> "EmployeeEducationCreate":
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class EmployeeEducationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution: str | None = Field(default=None, min_length=1, max_length=150)
    degree: str | None = Field(default=None, min_length=1, max_length=150)
    field_of_study: str | None = Field(default=None, max_length=150)
    start_date: date | None = None
    end_date: date | None = None
    grade: str | None = Field(default=None, max_length=50)

    @field_validator("institution", "degree", "field_of_study", "grade", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Field cannot be null.")
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Field cannot be empty.")
            return s
        return v

    @model_validator(mode="before")
    @classmethod
    def check_not_empty(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data:
            raise ValueError("Update body cannot be empty.")
        return data

    @model_validator(mode="after")
    def check_end_after_start(self) -> "EmployeeEducationUpdate":
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class EmployeeEducationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    company_id: uuid.UUID
    institution: str
    degree: str
    field_of_study: str | None = None
    start_date: date
    end_date: date | None = None
    grade: str | None = None
    verification_status: str
    verified_by: uuid.UUID | None = None
    verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


# 5. Experience
class EmployeeExperienceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employer: str = Field(..., min_length=1, max_length=150)
    job_title: str = Field(..., min_length=1, max_length=150)
    start_date: date
    end_date: date | None = None
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("employer", "job_title", "description", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Field cannot be empty.")
            return s
        return v

    @model_validator(mode="after")
    def check_end_after_start(self) -> "EmployeeExperienceCreate":
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class EmployeeExperienceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employer: str | None = Field(default=None, min_length=1, max_length=150)
    job_title: str | None = Field(default=None, min_length=1, max_length=150)
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("employer", "job_title", "description", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Field cannot be null.")
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("Field cannot be empty.")
            return s
        return v

    @model_validator(mode="before")
    @classmethod
    def check_not_empty(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data:
            raise ValueError("Update body cannot be empty.")
        return data

    @model_validator(mode="after")
    def check_end_after_start(self) -> "EmployeeExperienceUpdate":
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class EmployeeExperienceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    company_id: uuid.UUID
    employer: str
    job_title: str
    start_date: date
    end_date: date | None = None
    description: str | None = None
    verification_status: str
    verified_by: uuid.UUID | None = None
    verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


# ── Bulk Actions & Export (Spec 2.4) ──────────────────────────


class BulkActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=100)


class BulkActionItemReason(BaseModel):
    id: uuid.UUID
    reason: str


class BulkActionItemFailure(BaseModel):
    id: uuid.UUID
    code: str
    message: str


class BulkActionResponse(BaseModel):
    action: str
    requested: int
    succeeded: list[uuid.UUID]
    skipped: list[BulkActionItemReason]
    failed: list[BulkActionItemFailure]


class EmployeeExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str | None = None
    department_id: uuid.UUID | None = None
    is_active: bool | None = None
    level: str | None = None
    employment_type: EmploymentType | None = None
    reporting_manager_id: uuid.UUID | None = None
    role: str | None = None
    employee_ids: list[uuid.UUID] | None = Field(default=None, max_length=1000)


class EmployeeExportJobResponse(BaseModel):
    job_id: str


# --- Groups (phase 3) ---


GroupField = Literal[
    "department", "location", "employment_type", "level", "position", "gender", "reporting_manager"
]
GroupOperator = Literal["in", "not_in"]


class GroupConditionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: GroupField
    operator: GroupOperator
    values: list[str] = Field(min_length=1, max_length=100)


class GroupMemberIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    mode: GroupMemberMode


class GroupDefinition(BaseModel):
    """What decides membership: conditions combined by ``match``, plus named people."""

    model_config = ConfigDict(extra="forbid")

    match: GroupMatch = GroupMatch.all
    conditions: list[GroupConditionIn] = Field(default_factory=list, max_length=20)
    members: list[GroupMemberIn] = Field(default_factory=list, max_length=500)


class GroupWriteRequest(GroupDefinition):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Group name cannot be empty.")
        return v


class GroupConditionOut(BaseModel):
    field: str
    operator: str
    values: list[str]


class GroupMemberOut(BaseModel):
    employee_id: uuid.UUID
    mode: GroupMemberMode
    name: str
    employee_code: str


class GroupListItem(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    match: GroupMatch
    is_system: bool
    member_count: int


class GroupResponse(GroupListItem):
    conditions: list[GroupConditionOut]
    members: list[GroupMemberOut]
    created_at: datetime
    updated_at: datetime


class GroupMemberPreview(BaseModel):
    id: uuid.UUID
    employee_code: str
    name: str
    department_id: uuid.UUID | None
    position: str | None


# --- Profile change requests (phase 4, package 4.3) ---


class ProfileChangeCreate(BaseModel):
    """The new values, for fields the company has set to need approval."""

    model_config = ConfigDict(extra="forbid")

    changes: dict[str, Any] = Field(min_length=1, max_length=5)
    reason: str | None = Field(default=None, max_length=500)


class ProfileChangeOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    fields: list[str]
    changes: dict[str, Any]
    reason: str | None
    status: ProfileChangeStatus
    created_at: datetime
    decided_at: datetime | None


class DepartmentTreeNode(BaseModel):
    """One department in the tree (6.1), with its sub-departments."""

    id: uuid.UUID
    name: str
    code: str | None
    head_employee_id: uuid.UUID | None
    employee_count: int
    children: list["DepartmentTreeNode"]


# --- Letters (phase 6, package 6.4) ---

LetterType = Literal["experience", "relieving", "bonafide", "address_proof"]


class LetterRequestCreate(BaseModel):
    """An employee asks for a letter for themselves."""

    model_config = ConfigDict(extra="forbid")

    letter_type: LetterType
    purpose: str | None = Field(default=None, max_length=300)

    @field_validator("purpose")
    @classmethod
    def _strip_purpose(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None


class LetterIssueDirect(LetterRequestCreate):
    """HR issues a letter for an employee without a request (for example a relieving
    letter for someone who has already left)."""

    employee_id: uuid.UUID


class LetterReject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip_reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("A reason is required.")
        return v


class LetterOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str | None
    letter_type: LetterType
    purpose: str | None
    status: str
    created_at: datetime
    decided_at: datetime | None
    rejection_reason: str | None
    subject: str | None
    body: str | None
    #: Package 23: the reference printed on the letter, when the company numbers letters.
    reference_number: str | None = None


class LetterTypeOut(BaseModel):
    key: LetterType
    label: str
    needs_purpose: bool
    for_former_employees: bool


class CareerEventOut(BaseModel):
    """One change in an employee's career history (6.5). For a department or location
    the values are the names as they were at the time."""

    field: Literal["position", "level", "department", "location"]
    old_value: str | None
    new_value: str | None
    effective_date: date
    recorded_at: datetime


class ExitReasonOut(BaseModel):
    code: str
    kind: Literal["voluntary", "involuntary"]
    label: str


class AttritionRow(BaseModel):
    code: str | None  # None: exits recorded without a reason from the list
    label: str
    kind: str | None
    count: int


class AttritionReport(BaseModel):
    date_from: date
    date_to: date
    total: int
    by_reason: list[AttritionRow]


# --- Exit clearance checklists (phase 6, offboarding) ---

ClearanceFunction = Literal["it", "finance", "hr"]


class ChecklistItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    function: ClearanceFunction
    label: str = Field(min_length=1, max_length=200)
    department_id: uuid.UUID | None = None

    @field_validator("label")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("A label is required.")
        return v


class ChecklistItemOut(BaseModel):
    id: uuid.UUID
    function: ClearanceFunction
    label: str
    department_id: uuid.UUID | None = None
    inherited: bool = False


class EmployeeChecklistItemOut(BaseModel):
    item_id: uuid.UUID
    function: ClearanceFunction
    label: str
    ticked: bool
    ticked_at: datetime | None


class ChecklistTick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticked: bool


class OrgChartPerson(BaseModel):
    """One person on the org chart (1.10): what the directory already shows everyone,
    plus who they report to. No email, code, salary or personal data."""

    id: uuid.UUID
    name: str
    position: str | None
    department: str | None
    reporting_manager_id: uuid.UUID | None


# --- People lists: designations, grades, employment types (work prompt 24) ---

PeopleListKind = Literal["designations", "grades", "employment-types"]
EmploymentCategory = Literal["full_time", "part_time", "contract", "intern", "freelancer"]


class PeopleListItemOut(BaseModel):
    """One row of a company's designations, grades or employment types.
    ``department_id`` is set only on designations, ``category`` only on employment
    types (how payroll treats the type). ``in_use`` counts the employees, current or
    past, pointing at the row: a row in use can be deactivated but not deleted."""

    id: uuid.UUID
    name: str
    code: str | None
    is_active: bool
    display_order: int
    department_id: uuid.UUID | None = None
    category: EmploymentCategory | None = None
    in_use: int = 0


class PeopleListItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150)
    code: str | None = Field(default=None, max_length=30)
    department_id: uuid.UUID | None = None
    category: EmploymentCategory | None = None

    @field_validator("name", "code")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        return s or None


class PeopleListItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    code: str | None = Field(default=None, max_length=30)
    is_active: bool | None = None
    department_id: uuid.UUID | None = None
    category: EmploymentCategory | None = None

    @field_validator("name", "code")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        return s or None


class PeopleListOrder(BaseModel):
    """Every row of the list, in the new order (drag to reorder)."""

    model_config = ConfigDict(extra="forbid")

    ids: list[uuid.UUID] = Field(..., min_length=1, max_length=500)


# --- Employee fields an owner controls (work prompt 25) ---

CustomFieldType = Literal["text", "number", "date", "dropdown", "checkbox", "file"]


class FieldSectionOut(BaseModel):
    key: str
    name: str
    display_order: int


class EmployeeFieldOut(BaseModel):
    """One row of the field screen: a standard field (``kind`` standard, ``key`` its
    field key) or a custom one (``kind`` custom, ``id`` set)."""

    kind: Literal["standard", "custom"]
    key: str
    id: uuid.UUID | None = None
    label: str
    section: str
    display_order: int
    visible: bool
    mandatory: bool
    protected: bool = False
    field_type: str | None = None
    options: list[str] | None = None
    is_active: bool = True


class EmployeeFieldLayout(BaseModel):
    sections: list[FieldSectionOut]
    fields: list[EmployeeFieldOut]
    custom_field_limit: int


class StandardFieldUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visible: bool | None = None
    mandatory: bool | None = None
    section: str | None = Field(default=None, min_length=1, max_length=50)
    display_order: int | None = Field(default=None, ge=0, le=10000)


class CustomFieldCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(..., min_length=1, max_length=100)
    key: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,49}$")
    field_type: CustomFieldType
    options: list[str] | None = Field(default=None, max_length=100)
    section: str = Field(default="basic", min_length=1, max_length=50)
    mandatory: bool = False


class CustomFieldUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=100)
    options: list[str] | None = Field(default=None, max_length=100)
    section: str | None = Field(default=None, min_length=1, max_length=50)
    display_order: int | None = Field(default=None, ge=0, le=10000)
    mandatory: bool | None = None
    is_active: bool | None = None


class FieldSectionIn(BaseModel):
    key: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,49}$")
    name: str = Field(..., min_length=1, max_length=100)


class FieldSectionsWrite(BaseModel):
    """The whole section list, in order. A section still holding a field cannot be
    dropped."""

    model_config = ConfigDict(extra="forbid")

    sections: list[FieldSectionIn] = Field(..., min_length=1, max_length=30)


class FieldOrderItem(BaseModel):
    kind: Literal["standard", "custom"]
    key: str = Field(..., min_length=1, max_length=50)
    section: str = Field(..., min_length=1, max_length=50)


class FieldOrderWrite(BaseModel):
    """Every field, in its new section and order (drag to reorder)."""

    model_config = ConfigDict(extra="forbid")

    items: list[FieldOrderItem] = Field(..., min_length=1, max_length=200)


# -- WP42: Contacts, email verification, privacy, celebrations ----------------


class ContactCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str = Field(min_length=3, max_length=255)
    label: str = Field(default="personal", min_length=1, max_length=50)


class ContactVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=4, max_length=12)


class ContactResponse(BaseModel):
    id: uuid.UUID
    kind: str
    value: str
    label: str
    is_primary: bool
    verified_at: datetime | None = None


PrivacyField = Literal["birthday", "work_anniversary", "mobile_number"]


class PrivacyFieldChoice(BaseModel):
    """One field of the employee's own privacy control. ``choice`` is null until they
    pick; ``effective`` is who sees it now; ``options`` is empty when they cannot choose."""

    field: PrivacyField
    choice: str | None
    company_rule: str
    effective: str
    options: list[str]
    labels: dict[str, str]


class PrivacyChoicesResponse(BaseModel):
    fields: list[PrivacyFieldChoice]


class MeContactsResponse(BaseModel):
    emails: list[ContactResponse]
    phones: list[ContactResponse]
    privacy: PrivacyChoicesResponse
    self_edit_contacts: str
    max_personal_emails: int
    max_phones: int
    self_editable_fields: list[str]


class MePrivacyUpdateRequest(BaseModel):
    """The audience the employee picks per field; the service checks it is one they may
    pick (``PrivacyFieldChoice.options``)."""

    model_config = ConfigDict(extra="forbid")

    birthday: str | None = Field(default=None, max_length=20)
    work_anniversary: str | None = Field(default=None, max_length=20)
    mobile_number: str | None = Field(default=None, max_length=20)


class CelebrationItem(BaseModel):
    employee_id: uuid.UUID
    full_name: str
    kind: Literal["birthday", "anniversary"]
    date: date
    years: int | None = None
