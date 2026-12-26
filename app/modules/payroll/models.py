"""Spec 7.6. WP-16 delivers salary_structures, salary_components,
employee_salaries, statutory_configs, pt_slabs and tax_slabs — payroll_runs,
payroll_items and reimbursements are WP-19/WP-20, not this session.
"""

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy import (
    Numeric as SANumeric,
)
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import TenantBase, TimeStampedBase

# Imported for real, not only for typing: the relationships below name "User"
# as a string, and SQLAlchemy can only resolve it once the class has been
# imported. A type-only import left the seed scripts, which import this module
# without the identity one, failing to configure their mappers. Identity does
# not import payroll, so there is no cycle.
from app.modules.identity.models import User


class SalaryComponentType(str, enum.Enum):
    earning = "earning"
    deduction = "deduction"
    employer_contribution = "employer_contribution"


class CalculationType(str, enum.Enum):
    percentage = "percentage"
    fixed = "fixed"
    balance = "balance"
    statutory = "statutory"


class PercentageOf(str, enum.Enum):
    ctc = "ctc"
    basic = "basic"


class TaxRegime(str, enum.Enum):
    old = "old"
    new = "new"


class SalaryStructure(TenantBase):
    """RLS: Yes (Spec 7.6)."""

    __tablename__ = "salary_structures"
    __table_args__ = (
        Index("ix_salary_structures_company_id_is_active", "company_id", "is_active"),
        # One live structure per name per company, ignoring case (a deleted one frees its name).
        Index(
            "uq_salary_structures_company_lower_name",
            "company_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False, default="IN")
    level: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # WP40: who the structure is meant for. Empty lists mean "anyone". With
    # `restrict_to_scope` a salary on this structure can only be given to an employee who
    # matches every list that is set (and `level`, when set); without it the lists only
    # rank the suggestions on the salary screen.
    location_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PGUUID(as_uuid=True)), nullable=False, default=list, server_default=text("'{}'")
    )
    department_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PGUUID(as_uuid=True)), nullable=False, default=list, server_default=text("'{}'")
    )
    group_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PGUUID(as_uuid=True)), nullable=False, default=list, server_default=text("'{}'")
    )
    restrict_to_scope: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # A structure is the one payroll record edited in place rather than
    # appended to (employee_salaries adds a row per revision), so two people
    # editing it at once could overwrite each other silently. Every update
    # states the version it read and is refused if the row has moved on.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    components: Mapped[list["SalaryComponent"]] = relationship(
        "SalaryComponent",
        order_by="[SalaryComponent.display_order, SalaryComponent.code]",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    created_by_user: Mapped[User | None] = relationship(
        "User", foreign_keys=[created_by], lazy="joined"
    )
    updated_by_user: Mapped[User | None] = relationship(
        "User", foreign_keys=[updated_by], lazy="joined"
    )


