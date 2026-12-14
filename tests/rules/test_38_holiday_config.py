"""WP38 — holidays per location, editing, optional holidays that can be taken, copy a year
(Spec "Holiday configuration (WP38)").

T1  Edit: HR replaces a holiday's fields; an employee gets 403; another company's holiday,
    department or location gives 404; the change is audited.
T2  A location holiday is a day off only for people at that location, in the leave day
    count and in payroll's working days.
T3  Taking an optional holiday makes it a day off for that person only; the yearly limit is
    the company setting (409 past it); the same holiday twice is 409.
T4  Refused: a passed holiday (422), a mandatory one (422), one for another department
    (404), a date with a leave request on it (409).
T5  Cancel: the owner or HR, before the day; another employee gets 404; the day stops being
    a day off; audited.
T6  An optional holiday someone took cannot be moved or made mandatory (409); a rename can.
T7  Copy a year: same day and month, skipping 29 February and holidays already there.
T8  HR lists who took what and may take one for an employee; an employee may not list
    (403) or act for someone else (404).
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import CompanyLocation, UserRole
from app.modules.platform.models import AuditLog
from app.modules.time_leave.service import LeaveService
from tests.rules.test_4_1_shifts import _create_employee, _link_user_to_employee
from tests.rules.test_8_1_run_gate import _pending_leave

HOL = "/api/v1/holidays"
SETTINGS = "/api/v1/companies/me/settings"
# Holidays are compared with today, so every date is computed: two years ahead is always
# in the future, and one calendar year keeps the yearly limit simple.
Y = utcnow().year + 2


def _location(db: Session, company_id: uuid.UUID) -> str:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    loc = CompanyLocation(
        company_id=company_id,
        name=f"L {uuid.uuid4().hex[:4]}",
        code=f"L{uuid.uuid4().hex[:4].upper()}",
        country="IN",
        is_active=True,
    )
    db.add(loc)
    db.commit()
    return str(loc.id)


def _holiday(client, ctx, day: date, **extra) -> dict:
    body = {"name": f"H {uuid.uuid4().hex[:4]}", "date": day.isoformat(), **extra}
    resp = client.post(HOL, headers=ctx.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _person(client, db, ctx, **fields) -> tuple[str, dict[str, str]]:
    emp = _create_employee(client, ctx.hr_headers, **fields)
    headers, _ = _link_user_to_employee(db, ctx.company_id, emp["id"], UserRole.employee)
    return emp["id"], headers


def _off_days(db: Session, ctx, emp_id: str, start: date, end: date) -> set[date]:
    """The dates in [start, end] that are not working days for the employee."""
    from app.modules.hr.models import Employee

    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    emp = db.get(Employee, uuid.UUID(emp_id))
    working = set(
        LeaveService(db).working_dates(ctx.company_id, emp.department_id, start, end, emp)
    )
    return {start + timedelta(days=i) for i in range((end - start).days + 1)} - working


def _limit(client, ctx, n: int) -> None:
    resp = client.put(
        SETTINGS,
        headers=ctx.hr_headers,
        json={"values": {"leave.optional_holidays_per_year": n}},
    )
    assert resp.status_code == 200, resp.text


def _wednesday(month: int) -> date:
    """A weekday, so only the holiday can make it a day off."""
    d = date(Y, month, 10)
    return d + timedelta(days=(2 - d.weekday()) % 7)


def _actions(db: Session, ctx, entity_id: str) -> list[str]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    return list(
        db.scalars(
            select(AuditLog.action).where(
                AuditLog.company_id == ctx.company_id,
                AuditLog.entity_id == uuid.UUID(entity_id),
            )
        )
    )


def test_T1_edit(client, db: Session, company_a, company_b):
    h = _holiday(client, company_a, _wednesday(3))
    loc = _location(db, company_a.company_id)
    body = {
        "name": "Founders Day",
        "date": _wednesday(4).isoformat(),
        "description": "Office closed",
        "applies_to_location_id": loc,
    }
    resp = client.put(f"{HOL}/{h['id']}", headers=company_a.hr_headers, json=body)
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert (out["name"], out["date"], out["description"], out["applies_to_location_id"]) == (
        "Founders Day",
        _wednesday(4).isoformat(),
        "Office closed",
        loc,
    )
    assert (
        client.put(f"{HOL}/{h['id']}", headers=company_a.employee_headers, json=body).status_code
        == 403
    )
    assert (
        client.put(f"{HOL}/{h['id']}", headers=company_b.hr_headers, json=body).status_code == 404
    )
    other_loc = _location(db, company_b.company_id)
    resp = client.put(
        f"{HOL}/{h['id']}",
        headers=company_a.hr_headers,
        json={**body, "applies_to_location_id": other_loc},
    )
    assert resp.status_code == 404
    assert "HOLIDAY_UPDATED" in _actions(db, company_a, h["id"])


def test_T2_location_holiday_only_for_that_location(client, db: Session, company_a):
    here = _location(db, company_a.company_id)
    there = _location(db, company_a.company_id)
    day = _wednesday(5)
    _holiday(client, company_a, day, applies_to_location_id=here)
    at_here, _ = _person(client, db, company_a, location_id=here)
    at_there, _ = _person(client, db, company_a, location_id=there)
    assert day in _off_days(db, company_a, at_here, day, day)
    assert day not in _off_days(db, company_a, at_there, day, day)


def test_T3_take_optional_and_the_yearly_limit(client, db: Session, company_a):
    _limit(client, company_a, 1)
    first = _holiday(client, company_a, _wednesday(6), is_optional=True)
    second = _holiday(client, company_a, _wednesday(7), is_optional=True)
    me, headers = _person(client, db, company_a)
    other, _ = _person(client, db, company_a)

    assert _wednesday(6) not in _off_days(db, company_a, me, _wednesday(6), _wednesday(6))
    resp = client.post(f"{HOL}/{first['id']}/take", headers=headers, json={})
    assert resp.status_code == 201, resp.text
    assert _wednesday(6) in _off_days(db, company_a, me, _wednesday(6), _wednesday(6))
    assert _wednesday(6) not in _off_days(db, company_a, other, _wednesday(6), _wednesday(6))

    again = client.post(f"{HOL}/{first['id']}/take", headers=headers, json={})
    assert again.status_code == 409
    over = client.post(f"{HOL}/{second['id']}/take", headers=headers, json={})
    assert over.status_code == 409
    assert "All 1 optional holidays" in over.json()["error"]["message"]

    mine = client.get(f"{HOL}/optional", headers=headers, params={"year": Y}).json()
    assert (mine["allowed"], mine["used"]) == (1, 1)
    taken = {i["holiday"]["id"]: i["taken"] for i in mine["holidays"]}
    assert taken[first["id"]] is True and taken[second["id"]] is False
    assert "OPTIONAL_HOLIDAY_TAKEN" in _actions(db, company_a, resp.json()["id"])


def test_T4_refused_cases(client, db: Session, company_a):
    from app.modules.hr.models import Employee

    me, headers = _person(client, db, company_a)
    past = _holiday(client, company_a, utcnow().date() - timedelta(days=10), is_optional=True)
    resp = client.post(f"{HOL}/{past['id']}/take", headers=headers, json={})
    assert resp.status_code == 422
    mandatory = _holiday(client, company_a, _wednesday(8))
    assert client.post(f"{HOL}/{mandatory['id']}/take", headers=headers, json={}).status_code == 422
    dept = client.post(
        "/api/v1/departments",
        headers=company_a.hr_headers,
        json={"name": f"D {uuid.uuid4().hex[:4]}"},
    ).json()["id"]
    theirs = _holiday(
        client, company_a, _wednesday(9), is_optional=True, applies_to_department_id=dept
    )
    assert client.post(f"{HOL}/{theirs['id']}/take", headers=headers, json={}).status_code == 404

    # A leave request on the date: _pending_leave puts it on the 11th day of the month.
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.get(Employee, uuid.UUID(me)) is not None
    _pending_leave(db, company_a, me, Y, 10)
    clash = _holiday(client, company_a, date(Y, 10, 11), is_optional=True)
    resp = client.post(f"{HOL}/{clash['id']}/take", headers=headers, json={})
    assert resp.status_code == 409


def test_T5_cancel(client, db: Session, company_a, company_b):
    h = _holiday(client, company_a, _wednesday(11), is_optional=True)
    me, headers = _person(client, db, company_a)
    _, someone_else = _person(client, db, company_a)
    claim = client.post(f"{HOL}/{h['id']}/take", headers=headers, json={}).json()["id"]
    url = f"{HOL}/optional/claims/{claim}"
    assert client.delete(url, headers=someone_else).status_code == 404
    assert client.delete(url, headers=company_b.hr_headers).status_code == 404
    assert client.delete(url, headers=headers).status_code == 204
    assert _wednesday(11) not in _off_days(db, company_a, me, _wednesday(11), _wednesday(11))
    assert "OPTIONAL_HOLIDAY_CANCELLED" in _actions(db, company_a, claim)
    # Taken again after a cancel, and HR may cancel it.
    claim = client.post(f"{HOL}/{h['id']}/take", headers=headers, json={}).json()["id"]
    assert (
        client.delete(f"{HOL}/optional/claims/{claim}", headers=company_a.hr_headers).status_code
        == 204
    )


def test_T6_taken_optional_holiday_is_protected(client, db: Session, company_a):
    h = _holiday(client, company_a, _wednesday(12), is_optional=True)
    _, headers = _person(client, db, company_a)
    assert client.post(f"{HOL}/{h['id']}/take", headers=headers, json={}).status_code == 201
    base = {"name": h["name"], "date": h["date"], "is_optional": True}
    url = f"{HOL}/{h['id']}"
    hr = company_a.hr_headers
    moved = client.put(url, headers=hr, json={**base, "date": _wednesday(1).isoformat()})
    assert moved.status_code == 409
    assert client.put(url, headers=hr, json={**base, "is_optional": False}).status_code == 409
    assert client.put(url, headers=hr, json={**base, "name": "Renamed"}).status_code == 200


def test_T7_copy_a_year(client, db: Session, company_a):
    src, dst = Y + 10, Y + 11
    _holiday(client, company_a, date(src, 1, 26), name="Republic")
    _holiday(client, company_a, date(src, 8, 15), name="Independence", is_optional=True)
    if date(src, 1, 1).year % 4 == 0:  # pragma: no cover - depends on the year
        _holiday(client, company_a, date(src, 2, 29), name="Leap")
    _holiday(client, company_a, date(dst, 1, 26), name="Already there")
    resp = client.post(
        f"{HOL}/copy-year", headers=company_a.hr_headers, json={"from_year": src, "to_year": dst}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["copied"] == 1
    got = {
        (h["date"], h["is_optional"])
        for h in client.get(HOL, headers=company_a.hr_headers, params={"year": dst}).json()
    }
    assert (date(dst, 8, 15).isoformat(), True) in got
    assert (
        client.post(
            f"{HOL}/copy-year",
            headers=company_a.employee_headers,
            json={"from_year": src, "to_year": dst},
        ).status_code
        == 403
    )


def test_T8_hr_view_and_acting_for_someone(client, db: Session, company_a):
    h = _holiday(client, company_a, _wednesday(2), is_optional=True)
    target, _ = _person(client, db, company_a, first_name="Asha")
    _, headers = _person(client, db, company_a)
    resp = client.post(f"{HOL}/{h['id']}/take", headers=headers, json={"employee_id": target})
    assert resp.status_code == 404
    resp = client.post(
        f"{HOL}/{h['id']}/take", headers=company_a.hr_headers, json={"employee_id": target}
    )
    assert resp.status_code == 201, resp.text
    rows = client.get(f"{HOL}/optional/claims", headers=company_a.hr_headers, params={"year": Y})
    assert rows.status_code == 200
    assert [r["employee_id"] for r in rows.json() if r["holiday_id"] == h["id"]] == [target]
    assert (
        client.get(f"{HOL}/optional/claims", headers=headers, params={"year": Y}).status_code == 403
    )
