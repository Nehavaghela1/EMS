"""Package 25, finding 3: the day rate an LOP reversal and an LOP correction pay at."""

from decimal import Decimal
from types import SimpleNamespace

from app.modules.payroll.payrun_steps_service import paid_day_rate


def _item(working: str, lop: str, earnings: list[tuple[str, str]]):  # type: ignore[no-untyped-def]
    return SimpleNamespace(
        working_days=Decimal(working),
        lop_days=Decimal(lop),
        earnings_json=[{"code": c, "amount": a} for c, a in earnings],
    )


def test_salary_over_days_paid() -> None:
    item = _item("22", "2", [("BASIC", "20000.00"), ("HRA", "10000.00")])
    assert paid_day_rate(item) == Decimal("1500")  # type: ignore[arg-type]


def test_one_off_lines_and_project_hours_are_left_out() -> None:
    item = _item(
        "20",
        "0",
        [("BASIC", "20000.00"), ("ADJ_BONUS", "5000.00"), ("PROJECT_HOURS", "900.00")],
    )
    assert paid_day_rate(item) == Decimal("1000")  # type: ignore[arg-type]


def test_nothing_paid_by_the_day_is_none() -> None:
    assert paid_day_rate(_item("22", "22", [("BASIC", "0.00")])) is None  # type: ignore[arg-type]
    assert paid_day_rate(_item("22", "0", [("ADJ_ARREARS", "10.00")])) is None  # type: ignore[arg-type]


def test_no_days_paid_is_none_not_a_division_by_zero() -> None:
    assert paid_day_rate(_item("22", "22", [("BASIC", "100.00")])) is None  # type: ignore[arg-type]
