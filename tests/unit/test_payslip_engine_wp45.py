"""WP45: provident-fund and state-insurance options in the payslip engine.

P1  An employee excluded from the provident fund gets no PF lines, and the employer's PF
    is not taken out of their CTC.
P2  An employee's own PF wage rule beats the company's: "actual" pays on the full PF wage
    where the company restricts it, "restricted" caps it where the company does not.
P3  Pro-rated ceiling: with unpaid days the restricted ceiling shrinks by the paid-days
    ratio (rounded half up to the cent).
P4  A component counted "only while the PF wage is under the ceiling" tops the PF wage up
    to the ceiling and never past it; above the ceiling it adds nothing.
P5  The employer's PF in the CTC follows the rate spec: in, the balance pays for it; out,
    the employer pays it on top.
P6  State insurance continues to the end of the contribution period for an employee
    covered in it, even when this month's wage is over the ceiling; otherwise it stops.
P7  Defaults: none of the new inputs changes a payslip.
"""

from decimal import Decimal

from app.modules.payroll.payslip_engine import (
    ComponentSpec,
    EsiRateSpec,
    PayslipInput,
    PfRateSpec,
    StatutoryConfigSpec,
    calculate_payslip,
)

_PF = PfRateSpec(
    employee_rate=Decimal("12.000"),
    employer_rate=Decimal("12.000"),
    wage_ceiling=Decimal("15000.00"),
    code="EPF",
    line_label="PF",
)
_PF_IN_CTC = PfRateSpec(
    employee_rate=Decimal("12.000"),
    employer_rate=Decimal("12.000"),
    wage_ceiling=Decimal("15000.00"),
    code="EPF",
    line_label="PF",
    employer_share_in_ctc=True,
)
_ESI = EsiRateSpec(
    employee_rate=Decimal("0.750"),
    employer_rate=Decimal("3.250"),
    wage_ceiling=Decimal("21000.00"),
    code="ESI",
    line_label="ESI",
)
#: As the run does: a scheme is on exactly when its rate row is given (pf_enabled = rates.pf
#: is not None in the service). Switched on without a rate, the engine refuses (5.2).
_ON = None


def _c(code: str, calc: str, value: str | None = None, **extra) -> ComponentSpec:
    return ComponentSpec(
        code=code,
        name=extra.pop("name", code.title()),
        type="earning",
        calculation_type=calc,
        value=Decimal(value) if value is not None else None,
        percentage_of=extra.pop("percentage_of", None),
        display_order=extra.pop("display_order", 0),
        **extra,
    )


def _run(components, *, ctc: str, lop: str = "0", statutory=_ON, pf=_PF, esi=None, **extra):
    if statutory is None:
        statutory = StatutoryConfigSpec(pf_enabled=pf is not None, esi_enabled=esi is not None)
    return calculate_payslip(
        PayslipInput(
            ctc_annual=Decimal(ctc),
            components=components,
            statutory=statutory,
            pt_slabs=[],
            tax_slabs=[],
            month=6,
            year=2026,
            financial_year="2026-2027",
            working_days=Decimal("30"),
            present_days=Decimal("30") - Decimal(lop),
            paid_leave_days=Decimal("0"),
            lop_days=Decimal(lop),
            pf_rate=pf,
            esi_rate=esi,
            **extra,
        )
    )


def _line(lines, code: str) -> Decimal | None:
    return next((x.amount for x in lines if x.code == code), None)


_BASIC_20K = [_c("BASIC", "fixed", "20000"), _c("SPECIAL", "balance", display_order=9)]


# --- P1 --------------------------------------------------------------------------------


def test_P1_an_excluded_employee_pays_no_pf_and_keeps_the_whole_ctc() -> None:
    out = _run(_BASIC_20K, ctc="360000", pf=_PF_IN_CTC, pf_exempt=True)
    assert _line(out.deductions, "EPF_EE") is None, "P1: no employee PF"
    assert _line(out.employer_contributions, "EPF_ER") is None, "P1: no employer PF"
    assert out.gross_salary == Decimal("30000.00"), "P1: nothing taken out of the CTC"


