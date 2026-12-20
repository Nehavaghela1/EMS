"""Package 9 G3: the money helpers of the payment batch service, line by line.

Written to kill the mutants mutmut left alive (PACKAGE_LOG, package 9 G4).
"""

from decimal import Decimal
from types import SimpleNamespace

from app.modules.payroll.payment_batch_service import money_sum, split_component


def test_money_sum_rounds_half_up_to_the_paisa() -> None:
    # 0.125 is a tie: half-up gives 0.13, the default half-even would give 0.12.
    assert money_sum([Decimal("0.100"), Decimal("0.025")]) == Decimal("0.13")
    assert money_sum([Decimal("2.345")]) == Decimal("2.35")
    assert money_sum([]) == Decimal("0.00")


def _item(deductions: list[dict], employer: list[dict]) -> SimpleNamespace:
    return SimpleNamespace(deductions_json=deductions, employer_contributions_json=employer)


def test_split_component_shares_and_other_charges() -> None:
    item = _item(
        [{"code": "EPF_EE", "amount": "1800"}, {"code": "PT", "amount": "200"}],
        [
            {"code": "EPF_ER", "amount": "1750"},
            {"code": "EPF_EDLI", "amount": "75"},
            {"code": "EPFX_ER", "amount": "999"},  # another component's line
        ],
    )
    assert split_component(item, "EPF") == (
        Decimal("1800.00"),
        Decimal("1750.00"),
        Decimal("75.00"),
        True,
    )
    assert split_component(item, "PT") == (
        Decimal("200.00"),
        Decimal("0.00"),
        Decimal("0.00"),
        True,
    )


def test_split_component_counts_an_employee_only_when_a_line_is_not_zero() -> None:
    none = _item([{"code": "PT", "amount": "200"}], [])
    assert split_component(none, "EPF")[3] is False
    zero = _item([{"code": "EPF_EE", "amount": "0"}], [])
    assert split_component(zero, "EPF")[3] is False
    one = _item([{"code": "EPF_EE", "amount": "1"}], [])
    assert split_component(one, "EPF")[3] is True
