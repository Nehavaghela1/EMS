import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.core.official_sources import validate_source_url
from app.core.time import utcnow
from app.modules.payroll.models import (
    CalculationType,
    PercentageOf,
    ReimbursementStatus,
    ReimbursementType,
    SalaryComponentType,
    TaxRegime,
)

# Input limits for salary structures and assignments (Spec 7.6 column sizes). They are limits
# on what a request may carry, not statutory rates.
_MAX_MONEY = Decimal("99999999.99")
_STRUCTURE_NAME = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
_LEVEL = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
_COUNTRY = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
# A country code as sent to a platform write route: spaces cut and upper-cased here, looked up
# in the shared list by the service.
_COUNTRY_CODE = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z]{2}$")
]
_COMPONENT_NAME = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
_COMPONENT_CODE = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_]{2,20}$")]
_REASON = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
MIN_SALARY_DATE = date(2000, 1, 1)
MAX_SALARY_DATE = date(2100, 12, 31)


def _decimal_places(value: Decimal) -> int:
    exponent = value.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


class SalaryComponentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _COMPONENT_NAME
    code: _COMPONENT_CODE
    type: SalaryComponentType
    calculation_type: CalculationType
    value: Decimal | None = Field(default=None, ge=0)
    percentage_of: PercentageOf | None = None
    is_taxable: bool = True
    is_statutory: bool = False
    display_order: int = Field(default=0, ge=0, le=1000)
    # WP40: the component's own settings (see SalaryComponent).
    in_pf_wage: bool = False
    in_esi_wage: bool = True
    is_prorated: bool = True
    rounding: Literal["cent", "unit_nearest", "unit_up"] = "cent"
    hide_when_zero: bool = False
    payslip_name: _COMPONENT_NAME | None = None
    # WP45: counted towards the PF wage only below the ceiling (earnings; not with in_pf_wage).
    pf_below_ceiling_only: bool = False

    @model_validator(mode="after")
    def _value_limits(self) -> "SalaryComponentCreateRequest":
        if self.pf_below_ceiling_only and self.in_pf_wage:
            raise ValueError(
                "A component counted only below the PF ceiling cannot also always count "
                "towards the PF wage."
            )
        if self.pf_below_ceiling_only and self.type != SalaryComponentType.earning:
            raise ValueError("Only an earning can count towards the PF wage.")
        if self.value is None:
            return self
        if self.calculation_type == CalculationType.percentage:
            if self.value > 100 or _decimal_places(self.value) > 3:
                raise ValueError("A percentage must be between 0 and 100 with at most 3 decimals.")
        elif self.calculation_type == CalculationType.fixed:
            if self.value > _MAX_MONEY or _decimal_places(self.value) > 2:
                raise ValueError("A fixed amount may have at most 2 decimals.")
        return self