# --- P2 --------------------------------------------------------------------------------


def test_P2_actual_beats_a_restricting_company() -> None:
    out = _run(_BASIC_20K, ctc="360000", pf_restrict_override=False)
    assert _line(out.deductions, "EPF_EE") == Decimal("2400.00"), "P2: 12% of 20000"


def test_P2_restricted_beats_a_company_on_actual() -> None:
    company = StatutoryConfigSpec(pf_enabled=True, pf_restrict_to_ceiling=False)
    assert _line(_run(_BASIC_20K, ctc="360000", statutory=company).deductions, "EPF_EE") == (
        Decimal("2400.00")
    )
    out = _run(_BASIC_20K, ctc="360000", statutory=company, pf_restrict_override=True)
    assert _line(out.deductions, "EPF_EE") == Decimal("1800.00"), "P2: 12% of 15000"


# --- P3 --------------------------------------------------------------------------------


def test_P3_the_ceiling_is_pro_rated_for_unpaid_days() -> None:
    plain = _run(_BASIC_20K, ctc="360000", lop="12")
    # earned basic 20000 x 18/30 = 12000, under the 15000 ceiling
    assert _line(plain.deductions, "EPF_EE") == Decimal("1440.00")
    prorated = _run(
        _BASIC_20K,
        ctc="360000",
        lop="12",
        statutory=StatutoryConfigSpec(pf_enabled=True, pf_prorate_ceiling=True),
    )
    # ceiling 15000 x 18/30 = 9000
    assert _line(prorated.deductions, "EPF_EE") == Decimal("1080.00")


def test_P3_pro_rating_does_nothing_without_unpaid_days_or_when_not_restricted() -> None:
    full = _run(
        _BASIC_20K,
        ctc="360000",
        statutory=StatutoryConfigSpec(pf_enabled=True, pf_prorate_ceiling=True),
    )
    assert _line(full.deductions, "EPF_EE") == Decimal("1800.00")
    actual = _run(
        _BASIC_20K,
        ctc="360000",
        lop="12",
        statutory=StatutoryConfigSpec(
            pf_enabled=True, pf_restrict_to_ceiling=False, pf_prorate_ceiling=True
        ),
    )
    assert _line(actual.deductions, "EPF_EE") == Decimal("1440.00"), "P3: no cap at all"


# --- P4 --------------------------------------------------------------------------------


def _topped(basic: str) -> list[ComponentSpec]:
    return [
        _c("BASIC", "fixed", basic),
        _c("CONV", "fixed", "8000", pf_below_ceiling_only=True, display_order=1),
        _c("SPECIAL", "balance", display_order=9),
    ]


def test_P4_a_conditional_component_tops_up_to_the_ceiling() -> None:
    out = _run(_topped("10000"), ctc="360000")
    # 10000 + 8000 = 18000, capped at 15000
    assert _line(out.deductions, "EPF_EE") == Decimal("1800.00")
    small = _run(_topped("5000"), ctc="360000")
    # 5000 + 8000 = 13000, under the ceiling
    assert _line(small.deductions, "EPF_EE") == Decimal("1560.00")


def test_P4_above_the_ceiling_it_adds_nothing_and_never_lifts_the_cap() -> None:
    out = _run(
        _topped("16000"),
        ctc="360000",
        statutory=StatutoryConfigSpec(pf_enabled=True, pf_restrict_to_ceiling=False),
    )
    assert _line(out.deductions, "EPF_EE") == Decimal("1920.00"), "P4: 12% of 16000 only"
    topped = _run(
        _topped("10000"),
        ctc="360000",
        statutory=StatutoryConfigSpec(pf_enabled=True, pf_restrict_to_ceiling=False),
    )
    assert _line(topped.deductions, "EPF_EE") == Decimal("1800.00"), (
        "P4: a top-up stops at the ceiling even when the company pays on actual"
    )


def test_P4_the_top_up_uses_earned_amounts() -> None:
    out = _run(_topped("10000"), ctc="360000", lop="15")
    # earned 5000 + 4000 = 9000
    assert _line(out.deductions, "EPF_EE") == Decimal("1080.00")


