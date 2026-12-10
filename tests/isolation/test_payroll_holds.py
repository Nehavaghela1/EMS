"""RLS isolation for payroll_holds (phase 8, package 8.4)."""

import uuid

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.payroll.models import PayrollHold
from tests.conftest import TenantContext


def _employee_id(db: Session, tenant: TenantContext) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    emp = Employee(
        company_id=tenant.company_id,
        first_name="Iso",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        employee_code=f"ISO-{uuid.uuid4().hex[:6]}",
        hire_date=utcnow().date(),
    )
    db.add(emp)
    db.commit()
    return emp.id


def _row(tenant: TenantContext, employee_id: uuid.UUID) -> PayrollHold:
    return PayrollHold(
        company_id=tenant.company_id,
        employee_id=employee_id,
        month=utcnow().date().replace(day=1),
        reason="Held",
    )


def test_a_tenant_cannot_read_another_tenants_holds(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    row = _row(company_a, _employee_id(db, company_a))
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(PayrollHold).filter_by(id=row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_hold(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    emp_id = _employee_id(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(_row(company_a, emp_id))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
