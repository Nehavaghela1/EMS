"""WP40 — the salary component settings in the payslip engine.

E1  Provident-fund wage: the components marked `in_pf_wage` (not only the basic).
E2  State-insurance wage: a component unmarked for it is left out of the wage and of the
    ceiling test.
E3  A component that is not prorated is paid in full in a month with unpaid days.
E4  Whole-unit rounding: the line is a whole amount and the balance keeps the month's gross.
E5  Payslip name and "hide when zero".
E6  Income tax is projected on the taxable components only; the output carries the
    taxable gross.
E7  Defaults: a structure that sets none of the new fields pays exactly what it paid before.
"""

from dataclasses import replace
from decimal import Decimal

from app.core.payroll_packs import PACKS
from app.modules.payroll.payslip_engine import (
    ComponentSpec,
    EsiRateSpec,
    PayslipInput,
    PfRateSpec,
    StatutoryConfigSpec,
    TaxSlabSpec,
    calculate_payslip,
)

# Rate rows as the payroll month would resolve them; the engine never holds these itself.
_PF = PfRateSpec(
    employee_rate=Decimal("12.000"),
    employer_rate=Decimal("12.000"),
    wage_ceiling=Decimal("15000.00"),
    code="EPF",
    line_label="PF",
)
_ESI = EsiRateSpec(
    employee_rate=Decimal("0.750"),
    employer_rate=Decimal("3.250"),
    wage_ceiling=Decimal("21000.00"),
    code="ESI",
    line_label="ESI",
)
_RULES = {
    "standard_deduction": "75000.00",
    "rebate_87a": {"income_limit": "1200000.00", "max_rebate": "60000.00"},
}
_TAX = [
    TaxSlabSpec(
        "IN",
        "2026-2027",
        "new",
        Decimal("0"),
        Decimal("400000"),
        Decimal("0"),
        Decimal("4"),
        _RULES,
    ),
    TaxSlabSpec(
        "IN", "2026-2027", "new", Decimal("400000"), None, Decimal("10"), Decimal("4"), _RULES
    ),
]


def _c(code: str, calc: str, value: str | None = None, **extra) -> ComponentSpec:
    return ComponentSpec(
        code=code,
        name=extra.pop("name", code.title()),
        type="earning",
        calculation_type=calc,
        value=Decimal(value) if value is not None else None,
        percentage_of=extra.pop("percentage_of", "ctc" if calc == "percentage" else None),
        **extra,
    )


def _run(components, *, ctc="240000", lop="0", statutory=None, **extra) -> object:
    return calculate_payslip(
        PayslipInput(
            ctc_annual=Decimal(ctc),
            components=components,
            statutory=statutory or StatutoryConfigSpec(),
            pt_slabs=[],
            tax_slabs=extra.pop("tax_slabs", []),
            month=6,
            year=2026,
            financial_year="2026-2027",
            working_days=Decimal("30"),
            present_days=Decimal("30") - Decimal(lop),
            paid_leave_days=Decimal("0"),
            lop_days=Decimal(lop),
            pf_rate=_PF,
            esi_rate=_ESI,
            fiscal_year_start_month=PACKS["IN"].fiscal_year_start_month,
            **extra,
        )
    )


def _lines(items) -> dict[str, Decimal]:
    return {i.code: i.amount for i in items}


def test_E1_pf_wage_is_the_marked_components():
    # Monthly CTC 20,000: basic 10,000 + conveyance 2,000 (both marked) + balance 8,000.
    comps = [
        _c("BASIC", "percentage", "50", in_pf_wage=True, display_order=1),
        _c("CONV", "fixed", "2000", in_pf_wage=True, display_order=2),
        _c("SPECIAL", "balance", display_order=3),
    ]
    out = _run(comps, statutory=StatutoryConfigSpec(pf_enabled=True, pf_restrict_to_ceiling=True))
    assert _lines(out.deductions)["EPF_EE"] == Decimal("1440.00")  # 12% of 12,000
    # Unmarked: the basic alone, as before WP40.
    plain = [replace(c, in_pf_wage=False) for c in comps]
    out = _run(plain, statutory=StatutoryConfigSpec(pf_enabled=True, pf_restrict_to_ceiling=True))
    assert _lines(out.deductions)["EPF_EE"] == Decimal("1200.00")


