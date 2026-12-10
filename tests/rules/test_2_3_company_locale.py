"""Package 2.3 — Company and locale screen: the backend rule it relies on.

L1  The leave year may change while the company has no leave balance or request.
L2  Once a leave request exists, changing the leave year is refused with 409 and
    nothing changes; other settings in the same save are not written either.
L3  Saving the leave year unchanged is still allowed after leave exists.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import CompanySettings, CompanySettingValue, UserRole
from app.modules.time_leave.models import Leave, LeaveStatus, LeaveType
from tests.conftest import TenantContext, _make_user_headers

URL = "/api/v1/companies/me/settings"


@pytest.fixture
def owner_a(db: Session, company_a: TenantContext) -> dict[str, str]:
    headers = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    return headers


def _add_leave(client: TestClient, db: Session, tenant: TenantContext) -> None:
    emp = client.post(
        "/api/v1/employees",
        headers=tenant.hr_headers,
        json={
            "first_name": "Leave",
            "email": f"{uuid.uuid4().hex[:8]}@example.com",
            "hire_date": utcnow().date().isoformat(),
        },
    )
    assert emp.status_code == 201, emp.text
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    employee = db.get(Employee, uuid.UUID(emp.json()["id"]))
    assert employee is not None
    leave_type = LeaveType(
        company_id=tenant.company_id,
        name=f"Casual-{uuid.uuid4().hex[:4]}",
        code=f"CL{uuid.uuid4().hex[:3].upper()}",
        annual_allowance=12,
        is_paid=True,
        is_active=True,
    )
    db.add(leave_type)
    db.flush()
    db.add(
        Leave(
            company_id=tenant.company_id,
            employee_id=employee.id,
            leave_type_id=leave_type.id,
            start_date=utcnow().date(),
            end_date=utcnow().date(),
            total_days=1,
            is_half_day=False,
            reason="Test",
            status=LeaveStatus.pending,
        )
    )
    db.commit()


def _row(db: Session, company_id: uuid.UUID) -> CompanySettings:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    db.expire_all()
    return db.scalars(select(CompanySettings).where(CompanySettings.company_id == company_id)).one()


def test_L1_the_leave_year_may_change_before_any_leave(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    resp = client.put(URL, headers=owner_a, json={"values": {"leave.year_start_month": 1}})
    assert resp.status_code == 200, resp.text
    assert _row(db, company_a.company_id).leave_year_start_month == 1


def test_L2_the_leave_year_is_frozen_once_leave_exists(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    _add_leave(client, db, company_a)
    before = _row(db, company_a.company_id)
    start, kind = before.leave_year_start_month, before.leave_year_type

    resp = client.put(
        URL,
        headers=owner_a,
        json={"values": {"leave.year_start_month": 1, "locale.timezone": "Asia/Dubai"}},
    )
    assert resp.status_code == 409, resp.text
    after = _row(db, company_a.company_id)
    assert (after.leave_year_start_month, after.leave_year_type) == (start, kind)
    assert (
        db.scalars(
            select(CompanySettingValue).where(
                CompanySettingValue.company_id == company_a.company_id
            )
        ).all()
        == []
    )


def test_L3_an_unchanged_leave_year_still_saves(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    _add_leave(client, db, company_a)
    current = next(
        s["value"]
        for s in client.get(URL, headers=owner_a).json()["settings"]
        if s["key"] == "leave.year_start_month"
    )
    resp = client.put(
        URL,
        headers=owner_a,
        json={"values": {"leave.year_start_month": current, "locale.timezone": "Asia/Dubai"}},
    )
    assert resp.status_code == 200, resp.text
