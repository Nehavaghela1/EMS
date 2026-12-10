"""RLS isolation for message_templates (phase 5, package 5.1)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import MessageTemplate
from tests.conftest import TenantContext


def test_a_tenant_cannot_read_another_tenants_templates(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = MessageTemplate(
        company_id=company_a.company_id, key="leave.decision", subject="A", body="A"
    )
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(MessageTemplate).filter(MessageTemplate.id == row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_template(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        MessageTemplate(
            company_id=company_a.company_id, key="leave.decision", subject="X", body="X"
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