class SalaryComponent(TenantBase):
    """RLS: Yes. Carries `company_id` and its own policy even though it is a
    child of `salary_structures` — it is reachable by UUID through routes
    78-81, and the redundancy costs one column but buys rule 1's guarantee
    (7.6)."""

    __tablename__ = "salary_components"
    __table_args__ = (
        UniqueConstraint("structure_id", "code", name="uq_salary_components_structure_code"),
        CheckConstraint(
            "rounding IN ('cent', 'unit_nearest', 'unit_up')", name="ck_salary_components_rounding"
        ),
    )

    structure_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("salary_structures.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    type: Mapped[SalaryComponentType] = mapped_column(
        SAEnum(SalaryComponentType, name="salary_component_type"), nullable=False
    )
    calculation_type: Mapped[CalculationType] = mapped_column(
        SAEnum(CalculationType, name="salary_calculation_type"), nullable=False
    )
    # Percent (e.g. 40.000 for 40%) or fixed rupee amount, depending on
    # calculation_type. NULL for balance/statutory, which are computed, not
    # read from here (Spec 7.6).
    value: Mapped[Decimal | None] = mapped_column(SANumeric(14, 3), nullable=True)
    # gross is deliberately not an option (Spec 7.6): gross isn't known until
    # the balance component resolves, so a gross-based earning would be
    # self-referential. ESI (a % of gross) is computed by the engine, not
    # from a percentage_of column.
    percentage_of: Mapped[PercentageOf | None] = mapped_column(
        SAEnum(PercentageOf, name="salary_percentage_of"), nullable=True
    )
    is_taxable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_statutory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # WP40. Provident-fund wage: the earned amounts of the components marked here; when no
    # component of the structure is marked, the basic (as before).
    in_pf_wage: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # State-insurance wage (and its ceiling test): the components marked here.
    in_esi_wage: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    # False: paid in full for any month with at least one paid day (not cut for unpaid days).
    is_prorated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    # "cent" (two places, half up), "unit_nearest" (whole unit, half up), "unit_up".
    rounding: Mapped[str] = mapped_column(
        String(20), nullable=False, default="cent", server_default="cent"
    )
    hide_when_zero: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # The name printed on the payslip; NULL prints `name`.
    payslip_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # WP45: counted towards the PF wage only while that wage is under the ceiling, and only
    # up to it. Never together with `in_pf_wage`; earnings only.
    pf_below_ceiling_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class EmployeeSalary(TenantBase):
    """RLS: Yes. Append a new row for every revision; never update an old
    one (7.6) — the row where `effective_from <= payroll_date AND
    (effective_to IS NULL OR effective_to >= payroll_date)` is the one in
    force. No two live rows for the same employee may overlap: the service
    checks it (with a lock on the employee row) and the database enforces
    it with an exclusion constraint on the employee and the date range.
    """

    __tablename__ = "employee_salaries"
    __table_args__ = (
        Index("ix_employee_salaries_company_id_employee_id", "company_id", "employee_id"),
        ExcludeConstraint(
            ("employee_id", "="),
            (
                text("daterange(effective_from, coalesce(effective_to, 'infinity'::date), '[]')"),
                "&&",
            ),
            name="ex_employee_salaries_no_overlap",
            using="gist",
            where=text("deleted_at IS NULL"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    structure_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("salary_structures.id"), nullable=False
    )
    ctc: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    revision_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # hourly_rate: used for contract/hourly employees. If NULL, the payroll engine
    # falls back to monthly_ctc / 160 (standard for full-time equivalents).
    # Store as ₹/hour to 2 decimal places (e.g. 500.00 for ₹500/hr).
    hourly_rate: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )


class StatutoryConfig(TenantBase):
    """RLS: Yes — per-company statutory switches and rates (7.6). One row
    per company, lazily created on first access with the rates verified in
    Spec 12.2 (WP-16) as defaults — HR can then edit any of them via route
    86 if their company's real situation differs (e.g. a different state,
    or an EPF-exempt establishment). The defaults below are a one-time row
    population, not a calculation — the payslip engine (WP-18) will read
    this table's columns, never a Python literal (CLAUDE.md rule 5).
    """

    __tablename__ = "statutory_configs"
    __table_args__ = (
        Index("uq_statutory_configs_company_id", "company_id", unique=True),
        CheckConstraint(
            "pt_state_source IN ('company', 'work_location')",
            name="ck_statutory_configs_pt_state_source",
        ),
        CheckConstraint(
            "payslip_release IN ('on_finalize', 'manual')",
            name="ck_statutory_configs_payslip_release",
        ),
    )

    country: Mapped[str] = mapped_column(String(2), nullable=False)

    # A company only switches PF and ESI on or off here. The rates and wage ceilings are
    # platform-managed, effective-dated rows in `statutory_rates` (5.2), each with its
    # official source; the row in force on the first day of the payroll month applies.
    pf_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pf_restrict_to_ceiling: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    esi_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    pt_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pt_state: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # WP40: "company" charges every employee the slabs of `pt_state`; "work_location" the
    # slabs of the state of the employee's work location (falling back to `pt_state`).
    pt_state_source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="company", server_default="company"
    )
    # States the company has confirmed charge no professional tax: employees working there
    # pay none. A state neither here nor with slabs on file stops the run.
    pt_exempt_states: Mapped[list[str]] = mapped_column(
        ARRAY(String(50)), nullable=False, default=list, server_default=text("'{}'")
    )
    # WP45: PF options. `pf_employer_in_ctc` NULL follows the country's pack (India: the
    # employer's PF is paid out of the CTC).
    pf_employer_in_ctc: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pf_edli_in_ctc: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    pf_prorate_ceiling: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # WP44: the employer's statutory registration numbers (which exist, and their format,
    # come from the country's payroll pack) and who deducts tax. Plain text: none of them is
    # personal data.
    tan_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pf_establishment_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    esi_employer_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    tds_circle: Mapped[str | None] = mapped_column(String(100), nullable=True)
    deductor_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    deductor_designation: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # LWF — deliberately unverified this session (Spec 12, §0.3): no
    # default rate is set, and it stays disabled until a real one is.
    lwf_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lwf_employee_amount: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    lwf_months: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger), nullable=True)

    tds_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Work prompt 32: on/off for the country's percentage schemes that have no column above
    # (the pack's `contributions`, e.g. the UAE's GPSSA), by scheme key. A missing key is off.
    scheme_switches: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    # Package 23: unlock_window, unlock_requires_approval and min_net_pay_floor moved to the
    # settings registry (payroll.unlock_window, payroll.unlock_requires_approval,
    # payroll.min_net_pay_floor); migration a7c3e9f1b5d2 copied the values and dropped them.
    # Package 9 Part C: "on_finalize" shows payslips to employees as soon as the run is
    # finalized (the behaviour before this package); "manual" waits for Release Payslips.
    payslip_release: Mapped[str] = mapped_column(
        String(20), nullable=False, default="on_finalize", server_default=text("'on_finalize'")
    )
    # Package 9 Part E: {component: day of the next month it is due}, set by the company.
    statutory_due_days: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    default_tax_regime: Mapped[TaxRegime] = mapped_column(
        SAEnum(TaxRegime, name="statutory_config_tax_regime"), nullable=False, default=TaxRegime.new
    )
    # Direct corporate banking & Zoho Payouts gateway integration
    payout_bank_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # AES-256-GCM blob (app/core/encryption.py) and the last four digits beside it, so the
    # masked value is shown without decrypting anything (Spec 9.6).
    payout_account_number_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    payout_account_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    payout_ifsc_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payout_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class PtSlab(TimeStampedBase):
    """RLS: No — government-defined, platform-managed (7.6), the same
    treatment as `industry_presets`: global reference data, not tenant
    data, because a state's Professional Tax slab isn't any one company's
    property. Effective-dated (`effective_from`/`effective_to`) so a
    lookup is always "the rate in force on this date," never "the latest
    row" — a payslip for March must use March's rate even if a newer one
    has since taken effect.
    """

    __tablename__ = "pt_slabs"
    __table_args__ = (
        Index("ix_pt_slabs_country_state_effective_from", "country", "state", "effective_from"),
        CheckConstraint(
            "leaver_rule IS NULL OR leaver_rule IN ('days_worked')", name="ck_pt_slabs_leaver_rule"
        ),
    )

    country: Mapped[str] = mapped_column(
        String(2), nullable=False, default="IN", server_default="IN"
    )
    state: Mapped[str] = mapped_column(String(50), nullable=False)
    income_min: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    income_max: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    monthly_amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    # Some states levy a different amount in one nominated month to reach
    # the constitutional ₹2,500/year cap without a uniform monthly rate
    # that would exceed it (e.g. Karnataka, Maharashtra) — Gujarat's own
    # flat ₹200/month totals ₹2,400/year already under the cap, so neither
    # column is set for its seeded rows (Spec 12.2).
    special_month: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    special_month_amount: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    # Work prompt 33: how the state charges a leaver in their last month. "days_worked":
    # the month's amount x days up to the last working day / days of the month (Gujarat's
    # schedule, Entry 1, Explanation II). NULL: the full month's amount.
    leaver_rule: Mapped[str | None] = mapped_column(String(20), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Official source (5.2): a link on the government list, a title, the day it was checked.
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_on: Mapped[date] = mapped_column(Date, nullable=False)


class StatutoryScheme(str, enum.Enum):
    epf = "epf"
    esi = "esi"


class StatutoryRate(TimeStampedBase):
    """RLS: No — government-defined, platform-managed (5.2), like `pt_slabs`. One
    effective-dated row per scheme and period; old rows are kept so a payroll month always
    resolves to the numbers in force on its first day. Rows of one scheme never overlap
    (exclusion constraint). `employer_epf_rate`, `employer_eps_rate`, `edli_rate` and
    `admin_charge_rate` are EPF-only breakdown figures (null for ESI).
    """

    __tablename__ = "statutory_rates"
    __table_args__ = (
        CheckConstraint(
            "length(scheme) >= 2 AND scheme = lower(scheme)", name="ck_statutory_rates_scheme"
        ),
        ExcludeConstraint(
            ("country", "="),
            ("scheme", "="),
            (
                text("daterange(effective_from, coalesce(effective_to, 'infinity'::date), '[]')"),
                "&&",
            ),
            name="ex_statutory_rates_no_overlap",
            using="gist",
            where=text("deleted_at IS NULL"),
        ),
    )

    country: Mapped[str] = mapped_column(
        String(2), nullable=False, default="IN", server_default="IN"
    )
    scheme: Mapped[str] = mapped_column(String(30), nullable=False)
    employee_rate: Mapped[Decimal] = mapped_column(SANumeric(6, 3), nullable=False)
    employer_rate: Mapped[Decimal] = mapped_column(SANumeric(6, 3), nullable=False)
    wage_ceiling: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    employer_epf_rate: Mapped[Decimal | None] = mapped_column(SANumeric(6, 3), nullable=True)
    employer_eps_rate: Mapped[Decimal | None] = mapped_column(SANumeric(6, 3), nullable=True)
    edli_rate: Mapped[Decimal | None] = mapped_column(SANumeric(6, 3), nullable=True)
    admin_charge_rate: Mapped[Decimal | None] = mapped_column(SANumeric(6, 3), nullable=True)
    # ESI only: an employee whose average daily wage is at or below this pays no employee
    # share (the employer still pays its own).
    employee_exempt_daily_wage: Mapped[Decimal | None] = mapped_column(
        SANumeric(14, 2), nullable=True
    )
    # WP45: the first month of each contribution period (India's ESI: April and October).
    # Someone covered earlier in a period stays covered to its end. NULL: no periods.
    contribution_period_starts: Mapped[list[int] | None] = mapped_column(
        ARRAY(SmallInteger), nullable=True
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_on: Mapped[date] = mapped_column(Date, nullable=False)


class GratuityRule(TimeStampedBase):
    """RLS: No — government-defined, platform-managed, like `statutory_rates` (WP27).

    A country's end-of-service gratuity formula as figures, effective-dated: nothing under
    `min_service_years`; `tier1_days_per_year` days of basic wage for each of the first
    `tier1_years` years and `tier2_days_per_year` after; part years pro rata; a day's wage
    is the monthly basic over `days_per_month`; the total is capped at `cap_months` months
    of basic wage. Rows of one country never overlap."""

    __tablename__ = "gratuity_rules"
    __table_args__ = (
        ExcludeConstraint(
            ("country", "="),
            (
                text("daterange(effective_from, coalesce(effective_to, 'infinity'::date), '[]')"),
                "&&",
            ),
            name="ex_gratuity_rules_no_overlap",
            using="gist",
            where=text("deleted_at IS NULL"),
        ),
    )

    country: Mapped[str] = mapped_column(String(2), nullable=False)
    min_service_years: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    tier1_years: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    tier1_days_per_year: Mapped[Decimal] = mapped_column(SANumeric(6, 2), nullable=False)
    tier2_days_per_year: Mapped[Decimal] = mapped_column(SANumeric(6, 2), nullable=False)
    days_per_month: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    days_per_service_year: Mapped[Decimal] = mapped_column(SANumeric(6, 2), nullable=False)
    cap_months: Mapped[Decimal] = mapped_column(SANumeric(6, 2), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_on: Mapped[date] = mapped_column(Date, nullable=False)


class TaxSlab(TimeStampedBase):
    """RLS: No — government-defined, platform-managed (7.6), same
    reasoning as `PtSlab`. Bracketed by `financial_year` + `regime` rather
    than an effective_to range (Spec 7.6 names no effective_to column here)
    — a lookup resolves the financial year a payroll date falls in (April
    to March) and reads that year's brackets directly.
    """

    __tablename__ = "tax_slabs"
    __table_args__ = (
        Index("ix_tax_slabs_country_fy_regime", "country", "financial_year", "regime"),
    )

    country: Mapped[str] = mapped_column(String(2), nullable=False, default="IN")
    financial_year: Mapped[str] = mapped_column(String(9), nullable=False)  # e.g. "2026-2027"
    regime: Mapped[TaxRegime] = mapped_column(
        SAEnum(TaxRegime, name="tax_slab_regime"), nullable=False
    )
    min_income: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    max_income: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    rate_percent: Mapped[Decimal] = mapped_column(SANumeric(6, 3), nullable=False)
    cess_percent: Mapped[Decimal] = mapped_column(SANumeric(6, 3), nullable=False)
    # Standard deduction, 87A rebate and surcharge slabs — not one row per
    # bracket, so they ride along as JSON on every row of a given FY+regime
    # rather than a separate table this session doesn't need (WP-18 reads
    # them from here when it builds the actual TDS projection).
    surcharge_rules: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_on: Mapped[date] = mapped_column(Date, nullable=False)


class PayrollRunStatus(str, enum.Enum):
    draft = "draft"
    processing = "processing"
    pending_approval = "pending_approval"
    approved = "approved"
    paid = "paid"
    failed = "failed"


class PayrollRunType(str, enum.Enum):
    regular = "regular"
    off_cycle = "off_cycle"


class PayrollRun(TenantBase):
    """RLS: Yes (Spec 7.6)."""

    __tablename__ = "payroll_runs"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "idempotency_key", name="uq_payroll_runs_company_idempotency_key"
        ),
        Index(
            "uq_payroll_runs_company_month_year_regular",
            "company_id",
            "month",
            "year",
            postgresql_where=text("run_type = 'regular'"),
            unique=True,
        ),
    )

    month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[PayrollRunStatus] = mapped_column(
        SAEnum(PayrollRunStatus, name="payroll_run_status"),
        nullable=False,
        default=PayrollRunStatus.draft,
    )
    run_type: Mapped[PayrollRunType] = mapped_column(
        SAEnum(PayrollRunType, name="payroll_run_type"),
        nullable=False,
        default=PayrollRunType.regular,
    )
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    total_employees: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_gross: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    total_deductions: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    total_net: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    total_employer_cost: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)

    run_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # WP40: the day the run pays, from the company's pay-day settings when the run is made.
    pay_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Employees left out of this run: [{"employee_id": ..., "reason": ...}]
    skipped_json: Mapped[list[dict] | None] = mapped_column(JSONB, nullable=True)

    is_attendance_unlocked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    attendance_unlocked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attendance_unlocked_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    attendance_unlock_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    items: Mapped[list["PayrollItem"]] = relationship(
        "PayrollItem",
        back_populates="payroll_run",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PayrollItem(TenantBase):
    """RLS: Yes (Spec 7.6). Append-only payslip snapshot per employee per run."""

    __tablename__ = "payroll_items"
    __table_args__ = (
        UniqueConstraint("payroll_run_id", "employee_id", name="uq_payroll_items_run_employee"),
        CheckConstraint(
            "payslip_state IS NULL OR payslip_state IN ('released', 'held')",
            name="ck_payroll_items_payslip_state",
        ),
    )

    payroll_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("payroll_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    payroll_run: Mapped["PayrollRun"] = relationship("PayrollRun", back_populates="items")
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    ctc_snapshot: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    gross_salary: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    # WP40: the part of the gross that is taxable (components marked taxable and taxable
    # one-off lines). NULL on items made before WP40: the gross counts as taxable.
    taxable_gross: Mapped[Decimal | None] = mapped_column(SANumeric(14, 2), nullable=True)
    total_deductions: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    net_salary: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    employer_cost: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)

    earnings_json: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    deductions_json: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    employer_contributions_json: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)

    working_days: Mapped[Decimal] = mapped_column(SANumeric(5, 1), nullable=False)
    present_days: Mapped[Decimal] = mapped_column(SANumeric(5, 1), nullable=False)
    absent_days: Mapped[Decimal] = mapped_column(
        SANumeric(5, 1), nullable=False, default=Decimal("0.0")
    )
    half_days: Mapped[Decimal] = mapped_column(
        SANumeric(5, 1), nullable=False, default=Decimal("0.0")
    )
    paid_leave_days: Mapped[Decimal] = mapped_column(
        SANumeric(5, 1), nullable=False, default=Decimal("0.0")
    )
    lop_days: Mapped[Decimal] = mapped_column(
        SANumeric(5, 1), nullable=False, default=Decimal("0.0")
    )
    reimbursement_amount: Mapped[Decimal] = mapped_column(
        SANumeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    # 8.4: held salary: left out of the payment file and not payable until released.
    on_hold: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # The salary rows this month was paid at: [{salary_id, from_date, to_date, days, ctc}].
    # More than one when a raise started mid-month (paid by days at the old and new CTC).
    salary_segments_json: Mapped[list[dict] | None] = mapped_column(JSONB, nullable=True)

    payment_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending", default="pending"
    )
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    bank_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Package 9 Part C (P53): None follows the company's `payslip_release` setting;
    # "released" shows it on the employee's My Payslips, "held" hides it again.
    payslip_state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    payslip_released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    payslip_released_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    payslip_emailed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Package 19 (S58): the payslip template as it was when the run was approved (name,
    # version, layout, every option, issued_at). A payslip drawn later is drawn from this,
    # so a template changed after issue never alters a payslip already issued. Null on a
    # payslip issued before package 19: it keeps using the company's current template.
    issued_template: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class EmployeeBankAccount(TenantBase):
    """RLS: Yes. An employee's bank details (5.8). One ACTIVE row per employee; a change adds a
    new row and deactivates the old one, which stays as history. The number is an AES-256-GCM
    blob (app/core/encryption.py) with its last four digits beside it."""

    __tablename__ = "employee_bank_accounts"
    __table_args__ = (
        Index(
            "uq_employee_bank_accounts_one_active",
            "employee_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    account_holder: Mapped[str] = mapped_column(String(100), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(100), nullable=False)
    account_number_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    account_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    #: None for a country whose accounts are identified by IBAN alone (WP27).
    ifsc_code: Mapped[str | None] = mapped_column(String(11), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )


class PayrollRunPayment(TenantBase):
    """RLS: Yes. One payment line per employee of an approved run, written in the same save as
    the approval (5.8). A later change of bank details never alters it. An employee who is left
    out has no bank fields and an `excluded_reason`."""

    __tablename__ = "payroll_run_payments"
    __table_args__ = (
        UniqueConstraint(
            "payroll_run_id", "employee_id", name="uq_payroll_run_payments_run_employee"
        ),
    )

    payroll_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    employee_code: Mapped[str] = mapped_column(String(30), nullable=False)
    amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    account_holder: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    account_number_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    account_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    ifsc_code: Mapped[str | None] = mapped_column(String(11), nullable=True)
    excluded_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # Package 9 B: the payment batch this line is paid in; a line is in at most one.
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("payroll_payment_batches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )


class PayrollPaymentBatch(TenantBase):
    """RLS: Yes. Package 9 B (P50-P52): a group of an approved run's payment lines paid from
    the company's payout account in one go. The account is copied in when the batch is made
    (bank name, last four digits, IFSC), never the full number. Marking it paid is final: it
    closes the run's unlock window under `until_paid` (D1)."""

    __tablename__ = "payroll_payment_batches"
    __table_args__ = (
        CheckConstraint("status IN ('not_paid', 'paid')", name="ck_payroll_payment_batches_status"),
    )

    payroll_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("payroll_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_bank_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    account_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    account_ifsc: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="not_paid")
    total_amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    marked_paid_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    marked_paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReimbursementType(str, enum.Enum):
    travel = "travel"
    food = "food"
    medical = "medical"
    telephone = "telephone"
    other = "other"


class ReimbursementStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    paid = "paid"
    # The claimant took the claim back while it was still pending (5.6).
    withdrawn = "withdrawn"


class Reimbursement(TenantBase):
    """RLS: Yes (Spec 7.6)."""

    __tablename__ = "reimbursements"
    __table_args__ = (
        # One receipt backs one open claim; a rejected or withdrawn claim frees its receipt.
        Index(
            "uq_reimbursements_open_receipt",
            "company_id",
            "file_object_id",
            unique=True,
            postgresql_where=text(
                "file_object_id IS NOT NULL AND status IN ('pending', 'approved', 'paid')"
            ),
        ),
        # The same employee cannot have two open claims for the same date, type and amount.
        Index(
            "uq_reimbursements_open_claim",
            "company_id",
            "employee_id",
            "expense_date",
            "type",
            "amount",
            unique=True,
            postgresql_where=text("status IN ('pending', 'approved', 'paid')"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    type: Mapped[ReimbursementType] = mapped_column(
        SAEnum(ReimbursementType, name="reimbursement_type"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # The receipt. Nullable only for claims that pre-date the receipt rule; the service
    # requires one for every new claim.
    file_object_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("file_objects.id", ondelete="RESTRICT"), nullable=True
    )
    status: Mapped[ReimbursementStatus] = mapped_column(
        SAEnum(ReimbursementStatus, name="reimbursement_status"),
        nullable=False,
        default=ReimbursementStatus.pending,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    added_to_payroll_run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_runs.id"), nullable=True
    )


class PayrollAdjustment(TenantBase):
    """RLS: Yes. A one-off line for one employee's pay in one month (phase 8, package 8.3):
    an earning (bonus, arrears, leave encashment, other) or a deduction (recovery, other).
    ``pending`` until a run takes it in (``included``, with the run); deleting that run
    puts it back to pending. Leave encashment rows are made by the run itself from
    year-end encashed leave days (``leave_balance_id``, ``days``)."""

    __tablename__ = "payroll_adjustments"
    __table_args__ = (
        CheckConstraint("kind IN ('earning', 'deduction')", name="ck_payroll_adjustments_kind"),
        CheckConstraint(
            "status IN ('pending', 'included', 'dismissed')", name="ck_payroll_adjustments_status"
        ),
        CheckConstraint("amount > 0", name="ck_payroll_adjustments_amount_positive"),
        Index("ix_payroll_adjustments_company_month", "company_id", "month"),
        Index("ix_payroll_adjustments_employee", "employee_id"),
        Index("ix_payroll_adjustments_bonus", "bonus_id"),
        Index("ix_payroll_adjustments_recovery", "recovery_id"),
        Index("ix_payroll_adjustments_lop_reversal", "lop_reversal_id"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    month: Mapped[date] = mapped_column(Date, nullable=False)  # first day of the month
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    taxable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    payroll_run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_runs.id", ondelete="SET NULL"), nullable=True
    )
    leave_balance_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("leave_balances.id"), nullable=True
    )
    days: Mapped[Decimal | None] = mapped_column(SANumeric(5, 1), nullable=True)
    # 8.7 / 8.8: lines the system works out itself. `auto_source` is lop_correction or
    # overtime; a correction keeps the paid item it corrects and the change in loss-of-pay
    # days. HR may overwrite the amount (`amount_overridden`) or dismiss the line
    # (status `dismissed`), and a dismissed line is never made again.
    auto_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_item_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_items.id", ondelete="SET NULL"), nullable=True
    )
    lop_delta: Mapped[Decimal | None] = mapped_column(SANumeric(5, 1), nullable=True)
    amount_overridden: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Package 8b (L48): the plan this line pays out. A plan holds the schedule; the money
    # in a month's pay is always this row.
    bonus_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "payroll_bonuses.id", ondelete="SET NULL", name="fk_payroll_adjustments_bonus_id"
        ),
        nullable=True,
    )
    recovery_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "payroll_deduction_recoveries.id",
            ondelete="SET NULL",
            name="fk_payroll_adjustments_recovery_id",
        ),
        nullable=True,
    )
    # Package 25 (finding 3): the LOP reversal this arrears line pays back.
    lop_reversal_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "payroll_lop_reversals.id",
            ondelete="SET NULL",
            name="fk_payroll_adjustments_lop_reversal_id",
        ),
        nullable=True,
    )


class PayrollHold(TenantBase):
    """RLS: Yes. One employee's salary held for one month (phase 8, package 8.4). The item
    is still calculated but left out of the payment file, and cannot be marked paid, until
    the hold is released."""

    __tablename__ = "payroll_holds"
    __table_args__ = (
        Index(
            "uq_payroll_holds_employee_month",
            "employee_id",
            "month",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_payroll_holds_company_month", "company_id", "month"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    month: Mapped[date] = mapped_column(Date, nullable=False)  # first day of the month
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class EmployeeStatutoryOverride(TenantBase):
    """RLS: Yes. Where one employee's statutory treatment differs from the company's
    (phase 8, package 8.5): PF, ESI and professional tax switched on or off for them, and
    their income-tax regime. NULL follows the company. Applies to runs made after it is
    set; items already made never change."""

    __tablename__ = "employee_statutory_overrides"
    __table_args__ = (
        Index(
            "uq_employee_statutory_overrides_employee",
            "employee_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(
            "tax_regime IS NULL OR tax_regime IN ('old', 'new')",
            name="ck_employee_statutory_overrides_regime",
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    pf_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    esi_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pt_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    tax_regime: Mapped[str | None] = mapped_column(String(10), nullable=True)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)


class OvertimePolicy(TenantBase):
    """RLS: Yes. A named overtime rule set (phase 8, package 8.8; ws_phase8_answers.md 2):
    `multiplier` times the hourly rate of `wage_base` (basic / basic_da /
    basic_da_retaining / gross), for the employees of `group_id`. A policy without a group
    is the company default (one at most). An employee gets the active policy with the
    lowest `priority` whose group they are in, else the company default, else no
    overtime pay; never a sum of two."""

    __tablename__ = "overtime_policies"
    __table_args__ = (
        CheckConstraint(
            "wage_base IN ('basic', 'basic_da', 'basic_da_retaining', 'gross')",
            name="ck_overtime_policies_wage_base",
        ),
        CheckConstraint("multiplier IN (1.0, 1.5, 2.0)", name="ck_overtime_policies_multiplier"),
        Index(
            "uq_overtime_policies_company_default",
            "company_id",
            unique=True,
            postgresql_where=text("group_id IS NULL AND deleted_at IS NULL"),
        ),
        Index(
            "uq_overtime_policies_company_lower_name",
            "company_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    multiplier: Mapped[Decimal] = mapped_column(SANumeric(3, 1), nullable=False)
    wage_base: Mapped[str] = mapped_column(String(30), nullable=False)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_groups.id"), nullable=True
    )
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class RaiseStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class SalaryRevisionProposal(TenantBase):
    """RLS: Yes. A proposed raise (phase 9, package 9.1): the employee's salary in force
    (`base_salary_id`, `current_ctc`) goes up by `increment_percent` to `proposed_ctc` from
    `effective_from`. It goes through the approval engine (form `salary_revision`); when
    approved it becomes a salary revision (`salary_id`) through the normal salary
    assignment, with the same structure. `summary_id` links the appraisal it came from."""

    __tablename__ = "salary_revision_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_salary_revision_proposals_status",
        ),
        CheckConstraint("proposed_ctc > current_ctc", name="ck_salary_revision_proposals_raise"),
        Index("ix_salary_revision_proposals_employee", "company_id", "employee_id"),
        Index(
            "uq_salary_revision_proposals_one_pending",
            "company_id",
            "employee_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    base_salary_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_salaries.id"), nullable=False
    )
    summary_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("performance_summaries.id"), nullable=True
    )
    current_ctc: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    increment_percent: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    proposed_ctc: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    proposed_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    salary_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_salaries.id"), nullable=True
    )


class DocumentTemplate(TenantBase):
    """RLS: Yes. A company's look for one layout of one payroll document kind (payslip,
    final settlement payslip, salary certificate, revision letter, bonus letter), from
    ``app/core/document_layouts.py``. ``options`` holds only what the catalogue lists;
    no row means the catalogue defaults apply. At most one layout per kind is the
    company's default; with none marked, the catalogue's first layout is."""

    __tablename__ = "document_templates"
    __table_args__ = (
        UniqueConstraint("company_id", "kind", "layout", name="uq_document_templates_kind_layout"),
        Index(
            "uq_document_templates_one_default",
            "company_id",
            "kind",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    layout: Mapped[str] = mapped_column(String(30), nullable=False)
    options: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Package 19 (S57): the company's name for this template (null: the layout's label)
    # and a version that goes up on every save or reset, recorded on each issued payslip.
    name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )


class EmployeeStatutoryIds(TenantBase):
    """RLS: Yes. WP44: an employee's statutory numbers (India: UAN, PF member ID, ESI IP
    number). One row per employee; which numbers exist and their format come from the
    country's payroll pack. A number belongs to one employee of a company."""

    __tablename__ = "employee_statutory_ids"
    __table_args__ = (
        UniqueConstraint("company_id", "employee_id", name="uq_employee_statutory_ids_employee"),
        Index(
            "uq_employee_statutory_ids_uan",
            "company_id",
            "uan",
            unique=True,
            postgresql_where=text("uan IS NOT NULL"),
        ),
        Index(
            "uq_employee_statutory_ids_pf_member_id",
            "company_id",
            "pf_member_id",
            unique=True,
            postgresql_where=text("pf_member_id IS NOT NULL"),
        ),
        Index(
            "uq_employee_statutory_ids_esi_ip_number",
            "company_id",
            "esi_ip_number",
            unique=True,
            postgresql_where=text("esi_ip_number IS NOT NULL"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    uan: Mapped[str | None] = mapped_column(String(30), nullable=True)
    pf_member_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    esi_ip_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class EmployeePfSettings(TenantBase):
    """RLS: Yes. WP45: an employee's own provident-fund settings, set by HR: excluded from
    PF, and their own wage rule ("actual" or "restricted"; NULL follows the company)."""

    __tablename__ = "employee_pf_settings"
    __table_args__ = (
        UniqueConstraint("company_id", "employee_id", name="uq_employee_pf_settings_employee"),
        CheckConstraint(
            "pf_wage_rule IS NULL OR pf_wage_rule IN ('actual', 'restricted')",
            name="ck_employee_pf_settings_wage_rule",
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    pf_exempt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    pf_wage_rule: Mapped[str | None] = mapped_column(String(20), nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class PayrollRunValidation(TenantBase):
    """RLS: Yes. Package 5: the payroll run validation log. One row per finding of the
    run gate for a pay period, every finding at once, each a sentence that names the
    employee and what it blocks. An overridable error can be overridden (who, when, why)
    and stays in the log marked overridden. ``run_id`` is filled in when the run for the
    period is created (BLOCKERS B2: keyed by period until the run wizard is confirmed)."""

    __tablename__ = "payroll_run_validations"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "period_year",
            "period_month",
            "run_type",
            "fingerprint",
            name="uq_payroll_run_validations_finding",
        ),
        CheckConstraint(
            "severity IN ('error', 'warning')", name="ck_payroll_run_validations_severity"
        ),
        CheckConstraint(
            "run_type IN ('regular', 'off_cycle')", name="ck_payroll_run_validations_run_type"
        ),
        Index(
            "ix_payroll_run_validations_period",
            "company_id",
            "period_year",
            "period_month",
        ),
    )

    period_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    run_type: Mapped[str] = mapped_column(String(20), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=True
    )
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(200), nullable=False)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    is_overridable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    overridden_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    overridden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PayrollLopSummary(TenantBase):
    """RLS: Yes. Package 8: one row per employee per period for LOP summary and adjustment."""

    __tablename__ = "payroll_lop_summaries"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "period_year",
            "period_month",
            "employee_id",
            name="uq_payroll_lop_summaries_period_emp",
        ),
        CheckConstraint("final_lop_days >= 0", name="ck_payroll_lop_summaries_final_nonneg"),
    )

    period_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    actual_lop_days: Mapped[Decimal] = mapped_column(
        SANumeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    lop_adjustment_days: Mapped[Decimal | None] = mapped_column(SANumeric(8, 2), nullable=True)
    final_lop_days: Mapped[Decimal] = mapped_column(
        SANumeric(8, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class PayrollLopReversal(TenantBase):
    """RLS: Yes. Package 8: LOP reversal against a finalized prior period, paid forward."""

    __tablename__ = "payroll_lop_reversals"
    __table_args__ = (
        CheckConstraint("reversed_days > 0", name="ck_payroll_lop_reversals_positive"),
    )

    period_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    source_period_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    source_period_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    reversed_days: Mapped[Decimal] = mapped_column(SANumeric(8, 2), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class PayrollBonus(TenantBase):
    """RLS: Yes. Package 8: bonus payouts, partial pay, and carry-forward."""

    __tablename__ = "payroll_bonuses"
    __table_args__ = (
        CheckConstraint(
            "pay_action IN ('pay', 'hold', 'void', 'paid_outside', 'partially_paid')",
            name="ck_payroll_bonuses_pay_action",
        ),
        CheckConstraint(
            "status IN ('pending', 'paid', 'held', 'voided', 'paid_outside', 'carried_forward')",
            name="ck_payroll_bonuses_status",
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    payout_date: Mapped[date] = mapped_column(Date, nullable=False)
    bonus_type: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    pay_action: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pay", server_default=text("'pay'")
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    paid_amount: Mapped[Decimal] = mapped_column(
        SANumeric(14, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    carried_forward_amount: Mapped[Decimal] = mapped_column(
        SANumeric(14, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", server_default=text("'pending'")
    )
    source_bonus_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_bonuses.id", ondelete="SET NULL"), nullable=True
    )


class PayrollDeductionRecovery(TenantBase):
    """RLS: Yes. Package 8: deduction recovery schedule with net-pay floor enforcement."""

    __tablename__ = "payroll_deduction_recoveries"
    __table_args__ = (
        CheckConstraint("total_amount > 0", name="ck_payroll_deduction_recoveries_total_pos"),
        CheckConstraint(
            "outstanding >= 0", name="ck_payroll_deduction_recoveries_outstanding_nonneg"
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    origin_type: Mapped[str] = mapped_column(String(50), nullable=False)
    origin_id: Mapped[str] = mapped_column(String(100), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    recovered_to_date: Mapped[Decimal] = mapped_column(
        SANumeric(14, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    outstanding: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    instalment_amount: Mapped[Decimal] = mapped_column(SANumeric(14, 2), nullable=False)
    instalment_count: Mapped[int] = mapped_column(Integer, nullable=False)
    remainder_action: Mapped[str] = mapped_column(
        String(30), nullable=False, default="carry_forward", server_default=text("'carry_forward'")
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    floor_adjusted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class PayrollRunUnlock(TenantBase):
    """RLS: Yes. Package 8: audit record and approval state for unlocking a finalized run."""

    __tablename__ = "payroll_run_unlocks"
    __table_args__ = (
        CheckConstraint("length(trim(reason)) > 0", name="ck_payroll_run_unlocks_reason_nonempty"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False
    )
    unlocked_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="approved", server_default=text("'approved'")
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unlocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PayrollRunStep(TenantBase):
    """RLS: Yes. Package 8: six-step pay run completion state."""

    __tablename__ = "payroll_run_steps"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "run_id",
            "step_key",
            name="uq_payroll_run_steps_run_step",
        ),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False
    )
    step_key: Mapped[str] = mapped_column(String(50), nullable=False)
    completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    completed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
