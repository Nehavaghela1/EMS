"""RLS isolation for chat_user_settings (package 9A, G5)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.chat.models import ChatUserSettings
from tests.conftest import TenantContext
from tests.rules.test_50_chat import _make_emp_user


def test_a_tenant_cannot_read_another_tenants_chat_theme(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    emp, _ = _make_emp_user(db, company_a.company_id, "ISO-CT1")
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = ChatUserSettings(company_id=company_a.company_id, employee_id=emp.id, theme="dusk")
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(ChatUserSettings).filter(ChatUserSettings.id == row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_chat_theme(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    emp, _ = _make_emp_user(db, company_a.company_id, "ISO-CT2")
    emp_id = emp.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(ChatUserSettings(company_id=company_a.company_id, employee_id=emp_id, theme="dusk"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
