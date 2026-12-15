"""Spec 11.1, 11.6, 11.7 - The Payslip Calculation Engine.

Pure function. No database. No ORM objects. No routes.
All money is Decimal with explicit ROUND_HALF_UP quantization to 2 places.
"""

from calendar import monthrange
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from app.core.exceptions import ConflictError
from app.core.payroll_packs import FIXED_LINE_CODES, months_left_in_fiscal_year, pack_for

#: The line codes the engine writes for the schemes that are not worked out from a rate row.
#: Reports ask `statutory_deduction_codes` / `TAX_LINE_CODE`, never a list of their own (WP35).
PT_LINE_CODE = "PT"
LWF_LINE_CODE = "LWF"
TAX_LINE_CODE = "TDS"


def contribution_codes(scheme_key: str) -> tuple[str, str]:
    """The employee and employer line codes of a rate-row scheme (key "abc" -> ABC_EE, ABC_ER)."""
    code = scheme_key.upper()
    return f"{code}_EE", f"{code}_ER"


def statutory_deduction_codes(country: str | None) -> frozenset[str]:
    """Work prompt 35: the codes of the employee statutory deduction lines this engine can
    write for the country (income tax excluded: `TAX_LINE_CODE`). Read from the pack."""
    pack = pack_for(country)
    if pack is None:
        return frozenset()
    codes = {contribution_codes(k)[0] for k in (*pack.rated_schemes, *pack.contributions)}
    codes |= {code for scheme, code in FIXED_LINE_CODES.items() if pack.offers(scheme)}
    return frozenset(codes)


TWO_PLACES = Decimal("0.01")
WHOLE_UNIT = Decimal("1")

#: WP40: how a component's amount is rounded (salary_components.rounding).
ROUNDING_CENT = "cent"  # two places, half up
ROUNDING_UNIT_NEAREST = "unit_nearest"  # whole unit, half up
ROUNDING_UNIT_UP = "unit_up"  # whole unit, always up
ROUNDING_CHOICES = (ROUNDING_CENT, ROUNDING_UNIT_NEAREST, ROUNDING_UNIT_UP)


class MissingRateError(ConflictError):
    """A figure the payslip needs (a PF or ESI rate row, an income-tax slab, its rebate,
    standard deduction or cess) is not on file. The engine never falls back to a literal: the
    run stops with this message instead (5.2)."""


