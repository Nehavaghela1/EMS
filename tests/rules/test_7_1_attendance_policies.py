"""Package 7.1 — attendance policies.

P1  HR keeps named policies: a penalty is 0, 0.5 or 1 day; an unknown group or leave
    type is 422; names are unique (409); managers and employees get 403.
P2  Settling a month turns late check-ins (after the shift start plus the grace, in the
    company's time zone), short days and missed punches into penalties by the policy's
    counts. Without a leave type to deduct from, a penalty is loss of pay.
P3  With a leave type, the penalty comes out of its balance first and only the rest is
    loss of pay. Settling again gives the leave back first, so nothing is taken twice.
P4  A group policy wins over the everyone-policy for its members; with no policy,
    nothing is settled.
P5  Settling is audited with counts and rate limited.
"""

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import AuditLog
from app.modules.time_leave.models import (
    Attendance,
    AttendanceStatus,
    EmployeeShift,
    LeaveBalance,
    LeaveType,
    Shift,
)
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp

URL = "/api/v1/attendance-policies"
UTC = __import__("datetime").timezone.utc


def _last_month() -> tuple[int, int, date]:
    first_this = utcnow().date().replace(day=1)
    first_last = (first_this - timedelta(days=1)).replace(day=1)
    return first_last.year, first_last.month, first_last


def _policy(client: TestClient, tenant: TenantContext, **fields) -> dict:
    body = {"name": f"P-{uuid.uuid4().hex[:6]}", **fields}
    resp = client.post(URL, headers=tenant.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _worker(client, db: Session, tenant: TenantContext, first: date):
    """An employee on a 09:30 shift (Asia/Kolkata, the default zone) with, in the month
    starting `first`: 3 late days, 1 on-time full day, 2 short days and 1 missed punch."""
    emp, _ = _emp(client, db, tenant, None, hire_date=(first - timedelta(days=60)).isoformat())
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    shift = Shift(
        company_id=tenant.company_id,
        name=f"Day {uuid.uuid4().hex[:6]}",
        start_time=time(9, 30),
        end_time=time(18, 30),
        break_minutes=60,
    )
    db.add(shift)
    db.flush()
    db.add(
        EmployeeShift(
            company_id=tenant.company_id,
            employee_id=emp.id,
            shift_id=shift.id,
            effective_from=first - timedelta(days=30),
        )
    )

    def day(n: int, utc_in: time, hours: str, status=AttendanceStatus.present):
        d = first + timedelta(days=n)
        db.add(
            Attendance(
                company_id=tenant.company_id,
                employee_id=emp.id,
                date=d,
                check_in=datetime.combine(d, utc_in, tzinfo=UTC),
                status=status,
                hours_worked=Decimal(hours),
            )
        )

    # 04:30 UTC = 10:00 IST: late. 03:50 UTC = 09:20 IST: on time.
    for n in (1, 2, 3):
        day(n, time(4, 30), "9")
    day(4, time(3, 50), "9")
    day(5, time(3, 50), "6")
    day(6, time(3, 50), "7")
    day(7, time(3, 50), "0", AttendanceStatus.mispunch)
    db.commit()
    return emp.id


def _settle(client, tenant, year, month):
    return client.post(
        f"{URL}/settle", headers=tenant.hr_headers, json={"year": year, "month": month}
    )


def test_P1_policies_and_their_checks(client, company_a):
    h = company_a.hr_headers
    made = _policy(client, company_a, late_marks_per_penalty=3, late_penalty_days="0.5")
    assert made["late_penalty_days"] == "0.5"
    for bad in (
        {"name": "Bad", "late_penalty_days": "0.3"},
        {"name": "Bad", "group_id": str(uuid.uuid4())},
        {"name": "Bad", "deduct_leave_type_id": str(uuid.uuid4())},
        {"name": "Bad", "late_grace_minutes": 300},
    ):
        assert client.post(URL, headers=h, json=bad).status_code == 422, bad
    assert client.post(URL, headers=h, json={"name": made["name"].upper()}).status_code == 409
    for other in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(URL, headers=other).status_code == 403
        assert client.post(URL, headers=other, json={"name": "X"}).status_code == 403
    changed = client.put(
        f"{URL}/{made['id']}", headers=h, json={"name": made["name"], "priority": 5}
    )
    assert changed.status_code == 200 and changed.json()["priority"] == 5
    assert client.delete(f"{URL}/{made['id']}", headers=h).status_code == 204
    assert all(p["id"] != made["id"] for p in client.get(URL, headers=h).json())


def test_P2_settling_a_month(client, db: Session, company_a):
    year, month, first = _last_month()
    emp_id = _worker(client, db, company_a, first)
    _policy(
        client,
        company_a,
        late_grace_minutes=15,
        late_marks_per_penalty=3,
        late_penalty_days="0.5",
        short_marks_per_penalty=2,
        short_penalty_days="1",
        missed_punch_penalty_days="0.5",
    )
    resp = _settle(client, company_a, year, month)
    assert resp.status_code == 200, resp.text
    mine = {p["kind"]: p for p in resp.json()["penalties"] if p["employee_id"] == str(emp_id)}
    assert (mine["late"]["marks"], mine["late"]["days"]) == (3, "0.5")
    assert mine["late"]["dates"] == [(first + timedelta(days=n)).isoformat() for n in (1, 2, 3)]
    assert (mine["short_hours"]["marks"], mine["short_hours"]["days"]) == (2, "1.0")
    assert (mine["missed_punch"]["marks"], mine["missed_punch"]["days"]) == (1, "0.5")
    assert all(p["lop_days"] == p["days"] and p["leave_days"] == "0.0" for p in mine.values())
    listed = client.get(
        f"{URL}/penalties?year={year}&month={month}&employee_id={emp_id}",
        headers=company_a.hr_headers,
    ).json()
    assert len(listed) == 3


def test_P3_leave_first_then_loss_of_pay(client, db: Session, company_a):
    year, month, first = _last_month()
    emp_id = _worker(client, db, company_a, first)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    casual = LeaveType(
        company_id=company_a.company_id,
        name=f"Casual {uuid.uuid4().hex[:4]}",
        code=f"C{uuid.uuid4().hex[:4]}",
        annual_allowance=Decimal("1.0"),
    )
    db.add(casual)
    db.commit()
    casual_id = casual.id
    _policy(
        client,
        company_a,
        late_marks_per_penalty=3,
        late_penalty_days="0.5",
        short_marks_per_penalty=2,
        short_penalty_days="1",
        missed_punch_penalty_days="0.5",
        deduct_leave_type_id=str(casual_id),
    )
    for _ in range(2):  # the second settlement must not take the leave twice
        body = _settle(client, company_a, year, month).json()
        mine = [p for p in body["penalties"] if p["employee_id"] == str(emp_id)]
        assert sum(Decimal(p["leave_days"]) for p in mine) == Decimal("1.0")
        assert sum(Decimal(p["lop_days"]) for p in mine) == Decimal("1.0")
        bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
        db.expire_all()
        balance = db.scalar(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == emp_id, LeaveBalance.leave_type_id == casual_id
            )
        )
        assert balance is not None and balance.used == Decimal("1.0")


