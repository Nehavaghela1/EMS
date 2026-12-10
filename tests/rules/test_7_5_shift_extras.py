"""Phase 7 shift extras: margin, automatic check-out, assigning by department.

S1  With a shift margin, only hours inside [start - before, end + after] are payable;
    the day's hours and status follow them. Without a margin nothing changes.
S2  A check-in still open `auto_checkout_after_minutes` after the shift ended is closed
    at the shift end, with a system punch and a note; not before, and never for a shift
    without the setting.
S3  A shift is assigned to every active employee of a department at once; anyone who
    already has a shift on those dates is skipped and listed. Unknown department 404,
    other roles 403.
S4  The new shift fields are checked (0 to 720 minutes) and clear with null.

The clock is patched where a rule compares with now; dates are never typed against today.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import UserRole
from app.modules.time_leave.models import (
    Attendance,
    AttendancePunch,
    AttendanceStatus,
    EmployeeShift,
    PunchSource,
    Shift,
)
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_4_3_profile_changes import _headers

DAY = date(2030, 3, 5)  # a Tuesday; only stored and compared with other fixed times


def _shift(db: Session, tenant: TenantContext, employee_id, **fields) -> Shift:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    shift = Shift(
        company_id=tenant.company_id,
        name=f"Day {uuid.uuid4().hex[:6]}",
        start_time=time(9, 30),
        end_time=time(18, 30),
        **fields,
    )
    db.add(shift)
    db.flush()
    db.add(
        EmployeeShift(
            company_id=tenant.company_id,
            employee_id=employee_id,
            shift_id=shift.id,
            effective_from=DAY - timedelta(days=10),
        )
    )
    db.commit()
    return shift


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute), tzinfo=UTC)


def test_S1_margin_decides_payable_hours(client: TestClient, db: Session, company_a, monkeypatch):
    emp, user = _emp(client, db, company_a, UserRole.employee)
    # 09:30 to 18:30 IST with 30 minutes either side: 03:30 to 13:30 UTC is payable.
    _shift(db, company_a, emp.id, margin_before_minutes=30, margin_after_minutes=30)
    h = _headers(user, company_a)
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: _at(2, 0))
    assert client.post("/api/v1/attendance/check-in", headers=h).status_code == 201
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: _at(15, 30))
    out = client.post("/api/v1/attendance/check-out", headers=h)
    assert out.status_code in (200, 201), out.text
    assert Decimal(str(out.json()["hours_worked"])) == Decimal("10.00")
    assert out.json()["status"] == "present"

    # The same day without a margin keeps every worked hour.
    other, other_user = _emp(client, db, company_a, UserRole.employee)
    _shift(db, company_a, other.id)
    oh = _headers(other_user, company_a)
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: _at(2, 0))
    client.post("/api/v1/attendance/check-in", headers=oh)
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: _at(15, 30))
    plain = client.post("/api/v1/attendance/check-out", headers=oh)
    assert Decimal(str(plain.json()["hours_worked"])) == Decimal("13.50")


def _open(db: Session, tenant: TenantContext, employee_id) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    row = Attendance(
        company_id=tenant.company_id,
        employee_id=employee_id,
        date=DAY,
        check_in=_at(4, 0),
        status=AttendanceStatus.present,
    )
    db.add(row)
    db.commit()
    return row.id


def _run(db: Session, now: datetime, monkeypatch) -> int:
    """The hourly task itself, on the test session, at `now`."""
    from app.workers.tasks import attendance as task_module

    monkeypatch.setattr(task_module, "get_task_db_session", lambda: _NoClose(db))
    monkeypatch.setattr("app.core.time.utcnow", lambda: now)
    return task_module.auto_check_out_task()


class _NoClose:
    """The test session, kept open after the task's `close()`."""

    def __init__(self, db: Session):
        self._db = db

    def close(self) -> None:
        pass

    def __getattr__(self, name):
        return getattr(self._db, name)