def test_E2_esi_wage_leaves_out_an_unmarked_component():
    # Monthly 22,000 gross is over the 21,000 ceiling; without the 2,000 bonus line it is not.
    comps = [
        _c("BASIC", "percentage", "50", display_order=1),
        _c("BONUS", "fixed", "2000", in_esi_wage=False, display_order=2),
        _c("SPECIAL", "balance", display_order=3),
    ]
    out = _run(comps, ctc="264000", statutory=StatutoryConfigSpec(esi_enabled=True))
    assert _lines(out.deductions)["ESI_EE"] == Decimal("150.00")  # 0.75% of 20,000
    everything = [replace(c, in_esi_wage=True) for c in comps]
    out = _run(everything, ctc="264000", statutory=StatutoryConfigSpec(esi_enabled=True))
    assert "ESI_EE" not in _lines(out.deductions)


def test_E3_not_prorated_is_paid_in_full():
    comps = [
        _c("BASIC", "percentage", "50", display_order=1),
        _c("PHONE", "fixed", "1500", is_prorated=False, display_order=2),
        _c("SPECIAL", "balance", display_order=3),
    ]
    out = _run(comps, lop="3")  # 27 of 30 days paid
    lines = _lines(out.earnings)
    assert lines["PHONE"] == Decimal("1500.00")
    assert lines["BASIC"] == Decimal("9000.00")  # 10,000 x 27/30
    assert lines["SPECIAL"] == Decimal("7650.00")  # 8,500 x 27/30
    assert out.gross_salary == Decimal("18150.00")
    # A month with no paid day pays nothing, even of a fixed line.
    assert _run(comps, lop="30").gross_salary == Decimal("0.00")


def test_E4_whole_unit_rounding():
    # Monthly CTC 20,833.33; basic 33.333% = 6,944.37 to the cent.
    comps = [
        _c("BASIC", "percentage", "33.333", rounding="unit_nearest", display_order=1),
        _c("HRA", "percentage", "40.25", rounding="unit_up", display_order=2),
        _c("SPECIAL", "balance", display_order=3),
    ]
    out = _run(comps, ctc="250000")
    lines = _lines(out.earnings)
    assert lines["BASIC"] == Decimal("6944.00")
    assert lines["HRA"] == Decimal("8386.00")  # 8,385.42 rounded up, not to the nearest
    assert out.gross_salary == Decimal("20833.33")  # the balance absorbs the rounding
    # With unpaid days the rounded lines stay whole too.
    lop = _lines(_run(comps, ctc="250000", lop="1").earnings)
    assert lop["BASIC"] == lop["BASIC"].to_integral_value()
    assert lop["HRA"] == lop["HRA"].to_integral_value()


def test_E5_payslip_name_and_hide_when_zero():
    comps = [
        _c("BASIC", "percentage", "50", payslip_name="Basic salary", display_order=1),
        _c("ARREAR", "fixed", "0", hide_when_zero=True, display_order=2),
        _c("NIGHT", "fixed", "0", display_order=3),
        _c("SPECIAL", "balance", display_order=4),
    ]
    out = _run(comps)
    names = {i.code: i.name for i in out.earnings}
    assert names["BASIC"] == "Basic salary"
    assert "ARREAR" not in names and "NIGHT" in names


def test_E6_income_tax_on_taxable_components_only():
    stat = StatutoryConfigSpec(tds_enabled=True, default_tax_regime="new")
    comps = [
        _c("BASIC", "percentage", "50", display_order=1),
        _c("FOOD", "fixed", "20000", is_taxable=False, display_order=2),
        _c("SPECIAL", "balance", display_order=3),
    ]
    # Monthly 150,000: 130,000 taxable.
    out = _run(comps, ctc="1800000", statutory=stat, tax_slabs=_TAX)
    assert out.taxable_gross == Decimal("130000.00")
    taxed_all = _run(
        [replace(c, is_taxable=True) for c in comps], ctc="1800000", statutory=stat, tax_slabs=_TAX
    )
    assert taxed_all.taxable_gross == Decimal("150000.00")
    assert _lines(out.deductions)["TDS"] < _lines(taxed_all.deductions)["TDS"]


def test_E7_defaults_pay_as_before():
    comps = [
        _c("BASIC", "percentage", "50", display_order=1),
        _c("HRA", "percentage", "40", percentage_of="basic", display_order=2),
        _c("SPECIAL", "balance", display_order=3),
    ]
    out = _run(
        comps,
        ctc="600000",
        lop="2",
        statutory=StatutoryConfigSpec(pf_enabled=True, pf_restrict_to_ceiling=True),
    )
    lines = _lines(out.earnings)
    # 50,000 a month: basic 25,000, HRA 10,000, balance 15,000, all x 28/30.
    assert (lines["BASIC"], lines["HRA"], lines["SPECIAL"]) == (
        Decimal("23333.33"),
        Decimal("9333.33"),
        Decimal("14000.01"),
    )
    assert _lines(out.deductions)["EPF_EE"] == Decimal("1800.00")  # ceiling 15,000
    assert out.taxable_gross == out.gross_salary