class SalaryComponentResponse(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    type: SalaryComponentType
    calculation_type: CalculationType
    value: Decimal | None
    percentage_of: PercentageOf | None
    is_taxable: bool
    is_statutory: bool
    display_order: int
    in_pf_wage: bool = False
    in_esi_wage: bool = True
    is_prorated: bool = True
    rounding: str = "cent"
    hide_when_zero: bool = False
    payslip_name: str | None = None
    pf_below_ceiling_only: bool = False

    model_config = {"from_attributes": True}


_SCOPE_IDS = Field(default=None, max_length=200)


class SalaryStructureCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _STRUCTURE_NAME
    country: _COUNTRY = "IN"
    level: _LEVEL | None = None
    components: list[SalaryComponentCreateRequest] = Field(default_factory=list, max_length=30)
    # WP40: who the structure is meant for (empty: anyone), and whether that is enforced.
    location_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    group_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    restrict_to_scope: bool = False


class SalaryStructureUpdateRequest(BaseModel):
    """Route 81. Does not retroactively change issued payslips (Spec 7.6) —
    payroll_items snapshots the breakdown at run time, so editing a
    structure only changes future calculations. Components are replaced
    wholesale when supplied (never a partial patch of one component —
    that would leave the "at most one balance component" invariant
    unverifiable from the request alone)."""

    model_config = ConfigDict(extra="forbid")

    name: _STRUCTURE_NAME | None = None
    level: _LEVEL | None = None
    is_active: bool | None = None
    components: list[SalaryComponentCreateRequest] | None = Field(default=None, max_length=30)
    location_ids: list[uuid.UUID] | None = _SCOPE_IDS
    department_ids: list[uuid.UUID] | None = _SCOPE_IDS
    group_ids: list[uuid.UUID] | None = _SCOPE_IDS
    restrict_to_scope: bool | None = None
    # The edition the caller read. Sent back on save, it is refused when the
    # structure has been changed by someone else in the meantime. Optional so
    # an older client still works, in which case last save wins as before.
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _required_fields_are_not_null(self) -> "SalaryStructureUpdateRequest":
        for field in (
            "name",
            "is_active",
            "components",
            "location_ids",
            "department_ids",
            "group_ids",
            "restrict_to_scope",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} may not be null.")
        return self


class SalaryStructureResponse(BaseModel):
    id: uuid.UUID
    name: str
    country: str
    level: str | None
    is_active: bool
    version: int
    created_at: datetime
    updated_at: datetime
    # Email, as the audit log identifies people, rather than a second style.
    created_by_email: str | None = None
    updated_by_email: str | None = None
    components: list[SalaryComponentResponse]
    location_ids: list[uuid.UUID] = []
    department_ids: list[uuid.UUID] = []
    group_ids: list[uuid.UUID] = []
    restrict_to_scope: bool = False

    model_config = {"from_attributes": True}


class SalaryStructureListItem(BaseModel):
    id: uuid.UUID
    name: str
    country: str
    level: str | None
    is_active: bool
    version: int
    component_count: int
    location_ids: list[uuid.UUID] = []
    department_ids: list[uuid.UUID] = []
    group_ids: list[uuid.UUID] = []
    restrict_to_scope: bool = False
    created_at: datetime
    updated_at: datetime
    # Email, as the audit log identifies people, rather than a second style.
    created_by_email: str | None = None
    updated_by_email: str | None = None


class SalaryStructureSuggestion(BaseModel):
    """WP40: an active structure on an employee's salary screen. `fits`: the employee is in
    everything the structure is set for; `matched_on` names what it matched ("location",
    "department", "group", "level"), empty for a structure meant for anyone or one that does
    not fit."""

    id: uuid.UUID
    name: str
    level: str | None
    restrict_to_scope: bool
    fits: bool
    matched_on: list[str]


class SalaryAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    structure_id: uuid.UUID
    ctc: Decimal = Field(gt=0, le=_MAX_MONEY, decimal_places=2)
    effective_from: date
    revision_reason: _REASON | None = None
    hourly_rate: Decimal | None = Field(default=None, gt=0, le=_MAX_MONEY, decimal_places=2)

    @field_validator("effective_from")
    @classmethod
    def _effective_from_in_range(cls, value: date) -> date:
        if not MIN_SALARY_DATE <= value <= MAX_SALARY_DATE:
            raise ValueError("effective_from must be between 2000 and 2100.")
        return value


class SalaryHistoryItem(BaseModel):
    """One row of an employee's salary history (route `salary-history`)."""

    id: uuid.UUID
    structure_id: uuid.UUID
    structure_name: str
    ctc: Decimal
    effective_from: date
    effective_to: date | None
    revision_reason: str | None
    created_at: datetime


class SalaryComponentAmount(BaseModel):
    """One line of the computed breakdown (route 84). `amount` is null for
    a statutory component — PF/ESI/TDS are computed by the payslip engine
    (WP-18, not this session), never estimated here."""

    code: str
    name: str
    type: SalaryComponentType
    amount: Decimal | None
    note: str | None = None


class EmployeeSalaryResponse(BaseModel):
    employee_id: uuid.UUID
    structure_id: uuid.UUID
    structure_name: str
    ctc: Decimal
    hourly_rate: Decimal | None = None
    effective_from: date
    effective_to: date | None
    revision_reason: str | None
    earnings: list[SalaryComponentAmount]
    deductions: list[SalaryComponentAmount]
    gross_earnings: Decimal


PAYOUT_ACCOUNT_MASK = "********"
_ACCOUNT_NUMBER = re.compile(r"[0-9]{9,18}")
_MASKED_ACCOUNT_NUMBER = re.compile(r"\*+[0-9]{0,4}")
_IFSC_CODE = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")
#: WP27: an IBAN (country code, two check digits, then the account); the country and its
#: length are checked against the company's payroll pack in the service.
IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")


def mask_payout_account_number(last4: str | None) -> str | None:
    """Eight asterisks plus the stored last four digits, whatever the number's length."""
    return None if last4 is None else PAYOUT_ACCOUNT_MASK + last4


def is_masked_account_number(value: str) -> bool:
    """A value made only of asterisks and (at most) the last four digits: what a client sends
    back when it re-submits the masked value it was shown."""
    return _MASKED_ACCOUNT_NUMBER.fullmatch(value) is not None


class StatutoryRateResponse(BaseModel):
    id: uuid.UUID
    country: str
    scheme: str
    employee_rate: Decimal
    employer_rate: Decimal
    wage_ceiling: Decimal
    employer_epf_rate: Decimal | None
    employer_eps_rate: Decimal | None
    edli_rate: Decimal | None
    admin_charge_rate: Decimal | None
    employee_exempt_daily_wage: Decimal | None
    contribution_period_starts: list[int] | None = None
    effective_from: date
    effective_to: date | None
    source_url: str
    source_title: str
    source_note: str | None
    verified_on: date

    model_config = {"from_attributes": True}


class StatutoryConfigResponse(BaseModel):
    country: str
    pf_enabled: bool
    pf_restrict_to_ceiling: bool
    esi_enabled: bool
    pt_enabled: bool
    pt_state: str | None
    pt_state_source: str = "company"
    pt_exempt_states: list[str] = []
    lwf_enabled: bool
    lwf_employee_amount: Decimal | None
    lwf_months: list[int] | None
    tds_enabled: bool
    payslip_release: str = "on_finalize"
    statutory_due_days: dict[str, int] = {}
    default_tax_regime: TaxRegime
    payout_bank_name: str | None = None
    payout_account_number: str | None = None
    payout_ifsc_code: str | None = None
    payout_enabled: bool = False
    # Read-only: the platform rates in force today, each with its official source. Filled by
    # the service; a company cannot change them (5.2).
    #: WP27: the statutory schemes the company's country has; nothing else is offered.
    offered_schemes: list[str] = []
    currency: str | None = None
    #: WP32: the country's percentage schemes with no column of their own, on or off, and
    #: their display names (the UAE: {"gpssa": ...}). Empty for a country with none.
    scheme_switches: dict[str, bool] = {}
    scheme_labels: dict[str, str] = {}
    country_name: str | None = None
    effective_rates: list[StatutoryRateResponse] = []
    #: WP45: PF options. `pf_employer_in_ctc` is resolved (the country's default when unset).
    pf_employer_in_ctc: bool | None = None
    pf_edli_in_ctc: bool = False
    pf_prorate_ceiling: bool = False
    #: WP44: the employer's registration numbers and the tax deductor.
    tan_number: str | None = None
    pf_establishment_code: str | None = None
    esi_employer_code: str | None = None
    tds_circle: str | None = None
    deductor_name: str | None = None
    deductor_designation: str | None = None
    #: WP44: the numbers the company's country has, with their names and format hints.
    employer_id_fields: list["StatutoryIdField"] = []

    # `payout_account_number` is not a column: the service fills it (masked, or the plain
    # number on an audited reveal). The blob and last4 columns are never fields here.
    model_config = {"from_attributes": True}


DueComponent = Annotated[str, Field(min_length=1, max_length=20)]
DueDay = Annotated[int, Field(ge=1, le=28)]


class StatutoryConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pf_enabled: bool | None = None
    pf_restrict_to_ceiling: bool | None = None
    esi_enabled: bool | None = None
    pt_enabled: bool | None = None
    pt_state: str | None = None
    #: WP40: "company" (every employee pays the slabs of `pt_state`) or "work_location".
    pt_state_source: Literal["company", "work_location"] | None = None
    pt_exempt_states: (
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]]
        | None
    ) = Field(default=None, max_length=60)
    lwf_enabled: bool | None = None
    lwf_employee_amount: Decimal | None = None
    lwf_months: list[int] | None = None
    tds_enabled: bool | None = None
    # Package 9 Part C: when employees see their payslip.
    payslip_release: Literal["on_finalize", "manual"] | None = None
    # Package 9 Part E: the day of the next month each component is due, set by the
    # company (Spec 12: no statutory date is written in code). {"EPF": 15}.
    statutory_due_days: (
        dict[Annotated[str, Field(min_length=1, max_length=20)], Annotated[int, Field(ge=1, le=28)]]
        | None
    ) = None
    #: WP32: switch the country's percentage schemes on or off by key ({"gpssa": true}).
    scheme_switches: dict[str, bool] | None = None
    default_tax_regime: TaxRegime | None = None
    payout_bank_name: str | None = None
    payout_account_number: str | None = None
    payout_ifsc_code: str | None = None
    payout_enabled: bool | None = None
    #: WP45: PF options.
    pf_employer_in_ctc: bool | None = None
    pf_edli_in_ctc: bool | None = None
    pf_prorate_ceiling: bool | None = None
    #: WP44: upper-cased with spaces removed; the format is the country's (checked by the
    #: service). Empty clears.
    tan_number: str | None = None
    pf_establishment_code: str | None = None
    esi_employer_code: str | None = None
    tds_circle: str | None = Field(default=None, max_length=100)
    deductor_name: str | None = Field(default=None, max_length=100)
    deductor_designation: str | None = Field(default=None, max_length=100)

    @field_validator("tan_number", "pf_establishment_code", "esi_employer_code")
    @classmethod
    def _registration_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = "".join(value.split()).upper()
        return value or None

    @field_validator("tds_circle", "deductor_name", "deductor_designation")
    @classmethod
    def _plain_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("payout_bank_name")
    @classmethod
    def _bank_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not 1 <= len(value) <= 100:
            raise ValueError("Bank name must be 1 to 100 characters.")
        return value

    @field_validator("payout_account_number")
    @classmethod
    def _account_number(cls, value: str | None) -> str | None:
        # Never put the submitted value in the message: it is an account number.
        if value is None:
            return None
        value = value.strip()
        if is_masked_account_number(value) or _ACCOUNT_NUMBER.fullmatch(value):
            return value
        # WP34: the company's own payout account follows the same rule as an employee's: an
        # IBAN where the country uses one (the service checks which).
        compact = value.replace(" ", "").upper()
        if IBAN.fullmatch(compact):
            return compact
        raise ValueError("Account number must be 9 to 18 digits, or an IBAN.")

    @field_validator("payout_ifsc_code")
    @classmethod
    def _ifsc_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().upper()
        if not _IFSC_CODE.fullmatch(value):
            raise ValueError("IFSC code must be 4 letters, a zero, then 6 letters or digits.")
        return value

    @model_validator(mode="after")
    def _enabled_is_not_null(self) -> "StatutoryConfigUpdateRequest":
        if "payout_enabled" in self.model_fields_set and self.payout_enabled is None:
            raise ValueError("payout_enabled must be true or false.")
        for field in ("pt_state_source", "pt_exempt_states"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} may not be null.")
        return self


