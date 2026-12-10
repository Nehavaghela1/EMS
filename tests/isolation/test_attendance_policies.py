"""RLS isolation for attendance_policies and attendance_penalties (phase 7, 7.1)."""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.time_leave.models import AttendancePenalty, AttendancePolicy
from tests.conftest import TenantContext


def _rows(db: Session, tenant: TenantContext) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    emp = Employee(
        company_id=tenant.company_id,
        first_name="Iso",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        employee_code=f"ISO-{uuid.uuid4().hex[:6]}",
        hire_date=utcnow().date(),
    )
    policy = AttendancePolicy(company_id=tenant.company_id, name=f"P {uuid.uuid4().hex[:6]}")
    db.add_all([emp, policy])
    db.flush()
    penalty = AttendancePenalty(
        company_id=tenant.company_id,
        employee_id=emp.id,
        policy_id=policy.id,
        month=utcnow().date().replace(day=1),
        kind="late",
        marks=3,
        dates=[],
        days=Decimal("0.5"),
        lop_days=Decimal("0.5"),
    )
    db.add(penalty)
    db.commit()
    return emp.id, policy.id, penalty.id


def test_a_tenant_cannot_read_another_tenants_policies(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, policy_id, penalty_id = _rows(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(AttendancePolicy).filter_by(id=policy_id).all() == []
    assert db.query(AttendancePenalty).filter_by(id=penalty_id).all() == []


def test_a_tenant_cannot_write_another_tenants_policies(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    emp_id, _, _ = _rows(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(AttendancePolicy(company_id=company_a.company_id, name="Sneaky"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        AttendancePenalty(
            company_id=company_a.company_id,
            employee_id=emp_id,
            month=utcnow().date().replace(day=1),
            kind="late",
            marks=1,
            dates=[],
            days=Decimal("1"),
            lop_days=Decimal("1"),
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
