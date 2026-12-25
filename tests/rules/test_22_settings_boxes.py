"""Package 22 — settings boxes 5 (Attendance), 6 (Shift), 7 (Leave) and 13 (Calendar).

B1  The catalogue: box 5 has 8 settings, box 6 has 10, box 7 has 4, box 13 has 3; the
    calendar's birthday and anniversary rows declare their privacy dependency (S68), and
    every new choice names its consequence (S67).
B2  attendance.regularization_max_age_days: a correction older than the limit is refused.
B3  attendance.regularizations_per_month: the next request for a full month is refused.
B4  attendance.missed_punch_pay: a missed punch costs nothing, half or a whole day of LOP,
    read by the pay run's resolver (the report shows the same figure).
B5  leave.backdate_days: an employee may apply that many days back, no further.
B6  leave.half_day: "whole days only" refuses a half-day request.
B7  calendar.*: how far ahead celebrations look, and leaving birthdays or anniversaries out.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.settings_catalogue import SETTINGS
from app.core.time import utcnow
from app.modules.identity.models import UserRole
from app.modules.time_leave.models import AttendanceStatus
from tests.conftest import TenantContext
from tests.rules.test_4_2_punch import _create_employee, _link_user_to_employee
from tests.rules.test_4_3_regularization import _record, _request
from tests.rules.test_4_6_leaves import _apply, _leave_type
from tests.rules.test_5_4_payroll_runs import _days_of, _fill, _mark, _month_back
from tests.settings_helpers import set_company_setting

D = Decimal
NEW_KEYS = (
    "attendance.regularization_max_age_days",
    "attendance.regularizations_per_month",
    "attendance.missed_punch_pay",
    "leave.backdate_days",
    "leave.half_day",
    "calendar.celebration_days_ahead",
    "calendar.birthdays",
    "calendar.anniversaries",
)


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch: pytest.MonkeyPatch):
    target = tmp_path / "regularizations"
    target.mkdir()
    monkeypatch.setattr(
        "app.modules.time_leave.router.get_regularizations_upload_dir", lambda: str(target)
    )


def _person(client, db: Session, ctx: TenantContext, **extra) -> tuple[str, dict[str, str]]:
    emp = _create_employee(client, ctx.hr_headers, **extra)
    headers, _ = _link_user_to_employee(db, ctx.company_id, emp["id"], UserRole.employee)
    return emp["id"], headers


# --- B1 ---------------------------------------------------------------------------------


def test_B1_box_counts_dependencies_and_consequences() -> None:
    counts: dict[str, int] = {}
    for spec in SETTINGS.values():
        counts[spec.box] = counts.get(spec.box, 0) + 1
    assert (counts["attendance"], counts["shift"], counts["leave"], counts["calendar"]) == (
        8,
        10,
        4,
        3,
    )
    assert SETTINGS["calendar.birthdays"].depends_on == "privacy.birthday"
    assert SETTINGS["calendar.anniversaries"].depends_on == "privacy.work_anniversary"
    for key in NEW_KEYS:
        spec = SETTINGS[key]
        assert set(spec.consequence) == set(spec.choices), key
        assert all(text.strip() for text in spec.consequence.values()), key


# --- B2 / B3 ----------------------------------------------------------------------------


def test_B2_regularization_age_limit(client, db: Session, company_a) -> None:
    emp, h = _person(client, db, company_a)
    old = _record(db, company_a, emp, days_ago=10)
    set_company_setting(db, company_a.company_id, attendance__regularization_max_age_days="7")
    refused = _request(client, h, old, days_ago=10)
    assert refused.status_code == 422, refused.text
    assert "older than 7 days" in refused.json()["error"]["message"]
    set_company_setting(db, company_a.company_id, attendance__regularization_max_age_days="15")
    assert _request(client, h, old, days_ago=10).status_code == 201


def test_B3_regularizations_per_month(client, db: Session, company_a) -> None:
    emp, h = _person(client, db, company_a)
    set_company_setting(db, company_a.company_id, attendance__regularizations_per_month="1")
    # Two days of the same month, a few days back (both inside the default 30-day window).
    first_ago = next(n for n in range(2, 9) if (utcnow().date() - timedelta(days=n)).day > 2)
    a = _record(db, company_a, emp, days_ago=first_ago)
    b = _record(db, company_a, emp, days_ago=first_ago + 1)
    assert _request(client, h, a, days_ago=first_ago).status_code == 201
    refused = _request(client, h, b, days_ago=first_ago + 1)
    assert refused.status_code == 422, refused.text
    set_company_setting(db, company_a.company_id, attendance__regularizations_per_month="0")
    assert _request(client, h, b, days_ago=first_ago + 1).status_code == 201


# --- B4 ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rule", "lop"), [("not_deducted", "0"), ("half_day", "0.5"), ("full_day", "1")]
)
def test_B4_missed_punch_pay(client, db: Session, company_a, rule: str, lop: str) -> None:
    year, month = _month_back(1)
    emp = _create_employee(client, company_a.hr_headers)
    day = next(d for d in _days_of(year, month) if d.isoweekday() < 6)
    _fill(db, company_a, emp["id"], year, month, skip={day})
    _mark(db, company_a, emp["id"], day, AttendanceStatus.mispunch)
    set_company_setting(db, company_a.company_id, attendance__missed_punch_pay=rule)
    report = client.get(
        "/api/v1/attendance/report",
        headers=company_a.hr_headers,
        params={"year": year, "month": month, "limit": 200},
    )
    assert report.status_code == 200, report.text
    row = next(r for r in report.json()["rows"] if r["employee_id"] == emp["id"])
    assert D(row["totals"]["lop"]) == D(lop)
    cell = next(c for c in row["cells"] if c["date"] == day.isoformat())
    assert (cell["code"], D(cell["lop"])) == ("MP", D(lop))


# --- B5 / B6 ----------------------------------------------------------------------------


def test_B5_backdated_leave(client, db: Session, company_a) -> None:
    _, h = _person(client, db, company_a)
    lt = _leave_type(client, company_a.hr_headers)["id"]
    today = utcnow().date()
    back = next(
        today - timedelta(days=n) for n in (1, 2, 3) if (today - timedelta(days=n)).isoweekday() < 6
    )
    assert (
        _apply(client, h, lt, back, back).status_code == 400
    )  # LeaveValidationError: the existing past-date rule
    set_company_setting(db, company_a.company_id, leave__backdate_days="3")
    ok = _apply(client, h, lt, back, back)
    assert ok.status_code == 201, ok.text
    five_back = today - timedelta(days=5)
    refused = _apply(client, h, lt, five_back, five_back)
    assert refused.status_code == 400
    assert "at most 3 days back" in refused.json()["error"]["message"]


def test_B6_whole_days_only(client, db: Session, company_a) -> None:
    _, h = _person(client, db, company_a)
    lt = _leave_type(client, company_a.hr_headers)["id"]
    day = utcnow().date() + timedelta(days=14)
    while day.isoweekday() >= 6:
        day += timedelta(days=1)
    set_company_setting(db, company_a.company_id, leave__half_day="not_allowed")
    refused = _apply(client, h, lt, day, day, is_half_day=True)
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["field"] == "is_half_day"
    set_company_setting(db, company_a.company_id, leave__half_day="allowed")
    assert _apply(client, h, lt, day, day, is_half_day=True).status_code == 201


# --- B7 ---------------------------------------------------------------------------------


def test_B7_celebrations_window_and_visibility(client, db: Session, company_a) -> None:
    today = utcnow().date()
    soon = today + timedelta(days=10)
    hired = soon.replace(year=soon.year - 3) if not (soon.month == 2 and soon.day == 29) else None
    if hired is None:  # a leap day: use the next day instead
        soon += timedelta(days=1)
        hired = soon.replace(year=soon.year - 3)
    name = f"Cel{uuid.uuid4().hex[:6]}"
    _create_employee(client, company_a.hr_headers, first_name=name, hire_date=hired.isoformat())

    def names(**params) -> set[str]:
        resp = client.get(
            "/api/v1/people/celebrations", headers=company_a.hr_headers, params=params
        )
        assert resp.status_code == 200, resp.text
        return {c["full_name"].split()[0] for c in resp.json() if c["kind"] == "anniversary"}

    assert name not in names()  # default: 7 days ahead
    set_company_setting(db, company_a.company_id, calendar__celebration_days_ahead="14")
    assert name in names()
    set_company_setting(db, company_a.company_id, calendar__anniversaries="hidden")
    assert name not in names()
    assert name not in names(days=31)