class PtSlabResponse(BaseModel):
    id: uuid.UUID
    country: str
    state: str
    income_min: Decimal
    income_max: Decimal | None
    monthly_amount: Decimal
    special_month: int | None
    special_month_amount: Decimal | None
    leaver_rule: str | None = None
    effective_from: date
    effective_to: date | None
    source_url: str
    source_title: str
    source_note: str | None
    verified_on: date

    model_config = {"from_attributes": True}


# --- 5.2: every rate write carries its official source ------------------------------------

_RATE = Annotated[Decimal, Field(ge=0, le=100, decimal_places=3)]
_CEILING = Annotated[Decimal, Field(gt=0, le=_MAX_MONEY, decimal_places=2)]
_SLAB_MONEY = Annotated[Decimal, Field(ge=0, le=_MAX_MONEY, decimal_places=2)]
_SOURCE_URL = Annotated[str, AfterValidator(validate_source_url)]
_SOURCE_TITLE = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


def _check_effective_from(value: date) -> date:
    if not MIN_SALARY_DATE <= value <= MAX_SALARY_DATE:
        raise ValueError("effective_from must be between 2000 and 2100.")
    return value


class _SourcedWrite(BaseModel):
    """The source of a rate write: a link on the government list, a title, the day it was
    checked (never in the future) and an optional note. Unknown fields are refused."""

    model_config = ConfigDict(extra="forbid")

    source_url: _SOURCE_URL
    source_title: _SOURCE_TITLE
    verified_on: date
    source_note: str | None = None

    @field_validator("verified_on")
    @classmethod
    def _not_in_the_future(cls, value: date) -> date:
        if value > utcnow().date():
            raise ValueError("verified_on cannot be in the future.")
        return value


class StatutoryRateCreateRequest(_SourcedWrite):
    """`POST /payroll/statutory-rates`, super_admin only."""

    # Checked against the shared country list by the service (422 naming the allowed codes).
    country: _COUNTRY_CODE = "IN"
    scheme: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=2, max_length=30, pattern=r"^[a-z0-9_]+$"
        ),
    ]
    employee_rate: _RATE
    employer_rate: _RATE
    wage_ceiling: _CEILING
    employer_epf_rate: _RATE | None = None
    employer_eps_rate: _RATE | None = None
    edli_rate: _RATE | None = None
    admin_charge_rate: _RATE | None = None
    # ESI only: average daily wage at or below which the employee pays no ESI share.
    employee_exempt_daily_wage: _CEILING | None = None
    # WP45: the first month of each contribution period (ESI: [4, 10]).
    contribution_period_starts: list[Annotated[int, Field(ge=1, le=12)]] | None = Field(
        default=None, max_length=12
    )
    effective_from: date

    _effective_from_in_range = field_validator("effective_from")(_check_effective_from)

    @model_validator(mode="after")
    def _exemption_is_an_esi_figure(self) -> "StatutoryRateCreateRequest":
        if self.employee_exempt_daily_wage is not None and self.scheme != "esi":
            raise ValueError("employee_exempt_daily_wage applies to the esi scheme only.")
        return self


class PtSlabRowInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    income_min: _SLAB_MONEY
    income_max: _SLAB_MONEY | None = None
    monthly_amount: _SLAB_MONEY
    special_month: Annotated[int, Field(ge=1, le=12)] | None = None
    special_month_amount: _SLAB_MONEY | None = None


class PtSlabPutRequest(_SourcedWrite):
    """Route 88, SA only. Adds a new effective-dated slab set for one state
    — never mutates a historical row in place (Spec 12: a payslip for a
    past month must keep resolving to the rate that was actually in force
    then)."""

    # Country and state are checked against the shared list by the service, which also stores
    # the state in its canonical spelling.
    country: _COUNTRY_CODE = "IN"
    state: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    effective_from: date
    # Work prompt 33: how this state charges a leaver in their last month ("days_worked":
    # the month's amount for the days worked; none: the full month's amount).
    leaver_rule: Literal["days_worked"] | None = None
    slabs: Annotated[list[PtSlabRowInput], Field(min_length=1)]

    _effective_from_in_range = field_validator("effective_from")(_check_effective_from)


