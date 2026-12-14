"""Phase 8, package 8.3: one-off lines in the payslip engine.

A taxable one-off earning enters the tax projection once (not times the months left),
joins the gross, and is not part of PF/ESI/PT wages; a non-taxable one changes no tax;
a one-off deduction comes off last. Without one-off lines nothing changes.
"""

from decimal import Decimal

from app.modules.payroll.payslip_engine import (
    OneOffLine,
    PayslipInput,
    TaxSlabSpec,
    calculate_payslip,
)
from tests.unit.test_payslip_engine import (
    _INDIA_FY_START,
    _NEW_REGIME_RULES,
    TAX_SLABS_EXTENDED,
    _no_statutory,
    _simple_earning_components,
)

SLABS = TAX_SLABS_EXTENDED + [
    TaxSlabSpec(
        country="IN",
        financial_year="2026-2027",
        regime="new",
        min_income=Decimal("1600000.01"),
        max_income=Decimal("2000000.00"),
        rate_percent=Decimal("20.000"),
        cess_percent=Decimal("4.000"),
        surcharge_rules=_NEW_REGIME_RULES,
    ),
]


def _run(**extra):
    return calculate_payslip(
        PayslipInput(
            ctc_annual=Decimal("1800000.00"),
            components=_simple_earning_components(),
            statutory=_no_statutory(),
            pt_slabs=[],
            tax_slabs=SLABS,
            month=4,
            year=2026,
            financial_year="2026-2027",
            fiscal_year_start_month=_INDIA_FY_START,
            working_days=Decimal("30"),
            present_days=Decimal("30"),
            paid_leave_days=Decimal("0"),
            lop_days=Decimal("0"),
            **extra,
        )
    )


def _tds(out) -> Decimal:
    return next(d.amount for d in out.deductions if d.code == "TDS")


def test_no_one_off_lines_change_nothing():
    assert _run() == _run(one_off_earnings=(), one_off_deductions=())
    assert _tds(_run()) == Decimal("12566.67")


def test_a_taxable_bonus_is_projected_once():
    """Projected 1,800,000 + 120,000 = 1,920,000; taxable 1,845,000.
    Slab tax 0 + 20,000 + 40,000 + 60,000 + 245,000 x 20% (49,000) = 169,000;
    cess 4% = 6,760; 175,760 / 12 months = 14,646.67."""
    out = _run(one_off_earnings=(OneOffLine("ADJ_BONUS", "Diwali bonus", Decimal("120000")),))
    assert out.gross_salary == Decimal("270000.00")
    assert _tds(out) == Decimal("14646.67")
    assert ("ADJ_BONUS", Decimal("120000.00")) in [(e.code, e.amount) for e in out.earnings]
    assert out.net_salary == Decimal("270000.00") - Decimal("14646.67")


def test_a_non_taxable_earning_changes_no_tax():
    out = _run(
        one_off_earnings=(OneOffLine("ADJ_OTHER_EARNING", "Gift", Decimal("5000"), taxable=False),)
    )
    assert _tds(out) == Decimal("12566.67")
    assert out.gross_salary == Decimal("155000.00")


def test_a_deduction_comes_off_last():
    base = _run()
    out = _run(one_off_deductions=(OneOffLine("ADJ_RECOVERY", "Laptop damage", Decimal("5000")),))
    assert out.net_salary == base.net_salary - Decimal("5000.00")
    assert _tds(out) == _tds(base)
    assert out.deductions[-1].code == "ADJ_RECOVERY"
