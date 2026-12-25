"""Package 22, Part A (O35-O41) — the one roster behind the four shift views.

V1  O37: a shift crossing midnight is one interval (one bar), ending the next day; the
    roster cell says so, with its start and end.
V2  O39: the hours of a day nobody covers, between the first and last covered hour.
V3  O39: rest shorter than ``shift.min_rest_hours`` before a shift (0: off).
V4  O39: more days in a row than ``shift.max_consecutive_days`` (0: off).
V5  Night window: hours inside it; the allowance needs ``shift.night_allowance_min_hours``
    (0: every day, as before); the pay run follows it.
V6  O38 batch mode: a drag is a draft (the live roster is unchanged) until Publish; a
    draft too close to its day warns (``shift.publish_ahead_days``).
V7  Immediate mode: an assignment is live at once.
V8  O38 swap: pending, never done, until its approver decides; the approver follows
    ``shift.swap_approval``; rejecting leaves both people as they were.
V9  Swap and change rules: not with oneself, same shift, other department when the
    company keeps swaps inside one, a past day, a cell with a pending swap.
V10 O41: export per mode — the list as data, the calendar and roster as sheets.
V11 Scope: HR-level only drags by default; another company's change and employee 404.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import UserRole
from app.modules.time_leave import shift_rules
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_4_1_shifts import _create_employee, _link_user_to_employee
from tests.rules.test_5_4_payroll_runs import _fill, _month_back, _staff, _structure
from tests.settings_helpers import set_company_setting

SHIFTS = "/api/v1/shifts"
ROSTER = f"{SHIFTS}/roster"
CHANGES = f"{ROSTER}/changes"
D = Decimal
DAY = date(2026, 3, 2)  # pure-function tests only: compared with other fixed dates


# ── pure rules ───────────────────────────────────────────────────────────────────


def test_V1_a_night_shift_is_one_interval_ending_the_next_day() -> None:
    iv = shift_rules.shift_interval("a", DAY, time(22, 0), time(6, 0))
    assert (iv.start.date(), iv.end.date()) == (DAY, DAY + timedelta(days=1))
    assert iv.end - iv.start == timedelta(hours=8)
    assert iv.crosses_midnight is True
    day = shift_rules.shift_interval("a", DAY, time(9, 0), time(17, 0))
    assert day.crosses_midnight is False and day.end - day.start == timedelta(hours=8)
    full = shift_rules.shift_interval("a", DAY, time(8, 0), time(8, 0))
    assert full.end - full.start == timedelta(hours=24)


def test_V2_coverage_gaps_between_the_first_and_last_covered_hour() -> None:
    early = shift_rules.shift_interval("a", DAY, time(6, 0), time(14, 0))
    late = shift_rules.shift_interval("b", DAY, time(16, 0), time(22, 0))
    assert shift_rules.coverage_gaps([early, late], [DAY]) == [shift_rules.CoverageGap(DAY, 14, 16)]
    # A part-covered hour counts as covered; the closed hours are not gaps.
    half = shift_rules.shift_interval("c", DAY, time(14, 30), time(15, 30))
    assert shift_rules.coverage_gaps([early, late, half], [DAY]) == []
    # Yesterday's night shift covers this morning; nothing at all is no gap.
    night = shift_rules.shift_interval("d", DAY - timedelta(days=1), time(22, 0), time(6, 0))
    assert shift_rules.coverage_gaps([night, late], [DAY]) == [shift_rules.CoverageGap(DAY, 6, 16)]
    assert shift_rules.coverage_gaps([], [DAY]) == []
    two = shift_rules.coverage_gaps(
        [
            shift_rules.shift_interval("a", DAY, time(6, 0), time(8, 0)),
            shift_rules.shift_interval("b", DAY, time(10, 0), time(11, 0)),
            shift_rules.shift_interval("c", DAY, time(13, 0), time(14, 0)),
        ],
        [DAY],
    )
    assert two == [shift_rules.CoverageGap(DAY, 8, 10), shift_rules.CoverageGap(DAY, 11, 13)]


def test_V3_rest_between_shifts() -> None:
    night = shift_rules.shift_interval("a", DAY, time(22, 0), time(6, 0))
    morning = shift_rules.shift_interval("a", DAY + timedelta(days=1), time(9, 0), time(17, 0))
    other = shift_rules.shift_interval("b", DAY + timedelta(days=1), time(7, 0), time(15, 0))
    found = shift_rules.rest_breaches([morning, night, other], D("11"))
    assert found == [shift_rules.RestBreach("a", DAY + timedelta(days=1), D("3.00"))]
    assert shift_rules.rest_breaches([night, morning], D("3")) == []  # exactly 3 is enough
    assert shift_rules.rest_breaches([night, morning], D("0")) == []


def test_V4_days_in_a_row() -> None:
    week = {DAY + timedelta(days=i) for i in range(8)}
    found = shift_rules.consecutive_breaches({"a": week}, 6)
    assert [(b.day, b.run_days) for b in found] == [
        (DAY + timedelta(days=6), 7),
        (DAY + timedelta(days=7), 8),
    ]
    broken = (week - {DAY + timedelta(days=3)}) | {DAY + timedelta(days=9)}
    assert shift_rules.consecutive_breaches({"a": broken}, 4) == []
    assert shift_rules.consecutive_breaches({"a": week}, 0) == []
    assert shift_rules.consecutive_breaches({"a": week}, 8) == []


def test_V5_night_hours_and_the_allowance_trigger() -> None:
    w0, w1 = time(22, 0), time(6, 0)
    evening = shift_rules.shift_interval("a", DAY, time(18, 0), time(2, 0))
    assert shift_rules.night_hours(evening, w0, w1) == D("4")
    night = shift_rules.shift_interval("a", DAY, time(22, 0), time(6, 0))
    assert shift_rules.night_hours(night, w0, w1) == D("8")
    early = shift_rules.shift_interval("a", DAY, time(4, 0), time(12, 0))
    assert shift_rules.night_hours(early, w0, w1) == D("2")  # the window from last night
    day = shift_rules.shift_interval("a", DAY, time(9, 0), time(17, 0))
    assert shift_rules.night_hours(day, w0, w1) == D("0")
    # A window that does not cross midnight.
    assert shift_rules.night_hours(evening, time(19, 0), time(23, 0)) == D("4")
    assert shift_rules.earns_night_allowance(day, w0, w1, D("0")) is True
    assert shift_rules.earns_night_allowance(evening, w0, w1, D("4")) is True
    assert shift_rules.earns_night_allowance(evening, w0, w1, D("4.5")) is False


def test_V5b_rule_edges_found_by_mutation_testing() -> None:
    """Edges mutmut showed no test held: a first covered hour followed by a gap, a quiet
    day before a day with a gap, the smallest limits (1 hour of rest, 1 day in a row,
    1 night hour), a shift crossing two night windows, a same-time window (all day)."""
    one = shift_rules.coverage_gaps(
        [
            shift_rules.shift_interval("a", DAY, time(6, 0), time(7, 0)),
            shift_rules.shift_interval("b", DAY, time(10, 0), time(12, 0)),
        ],
        [DAY - timedelta(days=1), DAY],
    )
    assert one == [shift_rules.CoverageGap(DAY, 7, 10)]

    first = shift_rules.shift_interval("a", DAY, time(9, 0), time(17, 0))
    soon = shift_rules.shift_interval("a", DAY, time(17, 30), time(20, 0))
    assert shift_rules.rest_breaches([first, soon], D("1")) == [
        shift_rules.RestBreach("a", DAY, D("0.50"))
    ]
    overlapping = shift_rules.shift_interval("a", DAY, time(16, 0), time(20, 0))
    assert shift_rules.rest_breaches([first, overlapping], D("0")) == []

    pair = {DAY, DAY + timedelta(days=1)}
    assert shift_rules.consecutive_breaches({"p": pair}, 1) == [
        shift_rules.ConsecutiveBreach("p", DAY + timedelta(days=1), 2)
    ]

    w0, w1 = time(22, 0), time(6, 0)
    long_day = shift_rules.shift_interval("a", DAY, time(4, 0), time(23, 0))
    assert shift_rules.night_hours(long_day, w0, w1) == D("3")  # 04-06 and 22-23
    assert shift_rules.night_hours(first, time(0, 0), time(0, 0)) == D("8")
    short = shift_rules.shift_interval("a", DAY, time(17, 0), time(22, 30))
    assert shift_rules.earns_night_allowance(short, w0, w1, D("1")) is False
    assert shift_rules.earns_night_allowance(short, w0, w1, D("0.5")) is True


# ── the API ───────────────────────────────────────────────────────────────────────


def _shift(client, ctx: TenantContext, start: str, end: str, **extra) -> str:
    body = {"name": f"S {uuid.uuid4().hex[:6]}", "start_time": start, "end_time": end}
    body.update(extra)
    resp = client.post(SHIFTS, headers=ctx.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _override(client, ctx: TenantContext, emp: str, day: date, shift_id: str | None) -> None:
    """A coming day is planned only on the roster: draft it, then publish it."""
    resp = client.post(
        f"{ROSTER}/changes",
        headers=ctx.hr_headers,
        json={"kind": "assign", "employee_id": emp, "date": day.isoformat(), "shift_id": shift_id},
    )
    assert resp.status_code == 201, resp.text
    if any(r["status"] == "draft" for r in resp.json()):
        published = client.post(
            f"{ROSTER}/publish",
            headers=ctx.hr_headers,
            json={"from": day.isoformat(), "to": day.isoformat()},
        )
        assert published.status_code == 200, published.text


def _roster(client, headers, start: date, end: date, **params) -> dict:
    resp = client.get(
        ROSTER, headers=headers, params={"from": start.isoformat(), "to": end.isoformat(), **params}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _cell(roster: dict, emp: str, day: date) -> dict:
    row = next(r for r in roster["rows"] if r["employee_id"] == emp)
    return next(c for c in row["days"] if c["date"] == day.isoformat())


def _future(days: int = 10) -> date:
    return default_company_today() + timedelta(days=days)


def test_V1_the_roster_cell_carries_times_and_the_midnight_wrap(client, company_a) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    night = _shift(client, company_a, "22:00", "06:00")
    day = _future()
    _override(client, company_a, emp, day, night)
    cell = _cell(_roster(client, company_a.hr_headers, day, day), emp, day)
    assert cell["shift_id"] == night
    assert (cell["start_time"], cell["end_time"], cell["crosses_midnight"]) == (
        "22:00:00",
        "06:00:00",
        True,
    )


def test_V2_V3_V4_warnings_come_from_the_server(client, db: Session, company_a) -> None:
    set_company_setting(db, company_a.company_id, shift__max_consecutive_days="3")
    a = _create_employee(client, company_a.hr_headers)["id"]
    b = _create_employee(client, company_a.hr_headers)["id"]
    early = _shift(client, company_a, "06:00", "12:00")
    late = _shift(client, company_a, "15:00", "21:00")
    night = _shift(client, company_a, "22:00", "06:00")
    start = _future(20)
    _override(client, company_a, a, start, early)
    _override(client, company_a, b, start, late)
    _override(client, company_a, a, start + timedelta(days=1), night)
    _override(client, company_a, a, start + timedelta(days=2), early)  # 0 h of rest
    _override(client, company_a, a, start + timedelta(days=3), early)  # 4th day in a row
    roster = _roster(client, company_a.hr_headers, start, start + timedelta(days=3))
    kinds = {(w["kind"], w["date"], w["employee_id"]) for w in roster["warnings"]}
    assert ("no_cover", start.isoformat(), None) in kinds
    gap = next(w for w in roster["warnings"] if w["kind"] == "no_cover")
    assert (gap["from_hour"], gap["to_hour"]) == (12, 15)
    assert ("min_rest", (start + timedelta(days=2)).isoformat(), a) in kinds
    assert ("max_consecutive", (start + timedelta(days=3)).isoformat(), a) in kinds
    assert not any(w["employee_id"] == b for w in roster["warnings"])


@pytest.fixture
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


@pytest.mark.usefixtures("_rates")
@pytest.mark.parametrize(("min_hours", "paid"), [("0", True), ("4", False)])
def test_V5_the_pay_run_follows_the_night_trigger(
    client, db: Session, company_a, min_hours: str, paid: bool
) -> None:
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    day_shift = _shift(
        client, company_a, "09:00", "17:00", shift_allowance="0.00", night_allowance="50.00"
    )
    resp = client.post(
        f"{SHIFTS}/{day_shift}/assign",
        headers=company_a.hr_headers,
        json={"employee_id": emp["id"], "effective_from": date(year, month, 1).isoformat()},
    )
    assert resp.status_code == 201, resp.text
    set_company_setting(db, company_a.company_id, shift__night_allowance_min_hours=min_hours)
    lines = client.post(
        "/api/v1/payroll/adjustments/work-out",
        headers=company_a.hr_headers,
        json={"year": year, "month": month},
    )
    assert lines.status_code == 200, lines.text
    shift_pay = [r for r in lines.json() if r["auto_source"] == "shift_pay"]
    assert bool(shift_pay) is paid


def _change(client, headers, **body) -> list[dict]:
    payload = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in body.items()}
    resp = client.post(CHANGES, headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_V6_batch_drafts_until_publish(client, db: Session, company_a) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a, "09:00", "17:00")
    day = _future(2)
    made = _change(
        client, company_a.hr_headers, kind="assign", employee_id=emp, date=day, shift_id=shift
    )
    assert [r["status"] for r in made] == ["draft"]
    roster = _roster(client, company_a.hr_headers, day, day)
    cell = _cell(roster, emp, day)
    assert cell["shift_id"] is None  # not live yet
    assert cell["change"]["status"] == "draft" and cell["change"]["shift_id"] == shift
    assert roster["can_publish"] is True and roster["draft_count"] == 1
    assert any(w["kind"] == "unpublished" for w in roster["warnings"])
    set_company_setting(db, company_a.company_id, shift__publish_ahead_days="0")
    roster = _roster(client, company_a.hr_headers, day, day)
    assert not any(w["kind"] == "unpublished" for w in roster["warnings"])
    published = client.post(
        f"{ROSTER}/publish",
        headers=company_a.hr_headers,
        json={"from": day.isoformat(), "to": day.isoformat()},
    )
    assert published.status_code == 200, published.text
    assert published.json() == {"applied": 1, "pending": 0}
    cell = _cell(_roster(client, company_a.hr_headers, day, day), emp, day)
    assert (cell["shift_id"], cell["source"], cell["change"]) == (shift, "override", None)


def test_V7_immediate_mode_is_live_at_once(client, db: Session, company_a) -> None:
    set_company_setting(db, company_a.company_id, shift__roster_change_mode="immediate")
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a, "09:00", "17:00")
    day = _future(3)
    made = _change(
        client, company_a.hr_headers, kind="assign", employee_id=emp, date=day, shift_id=shift
    )
    assert [r["status"] for r in made] == ["applied"]
    roster = _roster(client, company_a.hr_headers, day, day)
    assert _cell(roster, emp, day)["shift_id"] == shift
    assert roster["can_publish"] is False


def _swap_pair(client, company_a) -> tuple[str, str, str, str, date]:
    a = _create_employee(client, company_a.hr_headers)["id"]
    b = _create_employee(client, company_a.hr_headers)["id"]
    early = _shift(client, company_a, "06:00", "14:00")
    late = _shift(client, company_a, "14:00", "22:00")
    day = _future(5)
    _override(client, company_a, a, day, early)
    _override(client, company_a, b, day, late)
    return a, b, early, late, day


def test_V8_a_swap_is_pending_until_its_approver_decides(client, db: Session, company_a) -> None:
    a, b, early, late, day = _swap_pair(client, company_a)
    rows = _change(
        client, company_a.hr_headers, kind="swap", employee_id=a, date=day, other_employee_id=b
    )
    assert [r["status"] for r in rows] == ["draft", "draft"]
    assert len({r["swap_id"] for r in rows}) == 1
    pub = client.post(
        f"{ROSTER}/publish",
        headers=company_a.hr_headers,
        json={"from": day.isoformat(), "to": day.isoformat()},
    )
    assert pub.json() == {"applied": 0, "pending": 2}
    roster = _roster(client, company_a.hr_headers, day, day)
    cell_a = _cell(roster, a, day)
    assert cell_a["shift_id"] == early  # still the old shift: pending is not done
    assert cell_a["change"]["status"] == "pending" and cell_a["change"]["shift_id"] == late
    assert cell_a["change"]["can_decide"] is True
    # Rejecting leaves both as they were.
    rejected = client.post(
        f"{CHANGES}/{rows[0]['id']}/decide", headers=company_a.hr_headers, json={"approve": False}
    )
    assert rejected.status_code == 200 and {r["status"] for r in rejected.json()} == {"rejected"}
    roster = _roster(client, company_a.hr_headers, day, day)
    assert (_cell(roster, a, day)["shift_id"], _cell(roster, b, day)["shift_id"]) == (early, late)
    # Again, approved: both people trade.
    rows = _change(
        client, company_a.hr_headers, kind="swap", employee_id=a, date=day, other_employee_id=b
    )
    client.post(
        f"{ROSTER}/publish",
        headers=company_a.hr_headers,
        json={"from": day.isoformat(), "to": day.isoformat()},
    )
    ok = client.post(
        f"{CHANGES}/{rows[1]['id']}/decide", headers=company_a.hr_headers, json={"approve": True}
    )
    assert ok.status_code == 200 and {r["status"] for r in ok.json()} == {"applied"}
    roster = _roster(client, company_a.hr_headers, day, day)
    assert (_cell(roster, a, day)["shift_id"], _cell(roster, b, day)["shift_id"]) == (late, early)


def test_V8_the_approver_follows_the_setting(client, db: Session, company_a) -> None:
    set_company_setting(
        db,
        company_a.company_id,
        shift__roster_change_mode="immediate",
        shift__swap_approval="manager",
    )
    boss = _create_employee(client, company_a.hr_headers)["id"]
    boss_headers, _ = _link_user_to_employee(db, company_a.company_id, boss, UserRole.manager)
    a, b, early, late, day = _swap_pair(client, company_a)
    client.put(
        f"/api/v1/employees/{a}", headers=company_a.hr_headers, json={"reporting_manager_id": boss}
    )
    rows = _change(
        client, company_a.hr_headers, kind="swap", employee_id=a, date=day, other_employee_id=b
    )
    assert {r["status"] for r in rows} == {"pending"}
    # HR is not the approver under "manager"; the shift cell says so too.
    assert (
        _cell(_roster(client, company_a.hr_headers, day, day), a, day)["change"]["can_decide"]
        is False
    )
    hr = client.post(
        f"{CHANGES}/{rows[0]['id']}/decide", headers=company_a.hr_headers, json={"approve": True}
    )
    assert hr.status_code == 403
    mine = client.post(
        f"{CHANGES}/{rows[0]['id']}/decide", headers=boss_headers, json={"approve": True}
    )
    assert mine.status_code == 200, mine.text
    set_company_setting(db, company_a.company_id, shift__swap_approval="none")
    c, d, *_rest = _swap_pair(client, company_a)
    direct = _change(
        client,
        company_a.hr_headers,
        kind="swap",
        employee_id=c,
        date=_rest[-1],
        other_employee_id=d,
    )
    assert {r["status"] for r in direct} == {"applied"}


def test_V9_swap_and_change_rules(client, db: Session, company_a) -> None:
    a, b, early, late, day = _swap_pair(client, company_a)
    h = company_a.hr_headers

    def post(**body):
        payload = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in body.items()}
        return client.post(CHANGES, headers=h, json=payload)

    assert post(kind="swap", employee_id=a, date=day, other_employee_id=a).status_code == 422
    c = _create_employee(client, h)["id"]
    _override(client, company_a, c, day, early)
    assert post(kind="swap", employee_id=a, date=day, other_employee_id=c).status_code == 422
    yesterday = default_company_today() - timedelta(days=1)
    assert post(kind="assign", employee_id=a, date=yesterday, shift_id=early).status_code == 422
    assert (
        post(kind="assign", employee_id=a, date=day, shift_id=str(uuid.uuid4())).status_code == 404
    )
    set_company_setting(db, company_a.company_id, shift__swap_same_department=True)
    dept = client.post("/api/v1/departments", headers=h, json={"name": f"D {uuid.uuid4().hex[:5]}"})
    assert dept.status_code == 201, dept.text
    client.put(f"/api/v1/employees/{b}", headers=h, json={"department_id": dept.json()["id"]})
    assert post(kind="swap", employee_id=a, date=day, other_employee_id=b).status_code == 422
    set_company_setting(
        db,
        company_a.company_id,
        shift__swap_same_department=False,
        shift__roster_change_mode="immediate",
    )
    assert post(kind="swap", employee_id=a, date=day, other_employee_id=b).status_code == 201
    # A cell with a pending swap cannot be dragged again, and a draft is withdrawn.
    assert post(kind="assign", employee_id=a, date=day, shift_id=late).status_code == 409


def test_V10_export_per_mode(client, company_a) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a, "22:00", "06:00")
    day = _future(4)
    _override(client, company_a, emp, day, shift)
    params = {"from": day.isoformat(), "to": (day + timedelta(days=1)).isoformat()}

    def sheet(mode: str) -> list[list[str]]:
        resp = client.get(
            f"{ROSTER}/export", headers=company_a.hr_headers, params={**params, "mode": mode}
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("text/csv")
        return list(csv.reader(io.StringIO(resp.text)))

    listed = sheet("list")
    assert listed[0][:4] == ["Employee", "Code", "Date", "Shift"]
    mine = [r for r in listed[1:] if r[2] == day.isoformat() and r[5] == "06:00"]
    assert mine and mine[0][6] == "yes"
    roster = sheet("roster")
    assert roster[0][2:] == [day.isoformat(), (day + timedelta(days=1)).isoformat()]
    calendar = sheet("calendar")
    assert calendar[0] == ["Date", "Shift", "People"]
    assert any(r[0] == day.isoformat() for r in calendar[1:])
    bad = client.get(
        f"{ROSTER}/export", headers=company_a.hr_headers, params={**params, "mode": "pdf"}
    )
    assert bad.status_code == 422


def test_V11_scope_and_other_companies(client, db: Session, company_a, company_b) -> None:
    a, b, early, late, day = _swap_pair(client, company_a)
    other = _create_employee(client, company_b.hr_headers)["id"]
    for headers in (company_a.manager_headers, company_a.employee_headers):
        resp = client.post(
            CHANGES,
            headers=headers,
            json={"kind": "assign", "employee_id": a, "date": day.isoformat(), "shift_id": early},
        )
        assert resp.status_code == 403
    # Another company's employee, and another company's change: 404.
    resp = client.post(
        CHANGES,
        headers=company_a.hr_headers,
        json={"kind": "assign", "employee_id": other, "date": day.isoformat(), "shift_id": early},
    )
    assert resp.status_code == 404
    rows = _change(
        client, company_a.hr_headers, kind="swap", employee_id=a, date=day, other_employee_id=b
    )
    for method, url, body in (
        ("post", f"{CHANGES}/{rows[0]['id']}/decide", {"approve": True}),
        ("delete", f"{CHANGES}/{rows[0]['id']}", None),
    ):
        call = getattr(client, method)
        resp = call(url, headers=company_b.hr_headers, **({"json": body} if body else {}))
        assert resp.status_code == 404, (url, resp.text)
    seen = _roster(client, company_b.hr_headers, day, day)
    assert {r["employee_id"] for r in seen["rows"]}.isdisjoint({a, b})
    gone = client.delete(f"{CHANGES}/{rows[0]['id']}", headers=company_a.hr_headers)
    assert gone.status_code == 204
    assert _cell(_roster(client, company_a.hr_headers, day, day), b, day)["change"] is None


def test_V12_a_coming_day_is_planned_only_on_the_roster(client, company_a) -> None:
    """One way to plan a day: the direct HR override is for days already started (a
    correction for attendance and pay); a coming day goes through the roster's drafts."""
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a, "09:00", "17:00")
    url = f"{SHIFTS}/overrides"
    ahead = client.put(
        url,
        headers=company_a.hr_headers,
        json={"employee_id": emp, "date": _future(1).isoformat(), "shift_id": shift},
    )
    assert ahead.status_code == 422, ahead.text
    assert ahead.json()["error"]["details"]["field"] == "date"
    past = client.put(
        url,
        headers=company_a.hr_headers,
        json={"employee_id": emp, "date": _future(-3).isoformat(), "shift_id": shift},
    )
    assert past.status_code == 200, past.text
    today = client.put(
        url,
        headers=company_a.hr_headers,
        json={"employee_id": emp, "date": _future(0).isoformat(), "shift_id": None},
    )
    assert today.status_code == 200, today.text