# --- P5 --------------------------------------------------------------------------------


def test_P5_employer_pf_in_or_out_of_the_ctc() -> None:
    inside = _run(_BASIC_20K, ctc="360000", pf=_PF_IN_CTC)
    assert inside.gross_salary == Decimal("28200.00"), "P5: 30000 less the 1800 employer PF"
    assert inside.employer_cost == Decimal("30000.00")
    outside = _run(_BASIC_20K, ctc="360000", pf=_PF)
    assert outside.gross_salary == Decimal("30000.00")
    assert outside.employer_cost == Decimal("31800.00")


def test_P5_the_ctc_balance_follows_the_employees_own_rule() -> None:
    out = _run(_BASIC_20K, ctc="360000", pf=_PF_IN_CTC, pf_restrict_override=False)
    assert _line(out.employer_contributions, "EPF_ER") == Decimal("2400.00")
    assert out.gross_salary == Decimal("27600.00"), "P5: the balance pays the actual share"


# --- P6 --------------------------------------------------------------------------------


_GROSS_22K = [_c("BASIC", "fixed", "11000"), _c("SPECIAL", "balance", display_order=9)]


def test_P6_state_insurance_stops_over_the_ceiling_unless_covered_this_period() -> None:
    stopped = _run(_GROSS_22K, ctc="264000", pf=None, esi=_ESI)
    assert _line(stopped.deductions, "ESI_EE") is None
    continuing = _run(_GROSS_22K, ctc="264000", pf=None, esi=_ESI, esi_continuing=True)
    assert _line(continuing.deductions, "ESI_EE") == Decimal("165.00"), "P6: 0.75% of 22000"
    assert _line(continuing.employer_contributions, "ESI_ER") == Decimal("715.00")


# --- P7 --------------------------------------------------------------------------------


def test_P7_defaults_change_nothing() -> None:
    a = _run(_BASIC_20K, ctc="360000", lop="3", esi=_ESI)
    b = _run(
        _BASIC_20K,
        ctc="360000",
        lop="3",
        esi=_ESI,
        pf_exempt=False,
        pf_restrict_override=None,
        esi_continuing=False,
    )
    assert a == b


# --- P8 --------------------------------------------------------------------------------


_PF_EDLI = PfRateSpec(
    employee_rate=Decimal("12.000"),
    employer_rate=Decimal("12.000"),
    wage_ceiling=Decimal("15000.00"),
    code="EPF",
    line_label="PF",
    employer_share_in_ctc=True,
    edli_rate=Decimal("0.500"),
)


def test_P8_edli_in_the_ctc_is_an_employer_line_on_the_capped_wage() -> None:
    on = StatutoryConfigSpec(pf_enabled=True, pf_edli_in_ctc=True, pf_restrict_to_ceiling=False)
    out = _run(_BASIC_20K, ctc="360000", statutory=on, pf=_PF_EDLI)
    assert _line(out.employer_contributions, "EPF_EDLI") == Decimal("75.00"), (
        "P8: 0.5% of the wage capped at 15000, even when PF is on the actual wage"
    )
    # 30000 less employer PF 2400 (actual 20000) less EDLI 75
    assert out.gross_salary == Decimal("27525.00")
    assert out.employer_cost == Decimal("30000.00")


def test_P8_edli_off_adds_nothing() -> None:
    out = _run(_BASIC_20K, ctc="360000", pf=_PF_EDLI)
    assert _line(out.employer_contributions, "EPF_EDLI") is None
    assert out.gross_salary == Decimal("28200.00")


def test_P8_edli_on_without_a_rate_on_file_stops_the_payslip() -> None:
    import pytest

    from app.modules.payroll.payslip_engine import MissingRateError

    with pytest.raises(MissingRateError):
        _run(
            _BASIC_20K,
            ctc="360000",
            statutory=StatutoryConfigSpec(pf_enabled=True, pf_edli_in_ctc=True),
            pf=_PF_IN_CTC,
        )
