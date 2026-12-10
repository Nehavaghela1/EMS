"""RLS isolation for role_permissions (package 1.1).

No HTTP route reads this table yet (package 1.9 builds the screen), so these
tests go straight at the policy: a session bound to one company must not see
or write another company's rows.
"""

import uuid

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import (
    PermissionLevel,
    PermissionMode,
    PermissionScope,
    RolePermission,
    UserRole,
)
from tests.conftest import TenantContext


def _row(company_id: uuid.UUID, key: str) -> RolePermission:
    return RolePermission(
        company_id=company_id,
        role=UserRole.manager,
        permission_key=key,
        level=PermissionLevel.operate,
        scope=PermissionScope.team,
        mode=PermissionMode.direct,
    )


def test_a_tenant_cannot_read_another_tenants_rows(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    key = f"iso.read.{uuid.uuid4().hex[:6]}"

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(_row(company_a.company_id, key))
    db.commit()

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    visible = db.query(RolePermission).filter(RolePermission.permission_key == key).all()
    assert visible == []


def test_a_tenant_cannot_write_a_row_for_another_tenant(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    key = f"iso.write.{uuid.uuid4().hex[:6]}"

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(_row(company_a.company_id, key))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.query(RolePermission).filter(RolePermission.permission_key == key).all() == []
