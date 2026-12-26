"""Package 25 phase 1, finding 5: the per-person attendance pay mode.

P1  HR sets an employee's pay mode on the employee record, and the month's loss of pay
    changes: a short day under hourly_prorata costs part of a day; under fixed, nothing.
P2  Provisional rule (BLOCKERS.md, B34): the explicit per-person value wins over the
    company setting and over a per-person settings override; cleared (null), the
    settings apply again.
P3  Only someone who may edit employees (HR) can set it; an employee cannot.
P4  The change is audited.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import UserRole
from app.modules.payroll.attendance_resolver import MonthAttendanceResolver
from app.modules.platform.models import AuditLog
from app.modules.time_leave.models import Attendance, AttendanceSource, AttendanceStatus
from tests.rules.test_5_4_payroll_runs import _month_back, _staff

EMP = "/api/v1/employees"
SETTINGS = "/api/v1/companies/me/settings"


def _short_day_month(db: Session, ctx, emp_id: str) -> tuple[date, date]:  # type: ignore[no-untyped-def]
    """Last month: every day present for 8 hours except one weekday worked 4 hours."""
    year, month = _month_back(1)
    start = date(year, month, 1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    short = next(d for d in (start + timedelta(days=i) for i in range(10)) if d.isoweekday() < 6)
    day = start
    while day <= end:
        db.add(
            Attendance(
                company_id=ctx.company_id,
                employee_id=uuid.UUID(emp_id),
                date=day,
                status=AttendanceStatus.present,
                source=AttendanceSource.web,
                worked_hours=Decimal("4.00") if day == short else Decimal("8.00"),
                span_hours=Decimal("4.00") if day == short else Decimal("8.00"),
            )
        )
        day += timedelta(days=1)
    db.commit()
    return start, end


def _lop(db: Session, ctx, emp_id: str, start: date, end: date) -> Decimal:  # type: ignore[no-untyped-def]
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.expire_all()
    emp = db.get(Employee, uuid.UUID(emp_id))
    return MonthAttendanceResolver(db, ctx.company_id).resolve(emp, start, end).lop_days


def _set_mode(client, ctx, emp_id: str, mode: str | None, headers=None):  # type: ignore[no-untyped-def]
    return client.put(
        f"{EMP}/{emp_id}", headers=headers or ctx.hr_headers, json={"attendance_pay_mode": mode}
    )


def _company_mode(client, ctx, mode: str) -> None:  # type: ignore[no-untyped-def]
    r = client.put(SETTINGS, headers=ctx.hr_headers, json={"values": {"attendance.pay_mode": mode}})
    assert r.status_code == 200, r.text


def test_P1_hr_sets_hourly_and_the_short_day_costs_half_a_day(client, db: Session, company_a):
    emp = _staff(client, db, company_a, None)
    start, end = _short_day_month(db, company_a, emp["id"])
    assert _lop(db, company_a, emp["id"], start, end) == Decimal("0")
    r = _set_mode(client, company_a, emp["id"], "hourly_prorata")
    assert r.status_code == 200, r.text
    assert r.json()["attendance_pay_mode"] == "hourly_prorata"
    assert _lop(db, company_a, emp["id"], start, end) == Decimal("0.5")


def test_P2_person_value_beats_company_setting_both_ways(client, db: Session, company_a):
    emp = _staff(client, db, company_a, None)
    start, end = _short_day_month(db, company_a, emp["id"])
    _company_mode(client, company_a, "hourly_prorata")
    assert _lop(db, company_a, emp["id"], start, end) == Decimal("0.5")  # setting applies
    assert _set_mode(client, company_a, emp["id"], "fixed").status_code == 200
    assert _lop(db, company_a, emp["id"], start, end) == Decimal("0")  # person wins
    assert _set_mode(client, company_a, emp["id"], None).status_code == 200
    assert _lop(db, company_a, emp["id"], start, end) == Decimal("0.5")  # cleared: setting


def test_P3_employee_cannot_set_own_pay_mode(client, db: Session, company_a):
    emp = _staff(client, db, company_a, None)
    r = _set_mode(client, company_a, emp["id"], "hourly_prorata", headers=emp["h"])
    assert r.status_code in (403, 404), r.text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.expire_all()
    assert db.get(Employee, uuid.UUID(emp["id"])).attendance_pay_mode is None


def test_P4_change_is_audited(client, db: Session, company_a):
    emp = _staff(client, db, company_a, None)
    assert _set_mode(client, company_a, emp["id"], "hourly_prorata").status_code == 200
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    rows = db.scalars(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.entity_id == uuid.UUID(emp["id"]),
            AuditLog.action == "EMPLOYEE_UPDATED",
        )
    ).all()
    assert any("attendance_pay_mode" in str(r.details) for r in rows), [r.details for r in rows]


def test_P5_bad_value_rejected(client, db: Session, company_a):
    emp = _staff(client, db, company_a, None, role=UserRole.employee)
    assert _set_mode(client, company_a, emp["id"], "per_minute").status_code == 422
