"""Packages 1.3 to 1.8 — routes ask the permission matrix, not a hard-coded role list.

G1  Every company route in a converted module uses ``require_permission`` and no
    longer uses ``require_company_role``.
G2  A stored row narrows a route: the route reads the company's matrix, so taking
    configure away from hr_admin on locations closes the create route for HR.
G3  A stored row widens a route: granting an employee configure on locations
    lets them through the guard (the request then fails validation, not access).
G4  super_admin is refused on a converted company route.
G5  A route naming a key that is not in the catalogue fails when it is defined,
    not when it is called.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.db.rls import bind_tenant_to_session
from app.main import app
from app.modules.identity.models import (
    PermissionLevel,
    PermissionMode,
    PermissionScope,
    RolePermission,
    UserRole,
)
from tests.conftest import TenantContext, _make_tenant, _make_user_headers
from tests.security.route_policy import extract_guards_from_route
from tests.security.test_route_access_matrix import _discover_app_routes

#: Modules whose company routes have been switched. Grows by one per package.
CONVERTED_MODULES = (
    "app.modules.identity.router",
    "app.modules.hr.router",
    "app.modules.platform.router",
    "app.modules.time_leave.router",
    "app.modules.payroll.router",
    "app.modules.performance.router",
    "app.modules.projects.router",
)

LOCATIONS = "/api/v1/companies/locations"


def _store(db: Session, tenant: TenantContext, role: UserRole, level: PermissionLevel) -> None:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    db.add(
        RolePermission(
            company_id=tenant.company_id,
            role=role,
            permission_key="company.locations",
            level=level,
            scope=PermissionScope.company,
            mode=PermissionMode.direct,
        )
    )
    db.commit()


@pytest.mark.parametrize("module", CONVERTED_MODULES)
def test_G1_converted_modules_use_only_the_permission_guard(module: str):
    """G1: no company route in a converted module still lists roles by hand."""
    company_routes = [
        (m, p, extract_guards_from_route(r))
        for m, p, r in _discover_app_routes(app)
        if r.endpoint.__module__ == module
        and extract_guards_from_route(r) & {"require_company_role", "require_permission"}
    ]
    assert company_routes, f"no company routes found in {module}"
    unconverted = [f"{m} {p} {g}" for m, p, g in company_routes if g != {"require_permission"}]
    assert unconverted == []


def test_G2_a_stored_row_closes_a_route(client: TestClient, db: Session, company_a: TenantContext):
    """G2: hr_admin with only view on locations can no longer create one."""
    _store(db, company_a, UserRole.hr_admin, PermissionLevel.view)
    resp = client.post(LOCATIONS, headers=company_a.hr_headers, json={})
    assert resp.status_code == 403, resp.text


def test_G3_a_stored_row_opens_a_route(client: TestClient, db: Session, company_a: TenantContext):
    """G3: an employee granted configure on locations passes the guard."""
    _store(db, company_a, UserRole.employee, PermissionLevel.configure)
    resp = client.post(LOCATIONS, headers=company_a.employee_headers, json={})
    assert resp.status_code == 422, resp.text


def test_G4_super_admin_is_refused(client: TestClient, db: Session):
    """G4: a platform account never passes a company permission guard."""
    tenant = _make_tenant(db, name="Platform G4", code=f"PG4{uuid.uuid4().hex[:5].upper()}")
    headers = _make_user_headers(db, tenant.company_id, UserRole.super_admin)
    db.commit()
    resp = client.get("/api/v1/companies/me", headers=headers)
    assert resp.status_code == 403, resp.text


def test_G5_an_unknown_key_fails_at_definition():
    """G5: a typo in a key is caught when the router is imported."""
    with pytest.raises(KeyError):
        require_permission("company.no_such_key", PermissionLevel.view)