def _round(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def round_component(value: Decimal, rounding: str) -> Decimal:
    """A component amount rounded the way the company set it on the component (WP40).
    Whole-unit modes still return two places (e.g. 1235.00)."""
    if rounding == ROUNDING_UNIT_NEAREST:
        return value.quantize(WHOLE_UNIT, rounding=ROUND_HALF_UP).quantize(TWO_PLACES)
    if rounding == ROUNDING_UNIT_UP:
        return value.quantize(WHOLE_UNIT, rounding=ROUND_CEILING).quantize(TWO_PLACES)
    return _round(value)


def _rule_amount(rules: dict, key: str, regime: str, financial_year: str | None) -> Decimal:
    value = rules.get(key)
    if value is None:
        raise MissingRateError(
            f"The income-tax slabs for the {regime} regime, financial year {financial_year}, "
            f"have no '{key}' figure on file."
        )
    return Decimal(str(value))


@dataclass(frozen=True)
class ComponentSpec:
    code: str
    name: str
    type: str  # "earning", "deduction", "employer_contribution"
    calculation_type: str  # "percentage", "fixed", "balance", "statutory"
    value: Decimal | None = None
    percentage_of: str | None = None  # "ctc", "basic"
    is_taxable: bool = True
    is_statutory: bool = False
    display_order: int = 0
    # WP40: the component's own settings (salary_components columns of the same names).
    in_pf_wage: bool = False
    in_esi_wage: bool = True
    is_prorated: bool = True
    rounding: str = ROUNDING_CENT
    hide_when_zero: bool = False
    payslip_name: str | None = None
    # WP45: counted towards the PF wage only while that wage is under the ceiling, and only
    # up to the ceiling (never with `in_pf_wage`).
    pf_below_ceiling_only: bool = False


@dataclass(frozen=True)
class StatutoryConfigSpec:
    """A company's switches and choices. Rates and ceilings are not here: they come from the
    effective-dated platform rows (`PfRateSpec`, `EsiRateSpec`, the slabs) of the payroll month.

    Work prompt 33: every switch defaults OFF and there is no default tax regime. What a
    company starts with comes from its country's pack (`switch_defaults`), never from here.
    `pf_enabled` / `esi_enabled` switch the engine's provident-fund and state-insurance
    calculations, whichever scheme of the country they price."""

    pf_enabled: bool = False
    pf_restrict_to_ceiling: bool = True
    # WP45: with unpaid days, the restricted ceiling shrinks by the paid-days ratio.
    pf_prorate_ceiling: bool = False
    # WP45: the employer's EDLI is paid out of the CTC, as an employer line.
    pf_edli_in_ctc: bool = False
    esi_enabled: bool = False
    pt_enabled: bool = False
    pt_state: str | None = None
    lwf_enabled: bool = False
    lwf_employee_amount: Decimal | None = None
    lwf_months: tuple[int, ...] = ()
    tds_enabled: bool = False
    default_tax_regime: str | None = None


@dataclass(frozen=True)
class PfRateSpec:
    """The provident-fund-shaped scheme's row in force on the first day of the payroll month
    (India: EPF). `code` is the scheme's key upper-cased (lines `{code}_EE` / `{code}_ER`),
    `line_label` the short name on those lines; both come from the country's pack.
    `employer_share_in_ctc`: the employer share is paid out of the CTC (the pack's CTC
    convention), so the balancing component is the CTC less that share."""

    employee_rate: Decimal
    employer_rate: Decimal
    wage_ceiling: Decimal
    code: str = field(kw_only=True)
    line_label: str = field(kw_only=True)
    employer_share_in_ctc: bool = field(default=False, kw_only=True)
    #: WP45: the row's EDLI percentage (of the PF wage capped at the ceiling), or None.
    edli_rate: Decimal | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class EsiRateSpec:
    """The state-insurance-shaped scheme's row in force on the first day of the payroll month
    (India: ESI). An employee whose average daily wage is at or below
    `employee_exempt_daily_wage` pays no employee share (the employer still pays its own).
    `code` and `line_label` as for `PfRateSpec`."""

    employee_rate: Decimal
    employer_rate: Decimal
    wage_ceiling: Decimal
    employee_exempt_daily_wage: Decimal | None = None
    code: str = field(kw_only=True)
    line_label: str = field(kw_only=True)


@dataclass(frozen=True)
class ContributionSpec:
    """Work prompt 32: one percentage scheme that applies to this employee this month (the
    service has already decided the country offers it, the company switched it on and it
    covers the employee). Rates and ceiling are the scheme's row in force on the first day
    of the month. Lines are `{code}_EE` (a deduction) and `{code}_ER` (employer)."""

    code: str
    label: str
    employee_rate: Decimal
    employer_rate: Decimal
    wage_ceiling: Decimal
    wage_base: str  # "basic" or "gross"
    #: Work prompt 33: the employer share is paid out of the CTC (only a basic-based scheme
    #: can be: a gross-based one would depend on the balance it is taken from).
    employer_share_in_ctc: bool = False


def esi_average_daily_wage(earned_gross: Decimal, days_in_month: Decimal) -> Decimal:
    """The average daily wage used for the ESI employee-share exemption.

    ASSUMPTION: esic.gov.in/contribution does not define how the average daily wage is
    computed. It is taken here as the ESI-liable earned gross of the payroll month divided by
    the calendar days of that month. This one function is the only place the formula lives;
    confirm it against the ESI (Central) Rules, 1950 and change it here if it differs.
    Not rounded: the comparison with the limit must not be moved by rounding.
    """
    return earned_gross / days_in_month


@dataclass(frozen=True)
class SalarySegment:
    """The days of a payroll month paid at one salary row (a raise that starts mid-month
    splits the month). `days` is the calendar days of the row inside the month; `lop_days` the
    loss-of-pay days that fall inside it."""

    salary_id: str
    from_date: date
    to_date: date
    days: int
    ctc_annual: Decimal
    components: Sequence[ComponentSpec]
    lop_days: Decimal


@dataclass(frozen=True)
class PTSlabSpec:
    state: str
    income_min: Decimal
    income_max: Decimal | None
    monthly_amount: Decimal
    special_month: int | None = None
    special_month_amount: Decimal | None = None
    #: Work prompt 33: how the state charges a leaver in their last month, from the slab
    #: row. "days_worked": the month's amount x days up to the last working day / days of
    #: the month. None: the full month's amount.
    leaver_rule: str | None = None


LEAVER_DAYS_WORKED = "days_worked"


@dataclass(frozen=True)
class TaxSlabSpec:
    country: str
    financial_year: str
    regime: str  # "new", "old"
    min_income: Decimal
    max_income: Decimal | None
    rate_percent: Decimal
    cess_percent: Decimal
    surcharge_rules: dict | None = None


@dataclass(frozen=True)
class PayslipInput:
    ctc_annual: Decimal
    components: Sequence[ComponentSpec]
    statutory: StatutoryConfigSpec
    pt_slabs: Sequence[PTSlabSpec]
    tax_slabs: Sequence[TaxSlabSpec]
    month: int  # 1-12
    year: int
    # The income-tax year's key (e.g. "2026-2027"), or None where the country has no
    # income tax; only used in messages.
    financial_year: str | None
    working_days: Decimal
    present_days: Decimal
    paid_leave_days: Decimal
    lop_days: Decimal
    tds_paid_ytd: Decimal = Decimal("0")
    gross_earned_ytd: Decimal = Decimal("0.00")
    reimbursement_amount: Decimal = Decimal("0")
    pf_rate: PfRateSpec | None = None
    esi_rate: EsiRateSpec | None = None
    # Last working day of a leaver; only a date inside the payroll month changes anything
    # (professional tax is paid for the days worked).
    last_working_date: date | None = None
    # Salary rows of the month, oldest first. When given, `ctc_annual` and `components` are the
    # salary at the month end (the last segment) and `lop_days` is the month's total.
    segments: Sequence[SalarySegment] | None = None
    # Phase 8 (8.3): one-off lines of the month (bonus, arrears, leave encashment,
    # recoveries). Earnings are paid after PF, ESI and professional tax (they are not part
    # of those wages) and enter the tax projection once; deductions come off last.
    one_off_earnings: Sequence["OneOffLine"] = ()
    one_off_deductions: Sequence["OneOffLine"] = ()
    # Work prompt 32: the country's percentage schemes that apply to this employee.
    contributions: Sequence[ContributionSpec] = ()
    # Work prompt 33: the first month of the country's income-tax year (from its pack).
    # None: the country has no fiscal year for tax purposes; income tax cannot be on.
    fiscal_year_start_month: int | None = None
    # WP45: the employee's own PF settings: excluded from PF, and their own wage rule
    # (True: capped at the ceiling; False: the actual wage; None: the company's rule).
    pf_exempt: bool = False
    pf_restrict_override: bool | None = None
    # WP45: covered by state insurance earlier in the current contribution period, so it
    # continues to the period's end even over the ceiling.
    esi_continuing: bool = False


@dataclass(frozen=True)
class OneOffLine:
    code: str
    name: str
    amount: Decimal
    taxable: bool = True


@dataclass(frozen=True)
class LineItem:
    code: str
    name: str
    amount: Decimal
    note: str | None = None


@dataclass(frozen=True)
class PayslipOutput:
    earnings: list[LineItem]
    deductions: list[LineItem]
    employer_contributions: list[LineItem]
    gross_salary: Decimal
    total_deductions: Decimal
    net_salary: Decimal
    employer_cost: Decimal
    #: WP40: the earned amounts of the taxable components plus the taxable one-off lines.
    taxable_gross: Decimal = Decimal("0.00")


BASIC_CODE = "BASIC"


@dataclass(frozen=True)
class _SegmentAmounts:
    full_gross: Decimal  # a full month at this salary
    earned: dict[str, Decimal]  # per component: this segment's share of the month, after LOP
    specs: list[ComponentSpec]  # the earning components, in display order
    full: dict[str, Decimal]  # per component: a full month at this salary


def _is_basic(c: ComponentSpec) -> bool:
    return c.code.upper() in ("BASIC", "BASIC_PAY", "BASIC_SALARY") or "BASIC" in c.name.upper()


def pf_base_wage(
    amounts: dict[str, Decimal], specs: Sequence[ComponentSpec], ceiling: Decimal
) -> Decimal | None:
    """WP45: the PF wage before any cap: `pf_wage_of`, topped up by the components counted
    only below the ceiling, up to the ceiling and never past it."""
    base = pf_wage_of(amounts, specs)
    top_up = sum(
        (
            amounts.get(c.code, Decimal("0"))
            for c in specs
            if c.type == "earning" and c.pf_below_ceiling_only
        ),
        Decimal("0.00"),
    )
    if top_up > 0 and (base or Decimal("0")) < ceiling:
        base = min((base or Decimal("0.00")) + top_up, ceiling)
    return base


def pf_capped_wage(base: Decimal, ceiling: Decimal, restrict: bool) -> Decimal:
    return min(base, ceiling) if restrict else base


def pf_wage_of(amounts: dict[str, Decimal], specs: Sequence[ComponentSpec]) -> Decimal | None:
    """WP40: the provident-fund wage out of per-component amounts: the components marked
    `in_pf_wage`; with none marked, the basic (None when there is no basic either)."""
    marked = [c for c in specs if c.type == "earning" and c.in_pf_wage]
    if marked:
        return sum((amounts.get(c.code, Decimal("0")) for c in marked), Decimal("0.00"))
    if BASIC_CODE in amounts:
        return amounts[BASIC_CODE]
    for c in specs:
        if c.type == "earning" and _is_basic(c) and c.code in amounts:
            return amounts[c.code]
    return None


def _segment_amounts(
    ctc_annual: Decimal,
    components: Sequence[ComponentSpec],
    pf: PfRateSpec | None,
    statutory: StatutoryConfigSpec,
    working_days: Decimal,
    segment_days: Decimal,
    lop_days: Decimal,
    contributions: Sequence[ContributionSpec] = (),
    *,
    pf_exempt: bool = False,
    pf_restrict: bool | None = None,
) -> _SegmentAmounts:
    """One salary's earnings for its days of the month: the full-month amounts of every
    component, scaled by (segment days - loss-of-pay days) / days of the month, each line rounded
    half up, the rounding residual put on the balance line (or the largest line). With one
    segment covering the whole month this is exactly the whole-month calculation."""
    monthly_ctc = _round(ctc_annual / Decimal("12"))

    # 1. Full-month earnings calculation
    earning_specs = [c for c in components if c.type == "earning"]
    earning_specs_sorted = sorted(earning_specs, key=lambda c: c.display_order)

    full_earnings: dict[str, Decimal] = {}
    basic_full: Decimal | None = None

    # First pass: Percentage of CTC and Fixed components
    for c in earning_specs_sorted:
        if c.calculation_type == "percentage" and c.percentage_of == "ctc":
            assert c.value is not None
            val = round_component(monthly_ctc * c.value / Decimal("100"), c.rounding)
            full_earnings[c.code] = val
            if _is_basic(c):
                basic_full = val
        elif c.calculation_type == "fixed":
            assert c.value is not None
            full_earnings[c.code] = round_component(c.value, c.rounding)
            if _is_basic(c):
                basic_full = full_earnings[c.code]

    # Second pass: Percentage of BASIC components
    for c in earning_specs_sorted:
        if c.calculation_type == "percentage" and c.percentage_of == "basic":
            assert c.value is not None
            base = basic_full if basic_full is not None else Decimal("0")
            full_earnings[c.code] = round_component(base * c.value / Decimal("100"), c.rounding)

    # The employer shares the country's CTC convention puts inside the CTC (work prompt 33;
    # India: the employer's PF), for a full month, taken out of the balance component.
    employer_in_ctc = Decimal("0")
    restrict = statutory.pf_restrict_to_ceiling if pf_restrict is None else pf_restrict
    pf_full = (
        pf_base_wage(full_earnings, earning_specs_sorted, pf.wage_ceiling)
        if pf is not None
        else None
    )
    if pf is not None and statutory.pf_enabled and not pf_exempt and pf_full and pf_full > 0:
        if pf.employer_share_in_ctc:
            pf_wage = pf_capped_wage(pf_full, pf.wage_ceiling, restrict)
            employer_in_ctc += _round(pf_wage * pf.employer_rate / Decimal("100"))
        if statutory.pf_edli_in_ctc and pf.edli_rate is not None:
            # WP45: EDLI is always on the wage capped at the ceiling.
            edli_wage = min(pf_full, pf.wage_ceiling)
            employer_in_ctc += _round(edli_wage * pf.edli_rate / Decimal("100"))
    for scheme in contributions:
        if scheme.employer_share_in_ctc and scheme.wage_base == "basic" and basic_full:
            wage = min(basic_full, scheme.wage_ceiling)
            employer_in_ctc += _round(wage * scheme.employer_rate / Decimal("100"))

    # Third pass: Balance component
    balance_spec = next((c for c in earning_specs_sorted if c.calculation_type == "balance"), None)
    if balance_spec is not None:
        non_balance_sum = sum(full_earnings.values(), Decimal("0"))
        full_earnings[balance_spec.code] = _round(monthly_ctc - (non_balance_sum + employer_in_ctc))

    full_gross = sum(full_earnings.values(), Decimal("0"))

    # 2. Apply the segment's days and Loss of Pay (LOP) and allocate rounding residual.
    # WP40: a component that is not prorated is paid in full (its share of the month for a
    # salary that covers part of it) whenever the segment has a paid day; the rest are cut by
    # the paid-days ratio, and their rounding residual goes on the balance line, or on the
    # largest prorated line rounded to the cent.
    paid_days = segment_days - lop_days
    if working_days <= 0 or paid_days <= 0:
        earned_earnings = {code: Decimal("0.00") for code in full_earnings}
    else:
        ratio = paid_days / working_days
        share = min(Decimal("1"), segment_days / working_days)
        prorated = [
            c for c in earning_specs_sorted if c.is_prorated or c.calculation_type == "balance"
        ]
        prorated_full = sum((full_earnings.get(c.code, Decimal("0")) for c in prorated), Decimal(0))
        target_prorated = _round(prorated_full * ratio)

        earned_earnings = {}
        for c in earning_specs_sorted:
            if c.calculation_type == "balance":
                continue
            factor = ratio if c.is_prorated else share
            earned_earnings[c.code] = round_component(
                full_earnings.get(c.code, Decimal("0")) * factor, c.rounding
            )

        prorated_earned = sum(
            (earned_earnings[c.code] for c in prorated if c.calculation_type != "balance"),
            Decimal("0"),
        )
        if balance_spec is not None:
            earned_earnings[balance_spec.code] = _round(target_prorated - prorated_earned)
        else:
            # If no balance component, allocate residual to the largest prorated line that is
            # rounded to the cent (a whole-unit line keeps its whole amount).
            residual = target_prorated - prorated_earned
            takers = [c for c in prorated if c.rounding == ROUNDING_CENT]
            if residual != 0 and takers:
                largest = max(takers, key=lambda c: earned_earnings.get(c.code, Decimal("0")))
                earned_earnings[largest.code] = earned_earnings[largest.code] + residual

    return _SegmentAmounts(full_gross, earned_earnings, earning_specs_sorted, full_earnings)


def calculate_payslip(data: PayslipInput) -> PayslipOutput:
    """Computes a complete payslip using exact Decimal arithmetic and explicit
    ROUND_HALF_UP quantization per Spec 11.6.
    """
    # The PF and ESI figures of the payroll month must be on file when the item is switched on.
    pf = data.pf_rate
    esi = data.esi_rate
    if data.statutory.pf_enabled and pf is None:
        raise MissingRateError(
            f"No provident-fund rate is on file for {data.year}-{data.month:02d}, but it is "
            "switched on."
        )
    if (
        data.statutory.pf_enabled
        and data.statutory.pf_edli_in_ctc
        and pf is not None
        and pf.edli_rate is None
    ):
        raise MissingRateError(
            f"EDLI is paid out of the CTC, but no EDLI rate is on file for "
            f"{data.year}-{data.month:02d}."
        )
    if data.statutory.esi_enabled and esi is None:
        raise MissingRateError(
            f"No state-insurance rate is on file for {data.year}-{data.month:02d}, but it is "
            "switched on."
        )
    if data.statutory.tds_enabled and data.fiscal_year_start_month is None:
        raise MissingRateError(
            "Income tax is switched on, but the company's country has no income-tax year."
        )

    # 1-2. Earnings: one calculation per salary segment of the month (B1-B3). The month's
    # earned amounts are the sums per component. Anything that tests a "full month" figure (the
    # ESI ceiling, professional tax, TDS) uses the salary in force at the month end, the last
    # segment, as before.
    segments = (
        list(data.segments)
        if data.segments
        else [
            SalarySegment(
                salary_id="",
                from_date=date(data.year, data.month, 1),
                to_date=date(data.year, data.month, monthrange(data.year, data.month)[1]),
                days=int(data.working_days),
                ctc_annual=data.ctc_annual,
                components=data.components,
                lop_days=data.lop_days,
            )
        ]
    )
    earned_earnings: dict[str, Decimal] = {}
    merged_specs: dict[str, ComponentSpec] = {}
    full_gross = Decimal("0")
    full_last: dict[str, Decimal] = {}
    last_specs: list[ComponentSpec] = []
    for segment in segments:
        amounts = _segment_amounts(
            segment.ctc_annual,
            segment.components,
            pf,
            data.statutory,
            data.working_days,
            # A single segment of a plain run covers the whole month by definition.
            data.working_days if not data.segments else Decimal(segment.days),
            segment.lop_days,
            data.contributions,
            pf_exempt=data.pf_exempt,
            pf_restrict=data.pf_restrict_override,
        )
        for code, value in amounts.earned.items():
            earned_earnings[code] = earned_earnings.get(code, Decimal("0")) + value
        for spec in amounts.specs:
            merged_specs.setdefault(spec.code, spec)
        full_gross = amounts.full_gross
        full_last = amounts.full
        last_specs = amounts.specs
    earning_specs_sorted = sorted(merged_specs.values(), key=lambda c: c.display_order)
    earned_gross = sum(earned_earnings.values(), Decimal("0.00"))

    # Build earning line items. WP40: the payslip name when set; a zero line of a component
    # set to hide when zero is left out (it adds nothing to the totals).
    earning_lines = [
        LineItem(
            code=c.code,
            name=c.payslip_name or c.name,
            amount=earned_earnings.get(c.code, Decimal("0.00")),
        )
        for c in earning_specs_sorted
        if not (c.hide_when_zero and earned_earnings.get(c.code, Decimal("0.00")) == 0)
    ]

    # WP40: the state-insurance wage is the components marked for it (all earnings unless a
    # company unmarked one); its ceiling is tested on a full month at the month-end salary.
    esi_earned = sum(
        (earned_earnings.get(c.code, Decimal("0")) for c in earning_specs_sorted if c.in_esi_wage),
        Decimal("0.00"),
    )
    esi_full = sum(
        (full_last.get(c.code, Decimal("0")) for c in last_specs if c.in_esi_wage),
        Decimal("0.00"),
    )
    # Income tax is projected on the taxable components only.
    taxable_earned = sum(
        (earned_earnings.get(c.code, Decimal("0")) for c in earning_specs_sorted if c.is_taxable),
        Decimal("0.00"),
    )
    taxable_full = sum(
        (full_last.get(c.code, Decimal("0")) for c in last_specs if c.is_taxable),
        Decimal("0.00"),
    )

    # 3. Statutory deductions & Employer contributions
    deduction_lines: list[LineItem] = []
    employer_lines: list[LineItem] = []

    earned_basic = earned_earnings.get(BASIC_CODE)
    if earned_basic is None:
        for c in earning_specs_sorted:
            if _is_basic(c):
                earned_basic = earned_earnings.get(c.code)
                break
    if earned_basic is None:
        earned_basic = Decimal("0.00")
    # WP40: the provident-fund wage is the earned amounts of the components marked for it,
    # or the earned basic when none is marked.
    # WP45: topped up by the components counted only below the ceiling.
    earned_pf_wage = (
        pf_base_wage(earned_earnings, earning_specs_sorted, pf.wage_ceiling)
        if pf is not None
        else None
    ) or Decimal("0.00")

    # Provident fund: the row's percentages of the earned PF wage, capped at the row's wage
    # ceiling when the company (or the employee's own rule, WP45) restricts it. Line codes
    # and names come from the scheme. An employee excluded from PF gets no PF line.
    restrict = (
        data.statutory.pf_restrict_to_ceiling
        if data.pf_restrict_override is None
        else data.pf_restrict_override
    )
    if pf is not None and data.statutory.pf_enabled and not data.pf_exempt and earned_pf_wage > 0:
        ceiling = pf.wage_ceiling
        if restrict and data.statutory.pf_prorate_ceiling and data.working_days > 0:
            paid = data.working_days - data.lop_days
            if paid < data.working_days:
                ceiling = _round(ceiling * max(paid, Decimal("0")) / data.working_days)
        pf_wage = pf_capped_wage(earned_pf_wage, ceiling, restrict)
        epf_ee = _round(pf_wage * pf.employee_rate / Decimal("100"))
        epf_er = _round(pf_wage * pf.employer_rate / Decimal("100"))

        deduction_lines.append(
            LineItem(code=f"{pf.code}_EE", name=f"Employee {pf.line_label}", amount=epf_ee)
        )
        employer_lines.append(
            LineItem(code=f"{pf.code}_ER", name=f"Employer {pf.line_label}", amount=epf_er)
        )
        if data.statutory.pf_edli_in_ctc and pf.edli_rate is not None:
            edli = _round(min(earned_pf_wage, pf.wage_ceiling) * pf.edli_rate / Decimal("100"))
            employer_lines.append(
                LineItem(code=f"{pf.code}_EDLI", name="Employer EDLI", amount=edli)
            )

    # State insurance (tested on FULL-MONTH gross; rate applied to earned gross; India: ESI)
    if (
        esi is not None
        and data.statutory.esi_enabled
        and (esi_full <= esi.wage_ceiling or data.esi_continuing)
        and esi_earned > 0
    ):
        exempt_limit = esi.employee_exempt_daily_wage
        employee_exempt = exempt_limit is not None and (
            esi_average_daily_wage(esi_earned, data.working_days) <= exempt_limit
        )
        esi_ee = (
            Decimal("0.00")
            if employee_exempt
            else _round(esi_earned * esi.employee_rate / Decimal("100"))
        )
        esi_er = _round(esi_earned * esi.employer_rate / Decimal("100"))

        deduction_lines.append(
            LineItem(code=f"{esi.code}_EE", name=f"Employee {esi.line_label}", amount=esi_ee)
        )
        employer_lines.append(
            LineItem(code=f"{esi.code}_ER", name=f"Employer {esi.line_label}", amount=esi_er)
        )

    # Professional Tax (PT) Calculation (Tested on FULL-MONTH gross)
    if data.statutory.pt_enabled and earned_gross > 0 and data.pt_slabs:
        matching_slab = None
        for slab in data.pt_slabs:
            if slab.income_min <= full_gross and (
                slab.income_max is None or full_gross <= slab.income_max
            ):
                matching_slab = slab
                break

        if matching_slab is not None:
            pt_amount = matching_slab.monthly_amount
            if (
                matching_slab.special_month == data.month
                and matching_slab.special_month_amount is not None
            ):
                pt_amount = matching_slab.special_month_amount

            # A leaver's last month, by the state's own rule on its slab row (work prompt 33).
            # "days_worked": days from the 1st up to and including the last working day,
            # over the month's days. No rule: the month's full amount.
            last_day = data.last_working_date
            if (
                matching_slab.leaver_rule == LEAVER_DAYS_WORKED
                and last_day is not None
                and (last_day.year, last_day.month) == (data.year, data.month)
            ):
                month_days = monthrange(data.year, data.month)[1]
                pt_amount = _round(pt_amount * Decimal(last_day.day) / Decimal(month_days))

            if pt_amount > 0:
                deduction_lines.append(
                    LineItem(code=PT_LINE_CODE, name="Professional Tax", amount=_round(pt_amount))
                )

    # Labour Welfare Fund (LWF) Calculation
    if (
        data.statutory.lwf_enabled
        and data.statutory.lwf_employee_amount is not None
        and data.month in data.statutory.lwf_months
    ):
        deduction_lines.append(
            LineItem(
                code=LWF_LINE_CODE,
                name="Labour Welfare Fund",
                amount=_round(data.statutory.lwf_employee_amount),
            )
        )

    # Work prompt 32: the country's percentage schemes, on the month's earned basic or gross
    # (before one-off lines), capped at the row's wage ceiling.
    for scheme in data.contributions:
        base = earned_basic if scheme.wage_base == "basic" else earned_gross
        wage = min(base, scheme.wage_ceiling)
        if wage <= 0:
            continue
        deduction_lines.append(
            LineItem(
                code=f"{scheme.code}_EE",
                name=f"Employee {scheme.label}",
                amount=_round(wage * scheme.employee_rate / Decimal("100")),
            )
        )
        employer_lines.append(
            LineItem(
                code=f"{scheme.code}_ER",
                name=f"Employer {scheme.label}",
                amount=_round(wage * scheme.employer_rate / Decimal("100")),
            )
        )

    # 8.3: one-off earnings join the gross after the statutory wages are settled.
    taxable_one_off = Decimal("0.00")
    for line in data.one_off_earnings:
        amount = _round(line.amount)
        earning_lines.append(LineItem(code=line.code, name=line.name, amount=amount))
        earned_gross += amount
        if line.taxable:
            taxable_one_off += amount

    # TDS (Income Tax) Calculation
    if data.statutory.tds_enabled and full_gross > 0:
        # Months left in the country's income-tax year, this month included (work prompt 33:
        # the year's first month comes from the pack; India's April gives April 12 ... March 1).
        assert data.fiscal_year_start_month is not None  # refused above when missing
        months_remaining = months_left_in_fiscal_year(data.fiscal_year_start_month, data.month)

        # Fix 2: Projected annual gross incorporates actual gross earned in FY so far
        # WP40: taxable components only; `gross_earned_ytd` is the taxable part of the
        # year's earlier payslips.
        projected_annual_gross = (
            data.gross_earned_ytd + taxable_full * Decimal(str(months_remaining)) + taxable_one_off
        )
        tax_regime = data.statutory.default_tax_regime
        if tax_regime is None:
            raise MissingRateError("Income tax is switched on, but no tax regime is chosen.")

        # Filter tax slabs for matching regime. Every figure below comes from the slab rows
        # (brackets, cess, standard deduction, 87A rebate); a missing one stops the run.
        matching_tax_slabs = [s for s in data.tax_slabs if s.regime == tax_regime]
        if not matching_tax_slabs:
            raise MissingRateError(
                f"No income-tax slabs for the {tax_regime} regime, financial year "
                f"{data.financial_year}, are on file."
            )
        rules = matching_tax_slabs[0].surcharge_rules or {}
        std_deduction = _rule_amount(rules, "standard_deduction", tax_regime, data.financial_year)
        rebate = rules.get("rebate_87a") or {}
        rebate_limit = _rule_amount(rebate, "income_limit", tax_regime, data.financial_year)
        rebate_max = _rule_amount(rebate, "max_rebate", tax_regime, data.financial_year)
        cess_percent = matching_tax_slabs[0].cess_percent

        taxable_annual_income = max(Decimal("0.00"), projected_annual_gross - std_deduction)

        annual_tax = Decimal("0.00")
        for tax_slab in sorted(matching_tax_slabs, key=lambda s: s.min_income):
            if taxable_annual_income > tax_slab.min_income:
                top = (
                    taxable_annual_income
                    if tax_slab.max_income is None
                    else min(taxable_annual_income, tax_slab.max_income)
                )
                taxable_in_bracket = top - tax_slab.min_income
                annual_tax += _round(taxable_in_bracket * tax_slab.rate_percent / Decimal("100"))

        # Section 87A: a rebate up to the row's maximum on incomes up to the row's limit; in
        # the new regime marginal relief just above the limit (tax never exceeds the income
        # over the limit).
        if taxable_annual_income <= rebate_limit:
            annual_tax -= min(annual_tax, rebate_max)
        elif tax_regime == "new":
            annual_tax = min(annual_tax, taxable_annual_income - rebate_limit)

        annual_cess = _round(annual_tax * cess_percent / Decimal("100"))
        projected_annual_tax = annual_tax + annual_cess

        monthly_tds = _round(
            max(
                Decimal("0.00"),
                (projected_annual_tax - data.tds_paid_ytd) / Decimal(str(months_remaining)),
            )
        )
        if monthly_tds > 0:
            deduction_lines.append(
                LineItem(code=TAX_LINE_CODE, name="Income Tax (Estimated)", amount=monthly_tds)
            )

    for line in data.one_off_deductions:
        deduction_lines.append(LineItem(code=line.code, name=line.name, amount=_round(line.amount)))

    total_deductions = sum((d.amount for d in deduction_lines), Decimal("0.00"))
    net_salary = earned_gross - total_deductions + data.reimbursement_amount
    employer_cost = earned_gross + sum((er.amount for er in employer_lines), Decimal("0.00"))

    # Invariant assertions (Spec 11.1 / 11.6 step 6)
    assert sum((e.amount for e in earning_lines), Decimal("0.00")) == earned_gross, (
        "Earnings line sum mismatch"
    )
    assert earned_gross - total_deductions + data.reimbursement_amount == net_salary, (
        "Net salary balance mismatch"
    )

    return PayslipOutput(
        earnings=earning_lines,
        deductions=deduction_lines,
        employer_contributions=employer_lines,
        gross_salary=earned_gross,
        total_deductions=total_deductions,
        net_salary=net_salary,
        employer_cost=employer_cost,
        taxable_gross=taxable_earned + taxable_one_off,
    )