class TaxSlabResponse(BaseModel):
    id: uuid.UUID
    country: str
    financial_year: str
    regime: TaxRegime
    min_income: Decimal
    max_income: Decimal | None
    rate_percent: Decimal
    cess_percent: Decimal
    surcharge_rules: dict | None
    effective_from: date
    source_url: str
    source_title: str
    source_note: str | None
    verified_on: date

    model_config = {"from_attributes": True}


class TaxSlabBracketInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_income: _SLAB_MONEY
    max_income: _SLAB_MONEY | None = None
    rate_percent: _RATE


class TaxSlabPostRequest(_SourcedWrite):
    """Route 90, SA only. Adds a new financial year's (or regime's)
    brackets — never mutates a past year's row in place."""

    country: _COUNTRY_CODE = "IN"
    financial_year: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{4}$")]
    regime: TaxRegime
    cess_percent: _RATE
    surcharge_rules: dict | None = None
    effective_from: date
    brackets: Annotated[list[TaxSlabBracketInput], Field(min_length=1)]

    _effective_from_in_range = field_validator("effective_from")(_check_effective_from)


class PayrollRunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)
    run_type: Literal["regular", "off_cycle"] = "regular"
    employee_ids: list[uuid.UUID] | None = None


class PayrollRunResponse(BaseModel):
    id: uuid.UUID
    month: int
    year: int
    status: str
    run_type: str
    idempotency_key: str
    total_employees: int | None
    total_gross: Decimal | None
    total_deductions: Decimal | None
    total_net: Decimal | None
    total_employer_cost: Decimal | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    pay_date: date | None = None
    error_message: str | None
    skipped_json: list[dict] | None = None
    is_attendance_unlocked: bool = False
    attendance_unlocked_at: datetime | None = None
    attendance_unlocked_by: uuid.UUID | None = None
    attendance_unlock_reason: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class PayrollRunAttendanceUnlockRequest(BaseModel):
    unlocked: bool = True
    reason: str = Field(..., min_length=1, max_length=500)


class PayrollRunAttendanceRelockRequest(BaseModel):
    unlocked: bool = False
    reason: str = Field(..., min_length=1, max_length=500)


class IssuedTemplateOut(BaseModel):
    """The template a payslip was issued with (package 19, S58)."""

    name: str | None = None
    version: int | None = None
    layout: str
    issued_at: datetime | None = None


class PayrollItemResponse(BaseModel):
    id: uuid.UUID
    payroll_run_id: uuid.UUID
    month: int | None = None
    year: int | None = None
    employee_id: uuid.UUID
    ctc_snapshot: Decimal
    gross_salary: Decimal
    total_deductions: Decimal
    net_salary: Decimal
    employer_cost: Decimal
    earnings_json: list[dict]
    deductions_json: list[dict]
    employer_contributions_json: list[dict]
    working_days: Decimal
    present_days: Decimal
    absent_days: Decimal
    half_days: Decimal
    paid_leave_days: Decimal
    lop_days: Decimal
    reimbursement_amount: Decimal
    # The salary rows the month was paid at (more than one after a mid-month raise).
    salary_segments_json: list[dict] | None = None
    # Bank account number: full on the employee's own payslip, masked on anyone else's,
    # None when no bank account is on record.
    payout_account_number: str | None = None
    #: WP34: the currency the amounts are in, and the net pay in words (the country's way).
    currency: str | None = None
    net_pay_in_words: str | None = None
    #: Package 19 (S58): which template this payslip was issued with (name, version,
    #: layout, when). Never the options. None on a payslip issued before the freeze.
    issued_template: IssuedTemplateOut | None = None

    model_config = {"from_attributes": True}

    @field_validator("issued_template", mode="before")
    @classmethod
    def _issued_view(cls, v: Any) -> Any:
        from app.modules.payroll.template_freeze import public_view

        return v if isinstance(v, IssuedTemplateOut) else public_view(v)


class PayrollItemDetailResponse(PayrollItemResponse):
    payment_status: str = "pending"
    paid_on: date | None = None
    bank_reference: str | None = None


class PaymentExclusion(BaseModel):
    """An employee left out of a run's payment file, and why. Never a bank detail or an amount."""

    employee_id: uuid.UUID
    reason: str


class PayrollPaymentItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    status: Literal["paid", "failed"]
    paid_on: date | None = None
    bank_reference: Annotated[
        str | None,
        StringConstraints(max_length=64, pattern=r"^[A-Za-z0-9_\-\.\/\s]+$"),
    ] = None


class PayrollPaymentRecordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payments: list[PayrollPaymentItemInput]


class PayrollRunDetailResponse(BaseModel):
    run: PayrollRunResponse
    items: list[PayrollItemResponse]
    # None for a run that is not approved yet or was approved before payment lines were saved.
    payment_exclusions: list[PaymentExclusion] | None = None


