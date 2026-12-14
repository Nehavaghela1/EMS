"""RLS isolation for optional_holiday_claims (WP38)."""

import uuid
from datetime import date

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.time_leave.models import Holiday, OptionalHolidayClaim
from tests.conftest import TenantContext


def _claim(db: Session, tenant: TenantContext) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    emp = Employee(
        company_id=tenant.company_id,
        first_name="Iso",
        email=f"{uuid.uuid4().hex[:10]}@iso.example.com",
        employee_code=f"ISO{uuid.uuid4().hex[:6]}",
        hire_date=date(2024, 1, 1),
    )
    hol = Holiday(company_id=tenant.company_id, name="H", date=date(2031, 5, 5), is_optional=True)
    db.add_all([emp, hol])
    db.flush()
    claim = OptionalHolidayClaim(
        company_id=tenant.company_id, holiday_id=hol.id, employee_id=emp.id
    )
    db.add(claim)
    db.commit()
    return hol.id, emp.id, claim.id


def test_a_tenant_cannot_read_another_tenants_claim(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, _, claim_id = _claim(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(OptionalHolidayClaim).filter_by(id=claim_id).all() == []


def test_a_tenant_cannot_write_another_tenants_claim(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    hol_id, emp_id, _ = _claim(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        OptionalHolidayClaim(company_id=company_a.company_id, holiday_id=hol_id, employee_id=emp_id)
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
