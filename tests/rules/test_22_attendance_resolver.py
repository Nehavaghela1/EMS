"""Package 22, O47 — one resolver for attendance and loss of pay.

R1  Every day of a month gets exactly one state from the branch that decides its loss of
    pay: present, absent (no row or an absent row), half day, leave (paid or unpaid),
    holiday, week off, missed punch, awaiting correction, not employed.
R2  A day after the attendance cut-off keeps its state but carries no loss of pay this
    month (``deferred``): next month's correction settles it.
R3  Worked on a week off or holiday shows as present and is never loss of pay.
R4  Settled penalties never take more than the days still paid; HR's P23 adjustment may
    raise or lower the month's loss of pay, never below zero nor above the unpaid days,
    and a lowering comes off the latest loss-of-pay dates first.
R5  P23 end to end: "Actual LOP" is the resolver's figure whatever the request says, and
    the pay run deducts "Final LOP" — the adjustment reaches the payslip.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import AttendancePayMode
from app.modules.payroll.attendance_resolver import (
    AttendanceSummary,
    DayState,
    _peel,
    apply_month_charges,
    summarise_attendance,
)
from app.modules.time_leave.models import AttendanceStatus
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _days_of,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

RUNS = "/api/v1/payroll/runs"
D = Decimal

# A fixed month only compared with other fixed dates (never with today).
START = date(2026, 3, 1)
END = date(2026, 3, 31)
WEEKENDS = {d for d in (START + timedelta(days=i) for i in range(31)) if d.isoweekday() >= 6}
HOLIDAY = date(2026, 3, 10)
WORKING = [
    d for d in (START + timedelta(days=i) for i in range(31)) if d not in WEEKENDS and d != HOLIDAY
]
KINDS = {
    d: ("week_off" if d in WEEKENDS else "holiday" if d == HOLIDAY else "working")
    for d in (START + timedelta(days=i) for i in range(31))
}


def _leave(start: date, end: date, half: bool = False) -> Any:
    return SimpleNamespace(start_date=start, end_date=end, is_half_day=half)


def _month(**kw: Any) -> AttendanceSummary:
    args: dict[str, Any] = {
        "month_start": START,
        "month_end": END,
        "working_dates": WORKING,
        "joined_on": date(2020, 1, 1),
        "last_working_date": None,
        "attendance": {d: AttendanceStatus.present for d in WORKING},
        "leaves": [],
        "attendance_exempt": False,
        "attendance_hours": {d: (D("8"), D("9")) for d in WORKING},
        "day_kinds": KINDS,
    }
    args.update(kw)
    return summarise_attendance(**args)


def _state(summary: AttendanceSummary, day: date) -> tuple[DayState, Decimal]:
    found = next(d for d in summary.days if d.date == day)
    return found.state, found.lop


def test_R1_every_day_one_state_from_the_branch_that_decides_its_pay() -> None:
    mon, tue, wed, thu, fri = (date(2026, 3, 2) + timedelta(days=i) for i in range(5))
    nxt = [date(2026, 3, 16) + timedelta(days=i) for i in range(5)]
    attendance = {d: AttendanceStatus.present for d in WORKING}
    del attendance[mon]  # no row at all
    attendance[tue] = AttendanceStatus.absent
    attendance[wed] = AttendanceStatus.half_day
    attendance[thu] = AttendanceStatus.mispunch
    attendance[fri] = AttendanceStatus.pending_regularization
    attendance[nxt[2]] = AttendanceStatus.wfh
    summary = _month(
        attendance=attendance,
        leaves=[(_leave(nxt[0], nxt[0]), True), (_leave(nxt[1], nxt[1]), False)],
    )
    assert len(summary.days) == 31
    assert _state(summary, mon) == (DayState.absent, D("1"))
    assert _state(summary, tue) == (DayState.absent, D("1"))
    assert _state(summary, wed) == (DayState.half_day, D("0.5"))
    assert _state(summary, thu) == (DayState.missed_punch, D("0"))
    assert _state(summary, fri) == (DayState.awaiting_correction, D("0"))
    assert _state(summary, nxt[0]) == (DayState.leave, D("0"))  # paid leave
    assert _state(summary, nxt[1]) == (DayState.leave, D("1"))  # unpaid leave
    assert _state(summary, nxt[2]) == (DayState.present, D("0"))  # work from home
    assert _state(summary, HOLIDAY) == (DayState.holiday, D("0"))
    assert _state(summary, date(2026, 3, 7)) == (DayState.week_off, D("0"))
    assert _state(summary, nxt[3]) == (DayState.present, D("0"))
    # The day states add up to the month's own totals: nothing counted twice.
    assert sum((d.lop for d in summary.days), D("0")) == summary.lop_days == D("3.5")
    assert sum((d.paid_leave for d in summary.days), D("0")) == summary.paid_leave_days == 1
    assert summary.absent_days == 2 and summary.half_days == 1
    assert dict(summary.lop_by_date) == {d.date: d.lop for d in summary.days if d.lop}


def test_R1_not_employed_before_joining_and_after_leaving() -> None:
    summary = _month(joined_on=date(2026, 3, 5), last_working_date=date(2026, 3, 27))
    assert _state(summary, date(2026, 3, 1)) == (DayState.not_employed, D("1"))
    assert _state(summary, date(2026, 3, 4)) == (DayState.not_employed, D("1"))
    assert _state(summary, date(2026, 3, 5))[0] == DayState.present
    assert _state(summary, date(2026, 3, 28)) == (DayState.not_employed, D("1"))
    assert summary.lop_days == D("8")  # 1-4 March and 28-31 March


def test_R1_leave_wins_over_attendance_and_exempt_people_are_present() -> None:
    day = date(2026, 3, 3)
    summary = _month(
        attendance={**{d: AttendanceStatus.present for d in WORKING}, day: AttendanceStatus.absent},
        leaves=[(_leave(day, day, half=True), True)],
    )
    found = next(d for d in summary.days if d.date == day)
    assert (found.state, found.lop, found.paid_leave) == (DayState.leave, D("0"), D("0.5"))
    exempt = _month(attendance={}, attendance_exempt=True)
    assert exempt.lop_days == 0
    assert {d.state for d in exempt.days if d.date in set(WORKING)} == {DayState.present}


def test_R1_hourly_shortfall_is_charged_on_a_present_day() -> None:
    day = date(2026, 3, 3)
    hours = {d: (D("8"), D("9")) for d in WORKING}
    hours[day] = (D("6"), D("6.5"))
    summary = _month(
        attendance_hours=hours, pay_mode=AttendancePayMode.hourly_prorata, full_day_hours=D("8")
    )
    assert _state(summary, day) == (DayState.present, D("0.2500"))
    assert next(d for d in summary.days if d.date == day).hours == D("6")


def test_R2_after_the_cut_off_the_state_stays_and_the_loss_of_pay_waits() -> None:
    late = date(2026, 3, 30)
    summary = _month(
        attendance={
            d: s for d, s in {d: AttendanceStatus.present for d in WORKING}.items() if d != late
        },
        lop_cutoff=date(2026, 3, 25),
    )
    found = next(d for d in summary.days if d.date == late)
    assert (found.state, found.lop, found.deferred) == (DayState.absent, D("0"), True)
    assert summary.lop_days == 0
    early = next(d for d in summary.days if d.date == date(2026, 3, 20))
    assert early.deferred is False


def test_R3_worked_on_a_week_off_or_holiday_is_present_and_never_loss_of_pay() -> None:
    saturday = date(2026, 3, 7)
    attendance = {d: AttendanceStatus.present for d in WORKING}
    attendance[saturday] = AttendanceStatus.present
    attendance[HOLIDAY] = AttendanceStatus.half_day
    summary = _month(attendance=attendance)
    assert _state(summary, saturday) == (DayState.present, D("0"))
    assert _state(summary, HOLIDAY) == (DayState.half_day, D("0"))
    assert summary.lop_days == 0


def test_R3_a_day_off_with_no_calendar_label_is_a_week_off() -> None:
    """A non-working date the calendar did not label (no ``day_kinds`` entry) shows as a
    week off, never as nothing (mutation testing found this edge untested)."""
    summary = _month(day_kinds={})
    assert _state(summary, date(2026, 3, 7)) == (DayState.week_off, D("0"))
    assert _state(summary, HOLIDAY) == (DayState.week_off, D("0"))


@pytest.mark.parametrize(("rule", "lop"), [("0", "0"), ("0.5", "0.5"), ("1", "1")])
def test_R6_a_missed_punch_costs_what_the_setting_says(rule: str, lop: str) -> None:
    """Box 5 ``attendance.missed_punch_pay`` reaches the resolver as 0, 0.5 or 1 day."""
    day = WORKING[3]
    attendance = {d: AttendanceStatus.present for d in WORKING}
    attendance[day] = AttendanceStatus.mispunch
    summary = _month(attendance=attendance, missed_punch_lop=D(rule))
    assert _state(summary, day) == (DayState.missed_punch, D(lop))
    assert summary.lop_days == D(lop)


def _summary(lop: str, paid_leave: str = "0", by_date: tuple = ()) -> AttendanceSummary:
    return AttendanceSummary(D(lop), D("0"), D("0"), D(paid_leave), by_date)


def test_R4_penalty_never_takes_more_than_the_days_still_paid() -> None:
    last = date(2026, 3, 31)
    lop, by_date, penalty, applied = apply_month_charges(
        summary=_summary("28", "1"),
        working_days=D("31"),
        penalty_days=D("5"),
        adjustment_days=None,
        charged_on=last,
    )
    assert (lop, penalty, applied) == (D("30"), D("2"), D("0"))
    assert by_date == ((last, D("2")),)
    lop, by_date, penalty, _ = apply_month_charges(
        summary=_summary("31"),
        working_days=D("31"),
        penalty_days=D("5"),
        adjustment_days=None,
        charged_on=last,
    )
    assert (lop, penalty, by_date) == (D("31"), D("0"), ())


def test_R4_adjustment_raises_lowers_and_is_clamped() -> None:
    d1, d2, last = date(2026, 3, 3), date(2026, 3, 20), date(2026, 3, 31)
    base = _summary("2", "1", ((d1, D("1")), (d2, D("1"))))
    up = apply_month_charges(
        summary=base,
        working_days=D("31"),
        penalty_days=D("0"),
        adjustment_days=D("1.5"),
        charged_on=last,
    )
    assert (up[0], up[3]) == (D("3.5"), D("1.5"))
    assert up[1] == ((d1, D("1")), (d2, D("1")), (last, D("1.5")))
    down = apply_month_charges(
        summary=base,
        working_days=D("31"),
        penalty_days=D("0"),
        adjustment_days=D("-1.5"),
        charged_on=last,
    )
    assert (down[0], down[3]) == (D("0.5"), D("-1.5"))
    assert down[1] == ((d1, D("0.5")),)  # the latest date goes first
    floor = apply_month_charges(
        summary=base,
        working_days=D("31"),
        penalty_days=D("0"),
        adjustment_days=D("-9"),
        charged_on=last,
    )
    assert (floor[0], floor[1], floor[3]) == (D("0"), (), D("-2"))
    ceiling = apply_month_charges(
        summary=base,
        working_days=D("31"),
        penalty_days=D("0"),
        adjustment_days=D("99"),
        charged_on=last,
    )
    assert ceiling[0] == D("30")  # 31 days less the one day of paid leave
    zero = apply_month_charges(
        summary=base,
        working_days=D("31"),
        penalty_days=D("0"),
        adjustment_days=D("0"),
        charged_on=last,
    )
    assert (zero[0], zero[1], zero[3]) == (D("2"), base.lop_by_date, D("0"))


def test_R4_peel_takes_the_latest_days_first_and_never_leaves_a_negative() -> None:
    a, b, c = date(2026, 3, 2), date(2026, 3, 9), date(2026, 3, 16)
    rows = ((a, D("1")), (b, D("0.5")), (c, D("1")))
    assert _peel(rows, D("1.25")) == ((a, D("1")), (b, D("0.25")))
    assert _peel(rows, D("0")) == rows
    assert _peel(rows, D("5")) == ()


# ── R5: end to end through the pay run ───────────────────────────────────────────


@pytest.fixture
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


@pytest.mark.usefixtures("_rates")
@pytest.mark.parametrize(("adjustment", "final"), [("-1", "1"), ("1", "3")])
def test_R5_the_pay_run_deducts_final_lop(
    client, db: Session, company_a: TenantContext, adjustment: str, final: str
) -> None:
    year, month = _month_back(1)
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    weekdays = [d for d in _days_of(year, month) if d.isoweekday() < 6]
    _fill(db, company_a, emp["id"], year, month, skip={weekdays[3], weekdays[8]})
    saved = client.put(
        "/api/v1/payroll/lop-summaries",
        headers=company_a.hr_headers,
        json={
            "period_year": year,
            "period_month": month,
            "employee_id": emp["id"],
            "actual_lop_days": "7",  # ignored: the server computes it
            "lop_adjustment_days": adjustment,
            "comment": "Checked with the manager",
        },
    )
    assert saved.status_code in (200, 201), saved.text
    assert D(str(saved.json()["actual_lop_days"])) == D("2")
    assert D(str(saved.json()["final_lop_days"])) == D(final)
    run = _post_run(client, company_a.hr_headers, year, month).json()
    item = next(
        i
        for i in client.get(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).json()["items"]
        if i["employee_id"] == emp["id"]
    )
    assert D(str(item["lop_days"])) == D(final)
