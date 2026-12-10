"""RLS isolation for the approval engine tables (phase 4, package 4.1)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import ApprovalFlow
from tests.conftest import TenantContext


def test_a_tenant_cannot_read_another_tenants_flows(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    flow = ApprovalFlow(company_id=company_a.company_id, form="leave", name="A only")
    db.add(flow)
    db.commit()
    flow_id = flow.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(ApprovalFlow).filter(ApprovalFlow.id == flow_id).all() == []


def test_a_tenant_cannot_write_a_flow_for_another_tenant(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(ApprovalFlow(company_id=company_a.company_id, form="leave", name="Sneaky"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
