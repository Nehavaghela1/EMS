"""Package 25 phase 1, finding 7: a leave type's money fields, set by the company, decide pay.

T1  is_encashable decides the full-and-final leave encashment: on, the unused days are paid
    at a day's basic; switched off on the leave-type screen, nothing is paid.
T2  is_paid decides loss of pay: an approved day of an unpaid type is a day of loss of pay,
    the same day of a paid type is not.
T3  A company creates its own leave type (not only the registration preset) and its days a
    year become the new balance.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.timezone import company_today
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.payroll.attendance_resolver import MonthAttendanceResolver
from app.modules.time_leave.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Leave,
    LeaveBalance,
    LeaveStatus,
)
from tests.rules.test_5_4_payroll_runs import _month_back, _staff, _structure

TYPES = "/api/v1/leave-types"


def _type(client, ctx, **over):  # type: ignore[no-untyped-def]
    code = over.pop("code", "T" + uuid.uuid4().hex[:6].upper())
    body = {"name": f"Type {code}", "code": code, "annual_allowance": "10", **over}
    r = client.post(TYPES, headers=ctx.hr_headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _balance(db: Session, ctx, emp_id: str, type_id: str, days: str) -> None:  # type: ignore[no-untyped-def]
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.add(
        LeaveBalance(
            company_id=ctx.company_id,
            employee_id=uuid.UUID(emp_id),
            leave_type_id=uuid.UUID(type_id),
            year=company_today(db, ctx.company_id).year,
            opening_balance=Decimal("0"),
            allocated=Decimal(days),
            used=Decimal("0"),
            encashed=Decimal("0"),
        )
    )
    db.commit()


def _fnf(client, ctx, emp_id: str) -> dict:  # type: ignore[no-untyped-def]
    r = client.get(f"/api/v1/employees/{emp_id}/fnf", headers=ctx.hr_headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_T1_encashable_decides_the_fnf_encashment(client, db: Session, company_a):
    emp = _staff(client, db, company_a, _structure(client, company_a.hr_headers))
    lt = _type(client, company_a, is_encashable=True)
    _balance(db, company_a, emp["id"], lt["id"], "10")
    on = _fnf(client, company_a, emp["id"])
    assert Decimal(str(on["encashable_leave_days"])) == Decimal("10")
    amount = Decimal(str(on["leave_encashment_amount"]))
    assert amount > 0
    # Ten days at one day's basic, rounded half up to the paisa.
    assert amount == (amount / 10).quantize(Decimal("0.01")) * 10

    r = client.put(
        f"{TYPES}/{lt['id']}", headers=company_a.hr_headers, json={"is_encashable": False}
    )
    assert r.status_code == 200, r.text
    off = _fnf(client, company_a, emp["id"])
    assert Decimal(str(off["encashable_leave_days"])) == Decimal("0")
    assert Decimal(str(off["leave_encashment_amount"])) == Decimal("0")


def _month_with_one_leave_day(db: Session, ctx, emp_id: str, type_id: str):  # type: ignore[no-untyped-def]
    year, month = _month_back(1)
    start = date(year, month, 1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    first_days = (start + timedelta(days=i) for i in range(10))
    leave_day = next(d for d in first_days if d.isoweekday() < 6)
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    day = start
    while day <= end:
        if day != leave_day:
            db.add(
                Attendance(
                    company_id=ctx.company_id,
                    employee_id=uuid.UUID(emp_id),
                    date=day,
                    status=AttendanceStatus.present,
                    source=AttendanceSource.web,
                )
            )
        day += timedelta(days=1)
    db.add(
        Leave(
            company_id=ctx.company_id,
            employee_id=uuid.UUID(emp_id),
            leave_type_id=uuid.UUID(type_id),
            start_date=leave_day,
            end_date=leave_day,
            total_days=1,
            is_half_day=False,
            reason="Family",
            status=LeaveStatus.approved,
        )
    )
    db.commit()
    return start, end


def _lop(db: Session, ctx, emp_id: str, start: date, end: date) -> Decimal:  # type: ignore[no-untyped-def]
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.expire_all()
    emp = db.get(Employee, uuid.UUID(emp_id))
    return MonthAttendanceResolver(db, ctx.company_id).resolve(emp, start, end).lop_days


def test_T2_paid_flag_decides_loss_of_pay(client, db: Session, company_a):
    paid = _type(client, company_a, is_paid=True)
    unpaid = _type(client, company_a, is_paid=False, annual_allowance="0")
    a = _staff(client, db, company_a, None)
    b = _staff(client, db, company_a, None)
    start, end = _month_with_one_leave_day(db, company_a, a["id"], paid["id"])
    _month_with_one_leave_day(db, company_a, b["id"], unpaid["id"])
    assert _lop(db, company_a, a["id"], start, end) == Decimal("0")
    assert _lop(db, company_a, b["id"], start, end) == Decimal("1")


def test_T3_a_created_type_gives_its_days_as_the_new_balance(client, db: Session, company_a):
    emp = _staff(client, db, company_a, None)
    lt = _type(client, company_a, annual_allowance="7.5")
    r = client.post(
        "/api/v1/leaves/balances/seed",
        headers=company_a.hr_headers,
        json={"employee_id": emp["id"]},
    )
    assert r.status_code == 200, r.text
    rows = [x for x in r.json() if x.get("leave_type_id") == lt["id"]]
    assert rows and Decimal(str(rows[0]["allocated"])) == Decimal("7.5"), r.json()


def test_T1b_a_day_of_basic_is_rounded_half_up(client, db: Session, company_a):
    """Basic 25,000.35 / 30 = 833.345 exactly: half up is 833.35 (half even would give
    833.34), so ten encashed days pay 8,333.50."""
    from app.modules.identity.models import User, UserRole
    from app.modules.payroll.models import (
        PayrollItem,
        PayrollRun,
        PayrollRunStatus,
        PayrollRunType,
    )

    emp = _staff(client, db, company_a, None)
    lt = _type(client, company_a, is_encashable=True)
    _balance(db, company_a, emp["id"], lt["id"], "10")
    year, month = _month_back(1)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    hr = db.query(User).filter_by(company_id=company_a.company_id, role=UserRole.hr_admin).first()
    run = PayrollRun(
        company_id=company_a.company_id,
        month=month,
        year=year,
        status=PayrollRunStatus.approved,
        run_type=PayrollRunType.regular,
        idempotency_key=f"k-{uuid.uuid4()}",
        run_by=hr.id,
    )
    db.add(run)
    db.flush()
    money = Decimal("25000.35")
    db.add(
        PayrollItem(
            company_id=company_a.company_id,
            payroll_run_id=run.id,
            employee_id=uuid.UUID(emp["id"]),
            ctc_snapshot=money * 12,
            gross_salary=money,
            total_deductions=Decimal("0"),
            net_salary=money,
            employer_cost=money,
            earnings_json=[{"code": "BASIC", "name": "Basic", "amount": str(money)}],
            deductions_json=[],
            employer_contributions_json=[],
            working_days=Decimal("30"),
            present_days=Decimal("30"),
        )
    )
    db.commit()
    got = _fnf(client, company_a, emp["id"])
    assert Decimal(str(got["leave_encashment_amount"])) == Decimal("8333.50")
