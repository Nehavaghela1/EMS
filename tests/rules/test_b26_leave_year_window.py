"""B26: the leave tests' Monday-to-Friday window must work on every day of the year.

Before: ``_next_monday_through_friday()`` read the real date and stepped back a
week whenever the window crossed 1 January. In the last ten days of December
that put the window in the past, and 19 leave tests failed every year from about
22 to 31 December. A fixed April start would only move the gap to late March.

Now the helper makes the test company's leave year start on the 1st of the
current month, so the next Mon-Fri window is always in the future and inside
the current leave year. These tests pin the clock (``@pytest.mark.today``) to
the year-end and financial-year boundary dates and run the real API, and check
the window arithmetic against the app's own leave-year rule for every day of a
normal and a leap year.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.core.timezone import company_today
from app.modules.identity.models import LeaveYearType, UserRole
from app.modules.time_leave.service import LeaveService
from tests.conftest import TenantContext
from tests.integration.test_leaves import (
    _create_employee,
    _create_leave_type,
    _leave_year_starts_this_month,
    _link_user_to_employee,
    _next_mon_fri,
    _next_monday_through_friday,
)

# Year end (Fri 25 Dec, Mon 28 Dec, Sat 2 Jan) and the Indian financial-year
# boundary (Wed 31 Mar, Thu 1 Apr), where a fixed April start breaks.
BOUNDARY_DAYS = ["2026-12-25", "2026-12-28", "2027-01-02", "2027-03-31", "2027-04-01"]


@pytest.mark.parametrize(
    "day", [pytest.param(d, marks=pytest.mark.today(d), id=d) for d in BOUNDARY_DAYS]
)
def test_a_monday_to_friday_leave_applies_and_is_counted_on_boundary_days(
    day: str, client: TestClient, db: Session, company_a: TenantContext
):
    pinned = date.fromisoformat(day)
    # The pinned clock is the one the app reads, fixtures included.
    assert utcnow().date() == pinned
    assert company_today(db, company_a.company_id) == pinned

    employee = _create_employee(client, company_a.hr_headers)
    headers = _link_user_to_employee(db, company_a.company_id, employee["id"], UserRole.employee)
    leave_type = _create_leave_type(client, company_a.hr_headers, annual_allowance="10")
    year = _leave_year_starts_this_month(db, company_a)
    monday, friday = _next_mon_fri()
    assert pinned < monday, f"{day}: the window must be in the future, got {monday}"
    assert year == pinned.year

    applied = client.post(
        "/api/v1/leaves",
        headers=headers,
        json={
            "leave_type_id": leave_type["id"],
            "start_date": monday.isoformat(),
            "end_date": friday.isoformat(),
            "reason": "B26 boundary",
        },
    )
    assert applied.status_code == 201, f"{day}: {applied.text}"
    assert Decimal(str(applied.json()["total_days"])) == Decimal("5")

    approved = client.put(
        f"/api/v1/leaves/{applied.json()['id']}",
        headers=company_a.hr_headers,
        json={"status": "approved"},
    )
    assert approved.status_code == 200, f"{day}: {approved.text}"
    balances = client.get(
        f"/api/v1/leaves/balance/{employee['id']}?year={year}", headers=company_a.hr_headers
    )
    assert balances.status_code == 200, balances.text
    used = next(b["used"] for b in balances.json() if b["leave_type_id"] == leave_type["id"])
    assert Decimal(str(used)) == Decimal("5"), f"{day}: the leave must count in leave year {year}"


@pytest.mark.today("2026-12-28")
def test_the_helper_sets_the_leave_year_and_never_looks_back(db: Session, company_a: TenantContext):
    monday, friday = _next_monday_through_friday(db, company_a)
    # 28 Dec 2026 is a Monday: the next one is 4 Jan 2027, across the calendar
    # year. The old helper stepped back to 28 Dec, which is today: refused.
    assert (monday, friday) == (date(2027, 1, 4), date(2027, 1, 8))


def _leave_year(start_month: int, on: date) -> int:
    row = SimpleNamespace(
        leave_year_type=LeaveYearType.financial, leave_year_start_month=start_month
    )
    return LeaveService._leave_year(LeaveService.__new__(LeaveService), row, on)  # type: ignore[arg-type]


@pytest.mark.parametrize("year", [2027, 2028])  # 2028 is a leap year
def test_every_day_of_the_year_has_a_valid_window(year: int):
    """On every date the window, and the same window two weeks later (the
    notification tests apply a second leave a week on), is in the future and
    in today's leave year, by the app's own leave-year rule."""
    day = date(year, 1, 1)
    bad: list[str] = []
    while day.year == year:
        with time_machine.travel(datetime(day.year, day.month, day.day, 12, tzinfo=UTC)):
            monday, friday = _next_mon_fri()
        current = _leave_year(day.month, day)
        for weeks in (0, 1, 2):
            start = monday + timedelta(weeks=weeks)
            end = friday + timedelta(weeks=weeks)
            if not (
                day < start
                and start.isoweekday() == 1
                and _leave_year(day.month, start) == current
                and _leave_year(day.month, end) == current
            ):
                bad.append(f"{day} +{weeks}w: {start}..{end}")
        day += timedelta(days=1)
    assert bad == [], f"days with no valid window: {bad[:10]}"
