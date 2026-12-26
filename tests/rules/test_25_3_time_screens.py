"""Package 25 phase 3, time_leave (finding 26): the backend the new screens rely on.

Rules:
1. A roster day decided by a day override carries that override's id, so the screen can
   clear the correction; other days carry none.
2. A correction (day override) of a past day can be cleared, and the roster then falls back
   to the regular rule.
3. A coming day is never cleared directly: it changes on the roster (drafts and publish),
   the same one way set_override already enforces (422).
4. A day in a month whose regular payroll is paid (and not unlocked) can be neither corrected
   nor cleared (409): shift pay was paid on it.
"""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.identity.models import User, UserRole
from app.modules.time_leave.models import ShiftDayOverride
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_4_1_shifts import _create_employee
from tests.rules.test_4_3_regularization import _record
from tests.rules.test_prod_readiness_p import _create_paid_run

SHIFTS = "/api/v1/shifts"


def _shift(client: TestClient, ctx: TenantContext) -> str:
    resp = client.post(
        SHIFTS,
        headers=ctx.hr_headers,
        json={"name": f"S {uuid.uuid4().hex[:6]}", "start_time": "09:00", "end_time": "18:00"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _cell(client: TestClient, ctx: TenantContext, emp: str, day: object) -> dict:
    iso = day.isoformat()  # type: ignore[attr-defined]
    resp = client.get(f"{SHIFTS}/roster", headers=ctx.hr_headers, params={"from": iso, "to": iso})
    assert resp.status_code == 200, resp.text
    row = next(r for r in resp.json()["rows"] if r["employee_id"] == emp)
    return next(c for c in row["days"] if c["date"] == iso)


def test_a_past_correction_is_named_on_the_roster_and_can_be_cleared(
    client: TestClient, company_a: TenantContext
) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a)
    day = default_company_today() - timedelta(days=2)

    assert _cell(client, company_a, emp, day)["override_id"] is None
    put = client.put(
        f"{SHIFTS}/overrides",
        headers=company_a.hr_headers,
        json={"employee_id": emp, "date": day.isoformat(), "shift_id": shift},
    )
    assert put.status_code == 200, put.text

    cell = _cell(client, company_a, emp, day)
    assert cell["source"] == "override"
    assert cell["override_id"] == put.json()["id"]

    gone = client.delete(f"{SHIFTS}/overrides/{cell['override_id']}", headers=company_a.hr_headers)
    assert gone.status_code == 204, gone.text
    after = _cell(client, company_a, emp, day)
    assert after["source"] != "override"
    assert after["override_id"] is None


def test_a_coming_day_is_not_cleared_directly(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    row = ShiftDayOverride(
        company_id=company_a.company_id,
        employee_id=uuid.UUID(emp),
        date=default_company_today() + timedelta(days=5),
        shift_id=None,
    )
    db.add(row)
    db.commit()

    resp = client.delete(f"{SHIFTS}/overrides/{row.id}", headers=company_a.hr_headers)
    assert resp.status_code == 422, resp.text
    assert "roster" in resp.text.lower()


def test_a_paid_month_cannot_be_corrected_or_cleared(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a)
    day = (default_company_today().replace(day=1) - timedelta(days=1)).replace(day=10)

    put = client.put(
        f"{SHIFTS}/overrides",
        headers=company_a.hr_headers,
        json={"employee_id": emp, "date": day.isoformat(), "shift_id": shift},
    )
    assert put.status_code == 200, put.text

    hr_user = (
        db.query(User)
        .filter(User.company_id == company_a.company_id, User.role == UserRole.hr_admin)
        .first()
    )
    assert hr_user is not None
    _create_paid_run(db, company_a.company_id, hr_user.id, day.month, day.year)

    again = client.put(
        f"{SHIFTS}/overrides",
        headers=company_a.hr_headers,
        json={"employee_id": emp, "date": day.isoformat(), "shift_id": None},
    )
    assert again.status_code == 409, again.text
    gone = client.delete(f"{SHIFTS}/overrides/{put.json()['id']}", headers=company_a.hr_headers)
    assert gone.status_code == 409, gone.text


# 5. The current-shift reply names its assignment, so HR can end it from the profile.
# 6. Ending (or moving the end of) an assignment may not change a day in a paid payroll
#    month (409); ending it from today on is fine.


def _assign(client: TestClient, ctx: TenantContext, shift: str, emp: str, start: object) -> dict:
    resp = client.post(
        f"{SHIFTS}/{shift}/assign",
        headers=ctx.hr_headers,
        json={"employee_id": emp, "effective_from": start.isoformat()},  # type: ignore[attr-defined]
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_the_current_shift_names_its_assignment_and_can_be_ended(
    client: TestClient, company_a: TenantContext
) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a)
    today = default_company_today()
    made = _assign(client, company_a, shift, emp, today - timedelta(days=3))

    current = client.get(f"{SHIFTS}/assigned/{emp}", headers=company_a.hr_headers)
    assert current.status_code == 200, current.text
    assert current.json()["assignment_id"] == made["id"]

    end = client.put(
        f"{SHIFTS}/assignments/{made['id']}",
        headers=company_a.hr_headers,
        json={"effective_to": today.isoformat()},
    )
    assert end.status_code == 200, end.text
    assert end.json()["effective_to"] == today.isoformat()


def test_an_assignment_end_cannot_reach_into_a_paid_month(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a)
    today = default_company_today()
    last_month_day = today.replace(day=1) - timedelta(days=20)
    made = _assign(client, company_a, shift, emp, last_month_day - timedelta(days=5))

    hr_user = (
        db.query(User)
        .filter(User.company_id == company_a.company_id, User.role == UserRole.hr_admin)
        .first()
    )
    assert hr_user is not None
    _create_paid_run(
        db, company_a.company_id, hr_user.id, last_month_day.month, last_month_day.year
    )

    back = client.put(
        f"{SHIFTS}/assignments/{made['id']}",
        headers=company_a.hr_headers,
        json={"effective_to": last_month_day.isoformat()},
    )
    assert back.status_code == 409, back.text
    ok = client.put(
        f"{SHIFTS}/assignments/{made['id']}",
        headers=company_a.hr_headers,
        json={"effective_to": today.isoformat()},
    )
    assert ok.status_code == 200, ok.text
    # An assignment that already has an end cannot be pulled back into the paid month either.
    again = client.put(
        f"{SHIFTS}/assignments/{made['id']}",
        headers=company_a.hr_headers,
        json={"effective_to": last_month_day.isoformat()},
    )
    assert again.status_code == 409, again.text


# 7. HR's direct correction of an attendance day (the attendance screen's "Correct" action)
#    must carry a reason: the reason is what the audit row keeps. A blank one is refused.


def test_an_hr_attendance_correction_needs_a_reason(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    emp = _create_employee(client, company_a.hr_headers)["id"]
    att = _record(db, company_a, emp)
    blank = client.put(
        f"/api/v1/attendance/{att}", headers=company_a.hr_headers, json={"reason": "   "}
    )
    assert blank.status_code == 422, blank.text
    ok = client.put(
        f"/api/v1/attendance/{att}",
        headers=company_a.hr_headers,
        json={"reason": "Badge reader was down", "status": "present"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "present"


# 8. HR's penalties list (attendance policies screen) names each person, so the screen
#    can show who was penalised without a second lookup per row.


def test_the_penalties_list_names_each_employee(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    from tests.rules.test_7_1_attendance_policies import (
        _last_month,
        _policy,
        _settle,
        _worker,
    )

    year, month, first = _last_month()
    emp_id = _worker(client, db, company_a, first)
    _policy(client, company_a, missed_punch_penalty_days="0.5")
    assert _settle(client, company_a, year, month).status_code == 200
    listed = client.get(
        f"/api/v1/attendance-policies/penalties?year={year}&month={month}&employee_id={emp_id}",
        headers=company_a.hr_headers,
    )
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert rows, "the worker has a missed punch, so a penalty is expected"
    emp = client.get(f"/api/v1/employees/{emp_id}", headers=company_a.hr_headers).json()
    assert {r["employee_name"] for r in rows} == {
        " ".join(p for p in (emp["first_name"], emp["last_name"]) if p)
    }
    assert {r["employee_code"] for r in rows} == {emp["employee_code"]}


def test_only_the_days_that_change_are_checked_against_paid_months(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    """Two months ago is open, last month is paid. Moving an end inside two months ago
    changes no paid day (200); moving it into last month does (409)."""
    emp = _create_employee(client, company_a.hr_headers)["id"]
    shift = _shift(client, company_a)
    today = default_company_today()
    last_month_day = today.replace(day=1) - timedelta(days=20)
    two_months_day = last_month_day.replace(day=1) - timedelta(days=20)
    made = _assign(client, company_a, shift, emp, two_months_day - timedelta(days=5))
    hr_user = (
        db.query(User)
        .filter(User.company_id == company_a.company_id, User.role == UserRole.hr_admin)
        .first()
    )
    assert hr_user is not None
    url = f"{SHIFTS}/assignments/{made['id']}"
    h = company_a.hr_headers
    assert (
        client.put(url, headers=h, json={"effective_to": two_months_day.isoformat()}).status_code
        == 200
    )
    _create_paid_run(
        db, company_a.company_id, hr_user.id, last_month_day.month, last_month_day.year
    )

    earlier = two_months_day - timedelta(days=2)
    inside = client.put(url, headers=h, json={"effective_to": earlier.isoformat()})
    assert inside.status_code == 200, inside.text
    into_paid = client.put(url, headers=h, json={"effective_to": last_month_day.isoformat()})
    assert into_paid.status_code == 409, into_paid.text
