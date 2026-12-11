"""RLS isolation for clearance_checklist_items and employee_clearance_ticks (phase 6)."""

import uuid

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import ClearanceChecklistItem, Employee, EmployeeClearanceTick
from tests.conftest import TenantContext


def _setup(db: Session, tenant: TenantContext) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    emp = Employee(
        company_id=tenant.company_id,
        first_name="Iso",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        employee_code=f"ISO-{uuid.uuid4().hex[:6]}",
        hire_date=utcnow().date(),
    )
    item = ClearanceChecklistItem(
        company_id=tenant.company_id, function="it", label="Laptop", position=0
    )
    db.add_all([emp, item])
    db.flush()
    tick = EmployeeClearanceTick(
        company_id=tenant.company_id, employee_id=emp.id, item_id=item.id, ticked_at=utcnow()
    )
    db.add(tick)
    db.commit()
    return emp.id, item.id, tick.id


def test_a_tenant_cannot_read_another_tenants_checklist(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, item_id, tick_id = _setup(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(ClearanceChecklistItem).filter_by(id=item_id).all() == []
    assert db.query(EmployeeClearanceTick).filter_by(id=tick_id).all() == []


def test_a_tenant_cannot_write_another_tenants_checklist(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    emp_id, item_id, _ = _setup(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        ClearanceChecklistItem(
            company_id=company_a.company_id, function="hr", label="X", position=1
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        EmployeeClearanceTick(
            company_id=company_a.company_id, employee_id=emp_id, item_id=item_id, ticked_at=utcnow()
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
