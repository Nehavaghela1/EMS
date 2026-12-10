"""RLS isolation for company_setting_values (package 2.1).

A session bound to one company must not see or write another company's settings
rows, whatever the service does.
"""

import uuid

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import CompanySettingValue
from tests.conftest import TenantContext


def test_a_tenant_cannot_read_another_tenants_settings(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    key = f"iso.read.{uuid.uuid4().hex[:6]}"
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(CompanySettingValue(company_id=company_a.company_id, key=key, value="a"))
    db.commit()

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(CompanySettingValue).filter(CompanySettingValue.key == key).all() == []


def test_a_tenant_cannot_write_another_tenants_settings(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    key = f"iso.write.{uuid.uuid4().hex[:6]}"
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(CompanySettingValue(company_id=company_a.company_id, key=key, value="b"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.query(CompanySettingValue).filter(CompanySettingValue.key == key).all() == []
