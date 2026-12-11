"""Package 7.2 — work calendars.

W1  HR keeps one work calendar per location: weekdays are 1 to 7 each once, Saturdays
    of the month 1 to 5, a weekend day cannot also be a half day, at least one day is
    worked (422); an unknown location is 422 and a second calendar for it 409; others 403.
W2  A location calendar decides its employees' days off: its weekend days, its listed
    Saturdays of the month, and half-day weekdays that count half in a leave.
W3  A shift with its own weekly offs overrides the location calendar.
W4  Without a calendar or shift weekly offs, the company weekend applies, as before.
"""

import uuid
from datetime import date, time, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import CompanyLocation
from app.modules.time_leave.models import EmployeeShift, Shift
from app.modules.time_leave.service import LeaveService
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp

URL = "/api/v1/work-calendars"


def _location(db: Session, tenant: TenantContext) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    loc = CompanyLocation(
        company_id=tenant.company_id,
        name=f"Site {uuid.uuid4().hex[:4]}",
        code=f"S{uuid.uuid4().hex[:4].upper()}",
        country="IN",
        is_active=True,
    )
    db.add(loc)
    db.commit()
    return loc.id


def _first_saturday(year: int, month: int) -> date:
    d = date(year, month, 1)
    return d + timedelta(days=(5 - d.weekday()) % 7)


def _count(db: Session, tenant: TenantContext, employee_id, start: date, end: date) -> Decimal:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    service = LeaveService(db)
    employee = db.get(Employee, employee_id)
    settings_row = service.settings_repo.get_by_company(tenant.company_id)
    return service._total_days(tenant.company_id, settings_row, None, start, end, False, employee)


def test_W1_one_calendar_per_location(client, db: Session, company_a):
    h = company_a.hr_headers
    loc = str(_location(db, company_a))
    ok = client.post(URL, headers=h, json={"name": "Pune", "location_id": loc, "weekend_days": [7]})
    assert ok.status_code == 201, ok.text
    assert (
        client.post(URL, headers=h, json={"name": "Again", "location_id": loc}).status_code == 409
    )
    for bad in (
        {"weekend_days": [8]},
        {"weekend_days": [6, 6]},
        {"weekend_days": [1, 2, 3, 4, 5, 6, 7]},
        {"saturday_off_weeks": [6]},
        {"weekend_days": [7], "half_day_weekdays": [7]},
        {"location_id": str(uuid.uuid4())},
    ):
        body = {"name": "Bad", "location_id": loc, **bad}
        assert client.post(URL, headers=h, json=body).status_code == 422, bad
    for other in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(URL, headers=other).status_code == 403
    put = client.put(
        f"{URL}/{ok.json()['id']}",
        headers=h,
        json={"name": "Pune", "location_id": loc, "weekend_days": [6, 7]},
    )
    assert put.status_code == 200 and put.json()["weekend_days"] == [6, 7]
    assert client.delete(f"{URL}/{ok.json()['id']}", headers=h).status_code == 204
    assert client.get(URL, headers=h).json() == []


def test_W2_location_calendar_decides(client, db: Session, company_a):
    loc = _location(db, company_a)
    client.post(
        URL,
        headers=company_a.hr_headers,
        json={
            "name": "Plant",
            "location_id": str(loc),
            "weekend_days": [7],
            "saturday_off_weeks": [2, 4],
            "half_day_weekdays": [6],
        },
    )
    emp, _ = _emp(client, db, company_a, None, location_id=str(loc))
    sat1 = _first_saturday(2030, 1)
    # Monday to Saturday of the first week: 5 full days and a half-day Saturday.
    assert _count(db, company_a, emp.id, sat1 - timedelta(days=5), sat1) == Decimal("5.5")
    # The second Saturday is off.
    sat2 = sat1 + timedelta(days=7)
    assert _count(db, company_a, emp.id, sat2 - timedelta(days=5), sat2) == Decimal("5")
    # Sunday is off.
    assert _count(db, company_a, emp.id, sat1, sat1 + timedelta(days=1)) == Decimal("0.5")


def test_W3_shift_offs_override_the_calendar(client, db: Session, company_a):
    loc = _location(db, company_a)
    client.post(
        URL,
        headers=company_a.hr_headers,
        json={"name": "Office", "location_id": str(loc), "weekend_days": [6, 7]},
    )
    emp, _ = _emp(client, db, company_a, None, location_id=str(loc))
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    shift = Shift(
        company_id=company_a.company_id,
        name=f"Retail {uuid.uuid4().hex[:4]}",
        start_time=time(10, 0),
        end_time=time(19, 0),
        weekend_days=[5],
    )
    db.add(shift)
    db.flush()
    db.add(
        EmployeeShift(
            company_id=company_a.company_id,
            employee_id=emp.id,
            shift_id=shift.id,
            effective_from=date(2029, 1, 1),
        )
    )
    db.commit()
    monday = date(2030, 1, 7)
    # Monday to Sunday: only Friday is off.
    assert _count(db, company_a, emp.id, monday, monday + timedelta(days=6)) == Decimal("6")


def test_W4_company_weekend_by_default(client, db: Session, company_a):
    emp, _ = _emp(client, db, company_a, None)
    monday = date(2030, 1, 7)
    assert _count(db, company_a, emp.id, monday, monday + timedelta(days=6)) == Decimal("5")


def test_W5_shift_weekly_offs_through_the_api(client, company_a):
    h = company_a.hr_headers
    made = client.post(
        "/api/v1/shifts",
        headers=h,
        json={
            "name": f"S {uuid.uuid4().hex[:4]}",
            "start_time": "09:00",
            "end_time": "18:00",
            "weekend_days": [5, 5],
        },
    )
    assert made.status_code == 422
    made = client.post(
        "/api/v1/shifts",
        headers=h,
        json={
            "name": f"S {uuid.uuid4().hex[:4]}",
            "start_time": "09:00",
            "end_time": "18:00",
            "weekend_days": [7, 5],
        },
    )
    assert made.status_code == 201, made.text
    assert made.json()["weekend_days"] == [5, 7]
    cleared = client.put(
        f"/api/v1/shifts/{made.json()['id']}", headers=h, json={"weekend_days": None}
    )
    assert cleared.status_code == 200 and cleared.json()["weekend_days"] is None
