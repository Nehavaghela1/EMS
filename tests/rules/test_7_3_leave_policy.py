"""Package 7.3 — leave policy on each leave type.

L1  The policy fields are checked: an unknown group is 422, half-day steps, expiry 1 to
    12 months. The defaults are the behaviour before 7.3.
L2  Year end: carry_forward_cap carries up to the limit (as before), carry_forward
    carries everything, lapse carries nothing, encash carries nothing and records the
    unused days as encashed on the closing year.
L3  Monthly accrual: a twelfth of the allowance for each month of the leave year begun.
L4  Carried-forward days expire after the set months, except what was already used.
L5  A negative-balance allowance lets a leave go that far below zero, no further.
L6  The sandwich rule counts days off between the first and last day of a leave.
L7  A leave type kept for a group is refused (422) to anyone outside it.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.time_leave.models import LeaveBalance, LeaveType
from app.modules.time_leave.service import InsufficientLeaveBalanceError, LeaveService
from tests.conftest import TenantContext
from tests.integration.test_leaves import _leave_year_starts_this_month
from tests.rules.test_4_1_approval_engine import _emp

URL = "/api/v1/leave-types"


def _type(db: Session, tenant: TenantContext, **fields) -> LeaveType:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    row = LeaveType(
        company_id=tenant.company_id,
        name=f"T {uuid.uuid4().hex[:6]}",
        code=f"T{uuid.uuid4().hex[:5]}",
        **{"annual_allowance": Decimal("12"), **fields},
    )
    db.add(row)
    db.commit()
    return row


def _service(db: Session, tenant: TenantContext) -> tuple[LeaveService, object]:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    service = LeaveService(db)
    return service, service.settings_repo.get_by_company(tenant.company_id)


def test_L1_policy_fields(client, company_a):
    h = company_a.hr_headers
    base = {"name": f"Earned {uuid.uuid4().hex[:4]}", "code": f"E{uuid.uuid4().hex[:4]}"}
    made = client.post(URL, headers=h, json=base)
    assert made.status_code == 201, made.text
    body = made.json()
    assert (body["accrual"], body["year_end_action"], body["sandwich_rule"]) == (
        "yearly",
        "carry_forward_cap",
        False,
    )
    for bad in (
        {"group_id": str(uuid.uuid4())},
        {"negative_balance_limit": "0.3"},
        {"carry_expiry_months": 13},
        {"year_end_action": "keep"},
        {"accrual": "weekly"},
    ):
        other = {"name": f"X {uuid.uuid4().hex[:4]}", "code": f"X{uuid.uuid4().hex[:4]}", **bad}
        assert client.post(URL, headers=h, json=other).status_code == 422, bad
    changed = client.put(
        f"{URL}/{body['id']}", headers=h, json={"accrual": "monthly", "sandwich_rule": True}
    )
    assert changed.status_code == 200, changed.text
    assert (changed.json()["accrual"], changed.json()["sandwich_rule"]) == ("monthly", True)


@pytest.mark.parametrize(
    ("action", "opening", "encashed"),
    [
        ("carry_forward_cap", "2", "0"),
        ("carry_forward", "5", "0"),
        ("lapse", "0", "0"),
        ("encash", "0", "5"),
    ],
)
def test_L2_year_end(client, db: Session, company_a, action, opening, encashed):
    emp, _ = _emp(client, db, company_a, None)
    lt = _type(db, company_a, carry_forward_limit=Decimal("2"), year_end_action=action)
    db.add(
        LeaveBalance(
            company_id=company_a.company_id,
            employee_id=emp.id,
            leave_type_id=lt.id,
            year=2030,
            allocated=Decimal("12"),
            used=Decimal("7"),
        )
    )
    db.commit()
    service, _ = _service(db, company_a)
    new = service._get_or_allocate_balance(company_a.company_id, emp.id, lt, 2031)
    old = service.balance_repo.get(emp.id, lt.id, 2030)
    assert new.opening_balance == Decimal(opening)
    assert old is not None and old.encashed == Decimal(encashed)


def _balance(db, tenant, emp_id, lt, year, **fields) -> LeaveBalance:
    row = LeaveBalance(
        company_id=tenant.company_id,
        employee_id=emp_id,
        leave_type_id=lt.id,
        year=year,
        allocated=lt.annual_allowance,
        **fields,
    )
    db.add(row)
    db.commit()
    return row


def test_L3_monthly_accrual(client, db: Session, company_a):
    emp, _ = _emp(client, db, company_a, None)
    lt = _type(db, company_a, accrual="monthly")
    bal = _balance(db, company_a, emp.id, lt, 2030)
    service, settings_row = _service(db, company_a)
    start, _ = service._leave_year_bounds(settings_row, 2030)
    third_month = date(start.year + (start.month + 1) // 12, (start.month + 1) % 12 + 1, 15)
    assert service._spendable(bal, lt, settings_row, third_month) == Decimal("3")
    assert service._spendable(bal, lt, settings_row, start) == Decimal("1")
    lt.annual_allowance = Decimal("5")
    bal.allocated = Decimal("5")
    # 5 / 12 for one month is 0.42: the nearest half day is 0.5.
    assert service._spendable(bal, lt, settings_row, start) == Decimal("0.5")


def test_L4_carried_days_expire(client, db: Session, company_a):
    emp, _ = _emp(client, db, company_a, None)
    lt = _type(db, company_a, carry_expiry_months=3)
    bal = _balance(db, company_a, emp.id, lt, 2030, opening_balance=Decimal("4"), used=Decimal("1"))
    service, settings_row = _service(db, company_a)
    start, _ = service._leave_year_bounds(settings_row, 2030)
    assert service._spendable(bal, lt, settings_row, start) == Decimal("15")
    after = date(start.year + (start.month + 2) // 12, (start.month + 2) % 12 + 1, 1)
    assert service._spendable(bal, lt, settings_row, after) == Decimal("12")


def test_L5_negative_balance_allowance(client, db: Session, company_a):
    emp, _ = _emp(client, db, company_a, None)
    lt = _type(db, company_a, annual_allowance=Decimal("1"), negative_balance_limit=Decimal("2"))
    service, _ = _service(db, company_a)
    year = service.current_leave_year(company_a.company_id)
    assert service.require_available_balance_locked(
        company_a.company_id, emp.id, lt, year, Decimal("3")
    )
    with pytest.raises(InsufficientLeaveBalanceError):
        service.require_available_balance_locked(
            company_a.company_id, emp.id, lt, year, Decimal("3.5")
        )
    db.rollback()


def test_L6_sandwich_rule(client, db: Session, company_a):
    emp, _ = _emp(client, db, company_a, None)
    plain = _type(db, company_a)
    sandwich = _type(db, company_a, sandwich_rule=True)
    service, settings_row = _service(db, company_a)
    employee = db.get(Employee, emp.id)
    friday = date(2030, 1, 11)
    monday = friday + timedelta(days=3)

    def count(lt):
        return service._total_days(
            company_a.company_id, settings_row, None, friday, monday, False, employee, lt
        )

    assert count(plain) == Decimal("2")
    assert count(sandwich) == Decimal("4")


def test_L7_type_kept_for_a_group(client: TestClient, db: Session, company_a):
    _leave_year_starts_this_month(db, company_a)  # B26
    member, _ = _emp(client, db, company_a, None)
    outsider, _ = _emp(client, db, company_a, None)
    group = client.post(
        "/api/v1/groups",
        headers=company_a.hr_headers,
        json={
            "name": f"Women {uuid.uuid4().hex[:4]}",
            "match": "any",
            "members": [{"employee_id": str(member.id), "mode": "include"}],
        },
    ).json()
    lt = client.post(
        URL,
        headers=company_a.hr_headers,
        json={
            "name": f"Maternity {uuid.uuid4().hex[:4]}",
            "code": f"M{uuid.uuid4().hex[:4]}",
            "annual_allowance": "10",
            "group_id": group["id"],
        },
    ).json()
    day = utcnow().date() + timedelta(days=1)
    while day.isoweekday() > 5:
        day += timedelta(days=1)

    def apply(emp_id):
        return client.post(
            "/api/v1/leaves",
            headers=company_a.hr_headers,
            json={
                "employee_id": str(emp_id),
                "leave_type_id": lt["id"],
                "start_date": day.isoformat(),
                "end_date": day.isoformat(),
                "reason": "x",
            },
        )

    refused = apply(outsider.id)
    assert refused.status_code == 422 and "not available" in refused.text
    assert apply(member.id).status_code in (200, 201)