def test_P4_which_policy_applies(client, db: Session, company_a):
    year, month, first = _last_month()
    assert _settle(client, company_a, year, month).json()["penalties"] == []  # no policy
    in_group = _worker(client, db, company_a, first)
    outside = _worker(client, db, company_a, first)
    group = client.post(
        "/api/v1/groups",
        headers=company_a.hr_headers,
        json={
            "name": f"G {uuid.uuid4().hex[:4]}",
            "match": "any",
            "members": [{"employee_id": str(in_group), "mode": "include"}],
        },
    )
    assert group.status_code == 201, group.text
    _policy(client, company_a, missed_punch_penalty_days="1")
    _policy(client, company_a, group_id=group.json()["id"], missed_punch_penalty_days="0.5")
    body = _settle(client, company_a, year, month).json()
    days = {p["employee_id"]: p["days"] for p in body["penalties"] if p["kind"] == "missed_punch"}
    assert days[str(in_group)] == "0.5"
    assert days[str(outside)] == "1.0"


def test_P5_audited_and_limited(client, db: Session, company_a, limits_on):
    year, month, _ = _last_month()
    _policy(client, company_a, missed_punch_penalty_days="1")
    assert _settle(client, company_a, year, month).status_code == 200
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    log = db.scalar(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.action == "ATTENDANCE_MONTH_SETTLED",
        )
    )
    assert log is not None and log.details["year"] == year and "penalties" in log.details
    codes = [_settle(client, company_a, year, month).status_code for _ in range(6)]
    assert 429 in codes
