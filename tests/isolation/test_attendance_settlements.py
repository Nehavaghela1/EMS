"""RLS isolation for attendance_settlements (phase 8, package 8.1)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.time_leave.models import AttendanceSettlement
from tests.conftest import TenantContext


def _row(tenant: TenantContext) -> AttendanceSettlement:
    return AttendanceSettlement(
        company_id=tenant.company_id,
        month=utcnow().date().replace(day=1),
        settled_at=utcnow(),
        employees=1,
        penalties=0,
    )


def test_a_tenant_cannot_read_another_tenants_settlement(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = _row(company_a)
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(AttendanceSettlement).filter_by(id=row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_settlement(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(_row(company_a))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
