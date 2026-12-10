"""RLS isolation for the group tables (phase 3, package 3.1): a session bound to one
company never reads or writes another company's groups, conditions or named people."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import EmployeeGroup, EmployeeGroupCondition, GroupMatch
from tests.conftest import TenantContext


def _group(db: Session, tenant: TenantContext) -> EmployeeGroup:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    group = EmployeeGroup(company_id=tenant.company_id, name="Iso", match=GroupMatch.all)
    db.add(group)
    db.flush()
    db.add(
        EmployeeGroupCondition(
            company_id=tenant.company_id,
            group_id=group.id,
            field="level",
            operator="in",
            values=["L1"],
            position=0,
        )
    )
    db.commit()
    return group


def test_a_tenant_cannot_read_another_tenants_groups(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    group_id = _group(db, company_a).id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(EmployeeGroup).filter(EmployeeGroup.id == group_id).all() == []
    assert (
        db.query(EmployeeGroupCondition).filter(EmployeeGroupCondition.group_id == group_id).all()
        == []
    )


def test_a_tenant_cannot_write_a_group_for_another_tenant(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(EmployeeGroup(company_id=company_a.company_id, name="Sneaky", match=GroupMatch.all))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
