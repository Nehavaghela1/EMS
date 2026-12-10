"""RLS isolation for letter_requests (phase 6, package 6.4)."""

import uuid

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee, LetterRequest
from tests.conftest import TenantContext


def _employee(db: Session, tenant: TenantContext) -> Employee:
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
    return emp


def test_a_tenant_cannot_read_another_tenants_letters(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    emp = _employee(db, company_a)
    row = LetterRequest(
        company_id=company_a.company_id,
        employee_id=emp.id,
        letter_type="bonafide",
        status="pending",
    )
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(LetterRequest).filter(LetterRequest.id == row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_letter(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    emp_id = _employee(db, company_a).id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        LetterRequest(
            company_id=company_a.company_id,
            employee_id=emp_id,
            letter_type="bonafide",
            status="pending",
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