class PayrollPaymentRecordResponse(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str
    amount: Decimal
    status: str
    bank_reference: str | None = None
    paid_on: date | None = None

    model_config = {"from_attributes": True}


class BankAccountRequest(BaseModel):
    """`PUT` of an employee's bank details (5.8). Every field is required; a client that
    re-submits the masked account number keeps the stored one."""

    model_config = ConfigDict(extra="forbid")

    account_holder: str
    bank_name: str
    #: An Indian account number (9 to 18 digits) or, where the country uses one, an IBAN.
    account_number: str
    #: Required where the country identifies a branch by IFSC (India); absent for IBAN.
    ifsc_code: str | None = None

    @field_validator("account_holder")
    @classmethod
    def _holder(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 100:
            raise ValueError("Account holder must be 1 to 100 characters.")
        return value

    @field_validator("bank_name")
    @classmethod
    def _bank(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 100:
            raise ValueError("Bank name must be 1 to 100 characters.")
        return value

    @field_validator("account_number")
    @classmethod
    def _number(cls, value: str) -> str:
        # Never put the submitted value in the message: it is an account number.
        value = value.strip()
        if "•" in value or "\u2022" in value:
            raise ValueError("Account number cannot contain bullet characters.")
        compact = value.replace(" ", "").upper()
        if IBAN.fullmatch(compact):
            return compact
        if is_masked_account_number(value) or _ACCOUNT_NUMBER.fullmatch(value):
            return value
        raise ValueError("Account number must be 9 to 18 digits, or an IBAN.")

    @field_validator("ifsc_code")
    @classmethod
    def _ifsc(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().upper()
        if not _IFSC_CODE.fullmatch(value):
            raise ValueError("IFSC code must be 4 letters, a zero, then 6 letters or digits.")
        return value


class BankAccountResponse(BaseModel):
    employee_id: uuid.UUID
    account_holder: str
    bank_name: str
    # Eight asterisks and the last four digits; the whole number only on an audited reveal.
    account_number: str
    ifsc_code: str | None
    updated_at: datetime


# Input limits for a claim (5.6): what a request may carry, not statutory figures.
MAX_REIMBURSEMENT_AMOUNT = Decimal("1000000.00")
_CLAIM_TEXT = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
_REJECTION_REASON = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class ReimbursementCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ReimbursementType
    amount: Decimal = Field(gt=0, le=MAX_REIMBURSEMENT_AMOUNT, decimal_places=2)
    expense_date: date
    description: _CLAIM_TEXT
    file_object_id: uuid.UUID


class ReimbursementReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "reject"]
    rejection_reason: _REJECTION_REASON | None = Field(default=None, validate_default=True)

    @field_validator("rejection_reason")
    @classmethod
    def _reason_matches_action(cls, value: str | None, info: ValidationInfo) -> str | None:
        action = info.data.get("action")
        if action == "reject" and not value:
            raise ValueError("A rejection needs a reason of 1 to 500 characters.")
        if action == "approve" and value is not None:
            raise ValueError("An approval takes no reason.")
        return value


class ReimbursementResponse(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    type: ReimbursementType
    amount: Decimal
    expense_date: date
    description: str
    file_object_id: uuid.UUID | None
    status: ReimbursementStatus
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    rejection_reason: str | None
    added_to_payroll_run_id: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}


class SendPayslipsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_ids: list[uuid.UUID] = Field(default_factory=list)


class SendPayslipsRecipientResult(BaseModel):
    employee_id: uuid.UUID
    status: Literal["queued", "skipped"]
    reason: str | None = None


class SendPayslipsResponse(BaseModel):
    run_id: uuid.UUID
    delivery: Literal["console", "queued"]
    total_selected: int
    queued_count: int
    skipped_count: int
    recipients: list[SendPayslipsRecipientResult]


# --- Tax Worksheet Schemas (Spec 1A) ----------------------------------------


class TaxWorksheetColumnItem(BaseModel):
    code: str
    name: str
    actual: str
    projection: str
    total: str


class TaxWorksheetSlabRow(BaseModel):
    slab_range: str
    rate_percent: str
    taxable_amount: str
    tax_amount: str


class TaxWorksheetResponse(BaseModel):
    status: Literal["available", "no_payroll"]
    message: str | None = None
    month: int
    year: int
    financial_year: str
    regime: str
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str
    designation: str | None
    pan_number: str | None
    pan_warning: str | None = None

    # Components broken down
    gross_earnings: list[TaxWorksheetColumnItem] = Field(default_factory=list)
    total_gross: TaxWorksheetColumnItem
    allowances_exempt: TaxWorksheetColumnItem
    previous_employment_taxable_income: TaxWorksheetColumnItem
    standard_deduction: TaxWorksheetColumnItem
    section_deductions: list[TaxWorksheetColumnItem] = Field(default_factory=list)
    income_chargeable_salaries: TaxWorksheetColumnItem
    other_income: TaxWorksheetColumnItem
    chapter_via_deductions_qualifying: TaxWorksheetColumnItem
    chapter_via_deductions_deductible: TaxWorksheetColumnItem
    total_taxable_income: str

    # Tax calculation
    slab_breakdowns: list[TaxWorksheetSlabRow] = Field(default_factory=list)
    gross_tax_liability: str
    rebate_87a: str
    marginal_relief: str
    tax_after_rebate: str
    surcharge: str
    health_education_cess: str
    total_tax_payable: str

    # TDS tracking
    tds_till_last_month: str
    tds_this_month: str
    tds_previous_employer: str
    total_tds_paid: str
    tax_payable_or_refundable: str
    remaining_months_count: int
    monthly_tds_remaining: str


# --- Annual Earnings Schemas (Spec 1B & 1C) ---------------------------------


class AnnualEarningsRowItem(BaseModel):
    group: Literal[
        "earnings", "reimbursements", "statutories", "donations", "taxes", "deductions", "net_pay"
    ]
    code: str
    name: str
    monthly_amounts: list[str | None]  # 12 elements (April to March), None if no run
    total_ytd: str


class AnnualEarningsMonthInfo(BaseModel):
    month: int
    year: int
    label: str
    has_payroll: bool
    net_salary: str | None


class AnnualEarningsResponse(BaseModel):
    financial_year: str
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str
    months: list[AnnualEarningsMonthInfo]
    rows: list[AnnualEarningsRowItem]


# --- Salary Certificate Schemas (Spec 1D) -----------------------------------


class SalaryCertificateComponent(BaseModel):
    code: str
    name: str
    type: str
    monthly_amount: str
    annual_amount: str


class SalaryCertificateResponse(BaseModel):
    company_name: str
    company_registered_address: str
    company_logo_url: str | None
    employee_id: uuid.UUID
    employee_code: str
    employee_name: str
    designation: str | None
    date_of_joining: str
    residential_address: str | None
    annual_ctc: str
    monthly_gross: str
    components: list[SalaryCertificateComponent]
    signatory_name: str
    signatory_title: str
    issued_date: str


# --- The payroll run gate (phase 8, package 8.1) ---


class ReadinessItem(BaseModel):
    employee_id: uuid.UUID | None
    employee_name: str | None
    detail: str


class ReadinessCheck(BaseModel):
    key: str
    label: str
    severity: Literal["block", "warn", "off"]
    count: int
    items: list[ReadinessItem]


class PayrollReadiness(BaseModel):
    month: int
    year: int
    ready: bool  # nothing blocks
    checks: list[ReadinessCheck]


# --- The run gate's validation log (package 5) ---


class PayrollValidationOut(BaseModel):
    """One finding: a sentence naming the employee and what it blocks, and what to open
    to fix it. An overridden finding stays in the log, marked."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    period_year: int
    period_month: int
    run_type: str
    run_id: uuid.UUID | None
    severity: Literal["error", "warning"]
    code: str
    message: str
    employee_id: uuid.UUID | None
    entity_type: str | None
    entity_id: uuid.UUID | None
    is_overridable: bool
    overridden_by: uuid.UUID | None
    overridden_at: datetime | None
    override_reason: str | None


class PayrollValidationLog(BaseModel):
    month: int
    year: int
    run_type: Literal["regular", "off_cycle"]
    # True when no error is open (every error fixed or overridden): the run may go on.
    can_run: bool
    findings: list[PayrollValidationOut]


class PayrollValidationOverrideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("An override needs a reason.")
        return v.strip()


# --- One-off pay lines (phase 8, package 8.3) ---

EARNING_CATEGORIES = ("bonus", "arrears", "other_earning")
DEDUCTION_CATEGORIES = ("recovery", "other_deduction")


class AdjustmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)
    kind: Literal["earning", "deduction"]
    category: Literal["bonus", "arrears", "other_earning", "recovery", "other_deduction"]
    label: str = Field(min_length=1, max_length=100)
    amount: Decimal = Field(gt=Decimal("0"), le=Decimal("99999999.99"), decimal_places=2)
    taxable: bool = True

    @model_validator(mode="after")
    def _category_fits_kind(self) -> "AdjustmentCreate":
        allowed = EARNING_CATEGORIES if self.kind == "earning" else DEDUCTION_CATEGORIES
        if self.category not in allowed:
            raise ValueError(f"A {self.kind} takes one of: {', '.join(allowed)}.")
        self.label = self.label.strip()
        if not self.label:
            raise ValueError("A label is required.")
        return self


class AdjustmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    month: date
    kind: str
    category: str
    label: str
    amount: Decimal
    taxable: bool
    status: str
    payroll_run_id: uuid.UUID | None
    days: Decimal | None
    auto_source: str | None = None
    lop_delta: Decimal | None = None
    amount_overridden: bool = False


# --- Salary holds (phase 8, package 8.4) ---


class HoldCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)
    reason: str = Field(min_length=1, max_length=300)

    @field_validator("reason")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("A reason is required.")
        return v


class HoldOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: uuid.UUID
    month: date
    reason: str
    released_at: datetime | None


# --- Per-employee statutory overrides (phase 8, package 8.5) ---


class StatutoryOverrideWrite(BaseModel):
    """null follows the company."""

    model_config = ConfigDict(extra="forbid")

    pf_enabled: bool | None = None
    esi_enabled: bool | None = None
    pt_enabled: bool | None = None
    tax_regime: Literal["old", "new"] | None = None
    note: str | None = Field(default=None, max_length=300)


class StatutoryOverrideOut(StatutoryOverrideWrite):
    model_config = ConfigDict(from_attributes=True)

    employee_id: uuid.UUID


class AdjustmentAmount(BaseModel):
    """8.7 / 8.8: HR overwrites the amount of a pending line."""

    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(gt=Decimal("0"), le=Decimal("99999999.99"), decimal_places=2)


class WorkOutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)


# --- Overtime policies (phase 8, package 8.8) ---


class OvertimePolicyWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    multiplier: Decimal
    wage_base: Literal["basic", "basic_da", "basic_da_retaining", "gross"]
    group_id: uuid.UUID | None = None
    priority: int = Field(default=100, ge=1, le=1000)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("A name is required.")
        return v

    @field_validator("multiplier")
    @classmethod
    def _allowed_multiplier(cls, v: Decimal) -> Decimal:
        if v not in (Decimal("1.0"), Decimal("1.5"), Decimal("2.0")):
            raise ValueError("The multiplier is 1.0, 1.5 or 2.0.")
        return v


class OvertimePolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    multiplier: Decimal
    wage_base: str
    group_id: uuid.UUID | None
    priority: int
    is_active: bool


# --- Raises (phase 9, package 9.1) ---


class RaiseProposalCreate(BaseModel):
    """Propose a raise: a percent, or the new CTC; from an appraisal summary the percent
    defaults to its recommendation."""

    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    effective_from: date
    reason: str = Field(min_length=1, max_length=240)
    increment_percent: Decimal | None = Field(default=None, gt=0, le=200, decimal_places=2)
    proposed_ctc: Decimal | None = Field(default=None, gt=0, le=_MAX_MONEY, decimal_places=2)
    summary_id: uuid.UUID | None = None

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A reason is required.")
        return value

    @model_validator(mode="after")
    def _one_amount(self) -> "RaiseProposalCreate":
        if self.increment_percent is not None and self.proposed_ctc is not None:
            raise ValueError("Give a percent or a new CTC, not both.")
        if self.increment_percent is None and self.proposed_ctc is None and not self.summary_id:
            raise ValueError("Give a percent or a new CTC.")
        return self


class RaiseProposalOut(BaseModel):
    """Amounts (`current_ctc`, `proposed_ctc`) are present only for someone who may see
    salaries; everyone else sees the percent."""

    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str
    summary_id: uuid.UUID | None
    increment_percent: Decimal
    current_ctc: Decimal | None = None
    proposed_ctc: Decimal | None = None
    effective_from: date
    reason: str
    status: str
    proposed_by: uuid.UUID
    created_at: datetime
    decided_at: datetime | None
    salary_id: uuid.UUID | None


# --- Payslip and payroll letter templates ---------------------------------------------

_HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
_SIGNATURE_DATA_URL = re.compile(r"^data:image/(png|jpeg|jpg);base64,[A-Za-z0-9+/=\s]+$")
#: About 256 KB of image once decoded (base64 is 4/3 of the bytes).
SIGNATURE_DATA_URL_MAX_LENGTH = 350_000


class DocumentTemplateOptionsIn(BaseModel):
    """Options a company may set on one layout. Every field is optional; the service
    refuses a field the document kind does not offer, so one model serves every kind."""

    model_config = ConfigDict(extra="forbid")

    show_logo: bool | None = None
    logo_size: int | None = Field(default=None, ge=32, le=160)
    show_address: bool | None = None
    accent_color: str | None = None
    footer_text: str | None = Field(default=None, max_length=300)
    show_signature: bool | None = None
    signature_image: str | None = None
    closing_salutation: str | None = Field(default=None, max_length=60)
    signer_name: str | None = Field(default=None, max_length=100)
    signer_title: str | None = Field(default=None, max_length=100)
    show_designation: bool | None = None
    show_department: bool | None = None
    show_work_location: bool | None = None
    show_date_of_joining: bool | None = None
    show_pay_date: bool | None = None
    show_tax_id: bool | None = None
    show_bank_account: bool | None = None
    show_statutory_ids: bool | None = None
    show_ytd: bool | None = None
    show_employer_contributions: bool | None = None
    show_net_in_words: bool | None = None
    show_reimbursements: bool | None = None
    show_annual_column: bool | None = None
    # Package 19 (S56): checked against their catalogue settings by the service.
    blocks: list[str] | None = None
    block_order: str | None = Field(default=None, max_length=200)
    font_size: Decimal | None = None
    hidden_components: str | None = Field(default=None, max_length=500)
    #: The company's name for the template; not an option. Empty means the layout's label.
    name: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, max_length=120)
    intro_text: str | None = Field(default=None, max_length=3000)
    closing_text: str | None = Field(default=None, max_length=3000)

    @field_validator("accent_color")
    @classmethod
    def _colour(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not _HEX_COLOUR.match(s):
            raise ValueError("Accent colour must be a hex colour like #2563eb.")
        return s.lower()

    @field_validator("signature_image")
    @classmethod
    def _signature(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            return None
        if len(s) > SIGNATURE_DATA_URL_MAX_LENGTH:
            raise ValueError("The signature image must be smaller than 256 KB.")
        if not _SIGNATURE_DATA_URL.match(s):
            raise ValueError("The signature must be a PNG or JPEG picture.")
        return s

    @field_validator(
        "footer_text", "closing_salutation", "signer_name", "signer_title", "title", mode="after"
    )
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() if isinstance(v, str) else v

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v:
            raise ValueError("The title cannot be empty.")
        return v

    @field_validator("intro_text", "closing_text")
    @classmethod
    def _wording(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return v.replace("\r\n", "\n").strip()


class DocumentFieldOut(BaseModel):
    name: str
    description: str
    sample: str


class DocumentLayoutOut(BaseModel):
    layout: str
    label: str
    description: str
    is_default: bool
    is_custom: bool
    options: dict
    updated_at: datetime | None = None
    #: Package 19 (S57): the company's name for it (the label when never named), and the
    #: version a payslip issued now would record.
    name: str = ""
    version: int = 1


class PreviewLineOut(BaseModel):
    name: str
    amount: str
    ytd: str | None = None


class PreviewPairOut(BaseModel):
    label: str
    value: str


class PreviewComponentOut(BaseModel):
    code: str
    name: str
    type: Literal["earning", "deduction"]
    shown: bool


class PayslipPreviewOut(BaseModel):
    """The template screen's live preview (package 19, S54). Every figure is formatted by
    the backend from the same sample payslip the PDF preview draws (Rule 13)."""

    kind: str
    layout: str
    options: dict
    blocks: list[str]
    has_logo: bool
    company_name: str
    address_lines: list[str]
    title: str
    details: list[PreviewPairOut]
    days_line: str | None = None
    show_ytd: bool
    earnings: list[PreviewLineOut]
    deductions: list[PreviewLineOut]
    gross_total: str
    deductions_total: str
    gross_ytd: str | None = None
    deductions_ytd: str | None = None
    net_label: str
    net_pay: str
    net_words: str | None = None
    net_formula: str
    reimbursements: str | None = None
    employer_contributions: list[PreviewLineOut]
    summary_rows: list[PreviewPairOut]
    #: Every sample component, shown or left off, so the screen can offer each one.
    components: list[PreviewComponentOut]


class DocumentKindOut(BaseModel):
    kind: str
    label: str
    group: Literal["payslip", "letter"]
    description: str
    default_layout: str
    #: Letters only: whether employees may download it themselves (Employee portal setting).
    employee_download: bool | None = None
    #: Letters only: whether the letter is switched on at all (Settings, templates page).
    enabled: bool | None = None
    fields: list[DocumentFieldOut]
    default_options: dict
    layouts: list[DocumentLayoutOut]


class DocumentEnabledIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class StatutoryIdField(BaseModel):
    """WP44: one statutory number, named and checked by the country's rules."""

    key: str
    label: str
    hint: str
    value: str | None = None


StatutoryConfigResponse.model_rebuild()


class EmployeeStatutoryIdsOut(BaseModel):
    employee_id: uuid.UUID
    fields: list[StatutoryIdField]


class EmployeeStatutoryIdsUpdate(BaseModel):
    """Only the numbers sent change; null or empty clears one. Upper-cased, spaces removed."""

    model_config = ConfigDict(extra="forbid")

    uan: str | None = Field(default=None, max_length=40)
    pf_member_id: str | None = Field(default=None, max_length=40)
    esi_ip_number: str | None = Field(default=None, max_length=40)

    @field_validator("uan", "pf_member_id", "esi_ip_number")
    @classmethod
    def _normalise(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = "".join(value.split()).upper()
        return value or None


class EmployeePfSettingsOut(BaseModel):
    """WP45: an employee's own PF settings."""

    employee_id: uuid.UUID
    pf_exempt: bool = False
    pf_wage_rule: Literal["actual", "restricted"] | None = None


class EmployeePfSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pf_exempt: StrictBool | None = None
    #: "actual" pays on the full PF wage, "restricted" caps it; null follows the company.
    pf_wage_rule: Literal["actual", "restricted"] | None = None


class PayrollPortalOut(BaseModel):
    """What an employee's payroll pages show: the banner HR set, whom to ask, and which
    letters they may download themselves."""

    banner_message: str | None
    contact_name: str | None
    contact_email: str | None
    documents: list[str]


class BonusLetterItemOut(BaseModel):
    id: uuid.UUID
    label: str
    amount: Decimal
    month: date
    status: str


class SalaryRevisionItemOut(BaseModel):
    id: uuid.UUID
    ctc: Decimal
    effective_from: date
    previous_ctc: Decimal | None
    revision_reason: str | None


# --- Package 9 Part B: payment batches ---------------------------------------------


class PaymentBatchCreate(BaseModel):
    """No `employee_ids` means every line still waiting to be paid ("pay all at once")."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    employee_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=5000)


class PaymentBatchUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class PaymentBatchPendingLine(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    name: str
    amount: Decimal


class PaymentBatchPending(BaseModel):
    """Salaries still to be batched: the total, the count, and who (to pick a batch from)."""

    amount: Decimal
    employees: int
    lines: list[PaymentBatchPendingLine] = []


class PaymentBatchOut(BaseModel):
    """The company account appears as bank, last four digits and IFSC only."""

    id: uuid.UUID
    payroll_run_id: uuid.UUID
    name: str
    description: str | None
    account_bank_name: str | None
    account_last4: str | None
    account_ifsc: str | None
    status: str
    total_amount: Decimal
    employee_count: int
    marked_paid_at: datetime | None
    created_at: datetime


class PaymentBatchInstruction(BaseModel):
    """One destination bank of a batch: how much goes to it, to how many people."""

    bank_name: str
    amount: Decimal
    employees: int


class PaymentBatchEmployee(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    name: str
    bank_name: str | None
    account_last4: str | None
    ifsc_code: str | None
    amount: Decimal


class PaymentBatchDetail(PaymentBatchOut):
    instructions: list[PaymentBatchInstruction]
    employees: list[PaymentBatchEmployee]


# --- Package 9 Part A: the payroll outcome of a finalized run (P49) ----------------


class OutcomePayables(BaseModel):
    """What the company pays its people. Only bank transfer is modelled (BLOCKERS B16)."""

    bank_transfer: Decimal
    bank_transfer_employees: int
    left_out_employees: int
    left_out_amount: Decimal
    total: Decimal


class OutcomeTax(BaseModel):
    amount: Decimal
    employees: int


class OutcomeContribution(BaseModel):
    """One configured statutory component: never a fixed list."""

    component: str
    employee_share: Decimal
    employer_share: Decimal
    other_charges: Decimal
    total: Decimal
    employees: int


class ContributionSummaryRow(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    name: str
    employee_share: Decimal
    employer_share: Decimal
    other_charges: Decimal
    total: Decimal


class ContributionSummary(BaseModel):
    """P49 "View Summary": one configured component of a finalized run, per employee."""

    component: str
    employee_share: Decimal
    employer_share: Decimal
    other_charges: Decimal
    total: Decimal
    rows: list[ContributionSummaryRow]


class RunOutcome(BaseModel):
    run_id: uuid.UUID
    year: int
    month: int
    payables: OutcomePayables
    tax: OutcomeTax | None
    contributions: list[OutcomeContribution]


# --- Package 9 Part C (P53): managing a finalized run's payslips -------------------------


class PayslipRow(BaseModel):
    employee_id: uuid.UUID
    payroll_item_id: uuid.UUID
    employee_code: str
    name: str
    department: str | None
    location: str | None
    year: int
    month: int
    active: bool
    released: bool
    held: bool
    email_sent: bool


class PayslipIdsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_ids: list[uuid.UUID] = Field(min_length=1, max_length=5000)


class PayslipDeliverIn(PayslipIdsIn):
    channel: str = Field(min_length=1, max_length=20)


class PayslipActionResult(BaseModel):
    updated: int


class PayslipChannelOut(BaseModel):
    key: str
    label: str


class PayslipSkipped(BaseModel):
    employee_id: uuid.UUID
    reason: str


class PayslipDeliveryResult(BaseModel):
    channel: str
    sent: int
    skipped: list[PayslipSkipped]


# --- Package 9 Part F (L35-L44): the employee's own payroll ------------------------------


class MyUnreleasedMonth(BaseModel):
    year: int
    month: int


class MyPayLine(BaseModel):
    name: str
    kind: Literal["earning", "deduction", "contribution"]
    previous_amount: Decimal
    current_amount: Decimal
    change: Decimal


class MyPayExplained(BaseModel):
    """F2: one month of the employee's own pay and why it differs from the month before."""

    payroll_item_id: uuid.UUID
    year: int
    month: int
    gross: Decimal
    total_deductions: Decimal
    net: Decimal
    lop_days: Decimal
    previous_year: int | None
    previous_month: int | None
    previous_net: Decimal | None
    previous_lop_days: Decimal | None
    net_change: Decimal | None
    lines: list[MyPayLine]
    reasons: list[str]


class MyStructureLine(BaseModel):
    code: str
    name: str
    type: str
    annual_amount: Decimal | None
    monthly_amount: Decimal | None
    note: str


class MySalaryStructure(BaseModel):
    structure_name: str
    annual_ctc: Decimal
    effective_from: date
    lines: list[MyStructureLine]


class MyRecoveryInstalment(BaseModel):
    year: int
    month: int
    amount: Decimal
    reduced_by_net_pay_floor: bool


class MyRecovery(BaseModel):
    """F4: a loan or advance being recovered from the employee's pay."""

    kind: str
    total_amount: Decimal
    instalment_amount: Decimal
    recovered_to_date: Decimal
    outstanding: Decimal
    floor_adjusted: bool
    instalments: list[MyRecoveryInstalment]


# --- Package 9 Part E (L22): the payroll dashboard ----------------------------------------


class DashboardCost(BaseModel):
    """Total Payroll Cost = gross pay + employer contributions."""

    gross: Decimal
    employer_contributions: Decimal
    total: Decimal


class DashboardPeriod(BaseModel):
    run_id: uuid.UUID
    year: int
    month: int
    period_start: date
    period_end: date
    status: str
    steps_done: int
    steps_total: int
    employees_in_run: int
    processed: int
    eligible: int
    cost: DashboardCost


class DashboardWaiting(BaseModel):
    key: str
    label: str
    count: int
    link: str


class DashboardTrendPoint(BaseModel):
    run_id: uuid.UUID
    year: int
    month: int
    total_cost: Decimal
    headcount: int
    cost_per_head: Decimal


class DashboardSlice(BaseModel):
    id: uuid.UUID | None
    name: str
    total_cost: Decimal
    headcount: int


class DashboardComponent(BaseModel):
    component: str
    amount: Decimal
    employees: int
    due_date: date | None
    overdue: bool


class DashboardPerson(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    name: str
    on: date


class DashboardSplit(BaseModel):
    earnings: Decimal
    deductions: Decimal
    contributions: Decimal


class PayrollDashboard(BaseModel):
    period: DashboardPeriod | None
    waiting: list[DashboardWaiting]
    trend: list[DashboardTrendPoint]
    by_department: list[DashboardSlice]
    by_location: list[DashboardSlice]
    split: DashboardSplit | None
    statutory: list[DashboardComponent]
    joiners: list[DashboardPerson]
    leavers: list[DashboardPerson]


class DashboardRow(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    name: str
    department: str | None
    location: str | None
    gross: Decimal
    employer_contributions: Decimal
    total_cost: Decimal
