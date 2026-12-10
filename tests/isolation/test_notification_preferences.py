"""RLS isolation for notification_preferences (phase 5, package 5.2)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import NotificationPreference
from tests.conftest import TenantContext


def test_a_tenant_cannot_read_another_tenants_switches(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = NotificationPreference(
        company_id=company_a.company_id,
        event="task_assigned",
        recipient="employee",
        in_app=False,
        email=True,
    )
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(NotificationPreference).filter(NotificationPreference.id == row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_switch(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        NotificationPreference(
            company_id=company_a.company_id,
            event="task_assigned",
            recipient="employee",
            in_app=False,
            email=True,
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