def test_S2_automatic_check_out(client, db: Session, company_a, monkeypatch):
    emp, _ = _emp(client, db, company_a, None)
    _shift(db, company_a, emp.id, auto_checkout_after_minutes=60)
    row_id = _open(db, company_a, emp.id)
    never, _ = _emp(client, db, company_a, None)
    _shift(db, company_a, never.id)
    never_id = _open(db, company_a, never.id)

    # The shift ends 18:30 IST = 13:00 UTC; the wait ends 14:00 UTC.
    assert _run(db, _at(13, 30), monkeypatch) == 0
    assert _run(db, _at(14, 30), monkeypatch) == 1
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.expire_all()
    row = db.get(Attendance, row_id)
    assert row is not None and row.check_out == _at(13, 0)
    assert row.hours_worked == Decimal("9.00") and row.status == AttendanceStatus.present
    assert "Automatic check-out" in (row.notes or "")
    punch = db.scalar(select(AttendancePunch).where(AttendancePunch.attendance_id == row_id))
    assert punch is not None
    sources = {
        p.source
        for p in db.scalars(select(AttendancePunch).where(AttendancePunch.attendance_id == row_id))
    }
    assert PunchSource.system in sources
    untouched = db.get(Attendance, never_id)
    assert untouched is not None and untouched.check_out is None


def test_S3_assign_by_department(client, db: Session, company_a):
    h = company_a.hr_headers
    dept = client.post(
        "/api/v1/departments", headers=h, json={"name": f"Ops {uuid.uuid4().hex[:4]}"}
    ).json()
    a, _ = _emp(client, db, company_a, None, department_id=dept["id"])
    b, _ = _emp(client, db, company_a, None, department_id=dept["id"])
    busy, _ = _emp(client, db, company_a, None, department_id=dept["id"])
    _shift(db, company_a, busy.id)
    shift = client.post(
        "/api/v1/shifts",
        headers=h,
        json={"name": f"N {uuid.uuid4().hex[:4]}", "start_time": "22:00", "end_time": "06:00"},
    ).json()
    body = {"department_id": dept["id"], "effective_from": DAY.isoformat()}
    resp = client.post(f"/api/v1/shifts/{shift['id']}/assign-department", headers=h, json=body)
    assert resp.status_code == 200, resp.text
    assert sorted(resp.json()["assigned"]) == sorted([str(a.id), str(b.id)])
    assert resp.json()["skipped"] == [{"employee_id": str(busy.id), "reason": "has_a_shift"}]
    missing = {**body, "department_id": str(uuid.uuid4())}
    assert (
        client.post(
            f"/api/v1/shifts/{shift['id']}/assign-department", headers=h, json=missing
        ).status_code
        == 404
    )
    for other in (company_a.manager_headers, company_a.employee_headers):
        assert (
            client.post(
                f"/api/v1/shifts/{shift['id']}/assign-department", headers=other, json=body
            ).status_code
            == 403
        )


def test_S4_new_shift_fields(client, company_a):
    h = company_a.hr_headers
    base = {"name": f"M {uuid.uuid4().hex[:4]}", "start_time": "09:00", "end_time": "18:00"}
    assert (
        client.post(
            "/api/v1/shifts", headers=h, json={**base, "margin_before_minutes": 721}
        ).status_code
        == 422
    )
    made = client.post(
        "/api/v1/shifts",
        headers=h,
        json={**base, "margin_after_minutes": 45, "auto_checkout_after_minutes": 120},
    )
    assert made.status_code == 201, made.text
    assert (made.json()["margin_after_minutes"], made.json()["auto_checkout_after_minutes"]) == (
        45,
        120,
    )
    cleared = client.put(
        f"/api/v1/shifts/{made.json()['id']}", headers=h, json={"auto_checkout_after_minutes": None}
    )
    assert cleared.status_code == 200 and cleared.json()["auto_checkout_after_minutes"] is None
