"""RLS isolation for overtime_policies (phase 8, package 8.8)."""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.payroll.models import OvertimePolicy
from tests.conftest import TenantContext


def _row(tenant: TenantContext) -> OvertimePolicy:
    return OvertimePolicy(
        company_id=tenant.company_id,
        name=f"OT {uuid.uuid4().hex[:6]}",
        multiplier=Decimal("2.0"),
        wage_base="basic",
        priority=100,
        is_active=True,
    )


def test_a_tenant_cannot_read_another_tenants_overtime_policy(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = _row(company_a)
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(OvertimePolicy).filter_by(id=row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_overtime_policy(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(_row(company_a))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
