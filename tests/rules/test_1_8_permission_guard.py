"""Packages 1.3 to 1.8 — routes ask the permission matrix, not a hard-coded role list.

G1  Every company route in a converted module uses ``require_permission`` and
    nothing else (the old ``require_company_role`` was deleted in 1.9).
G2  A stored row narrows a route: the route reads the company's matrix, so taking
    configure away from hr_admin on locations closes the create route for HR.
G3  A stored row widens a route: granting an employee configure on locations
    lets them through the guard (the request then fails validation, not access).
G4  super_admin is refused on a converted company route.
G5  A route naming a key that is not in the catalogue fails when it is defined,
    not when it is called.
G6  That failure is the guard's own "unknown permission key" error, naming the key.
G7  The check a guard returns admits exactly the level and scope asked for: a held
    level equal to the required one passes, one below is refused (403), and a
    scope too narrow is refused; super_admin is refused even where every company
    role is admitted.
G8  A stored row is read by the returned check itself, not only at route level.
G9  The guard labels itself for the route-policy tests: the roles the catalogue
    default admits, or () when every company role is admitted.
G10 A stored row applies only to its own role and its own key.
G11 get_tenant_db binds a company user as a company user and super_admin as the
    platform: the RLS flag is never inverted.

G6 to G9 build the guard inside the test (work prompt 28): routes build theirs once,
at import, so only a guard built here can show a mistake in the guard's own body.
"""

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.dependencies import COMPANY_FORBIDDEN_MESSAGE, get_tenant_db, require_permission
from app.core.exceptions import ForbiddenError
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
        if r.endpoint.__module__ == module and "require_permission" in extract_guards_from_route(r)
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


def test_G6_the_unknown_key_error_is_the_guards_own():
    """G6: the guard itself rejects the key, by name, before anything else runs."""
    with pytest.raises(KeyError, match="unknown permission key 'company.no_such_key'"):
        require_permission("company.no_such_key", PermissionLevel.view)


def _check(key: str, level: PermissionLevel, scope: PermissionScope = PermissionScope.own):
    """The dependency a route would get, built now and called directly."""
    return require_permission(key, level, scope)


def _caller(tenant: TenantContext, role: UserRole) -> SimpleNamespace:
    return SimpleNamespace(role=role, company_id=tenant.company_id)


def _bound(db: Session, tenant: TenantContext) -> Session:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    return db


@pytest.mark.parametrize(
    ("role", "key", "level", "scope", "admitted"),
    [
        # hr_admin holds exactly view on company.permissions (catalogue default).
        (
            UserRole.hr_admin,
            "company.permissions",
            PermissionLevel.view,
            PermissionScope.company,
            True,
        ),
        (
            UserRole.hr_admin,
            "company.permissions",
            PermissionLevel.operate,
            PermissionScope.company,
            False,
        ),
        # employee holds view at company scope on locations, but only own on employees.
        (
            UserRole.employee,
            "company.locations",
            PermissionLevel.view,
            PermissionScope.company,
            True,
        ),
        (
            UserRole.employee,
            "company.locations",
            PermissionLevel.operate,
            PermissionScope.own,
            False,
        ),
        (UserRole.employee, "hr.employees", PermissionLevel.view, PermissionScope.own, True),
        (UserRole.employee, "hr.employees", PermissionLevel.view, PermissionScope.team, False),
        # manager holds operate at team scope on leaves: team passes, company does not.
        (
            UserRole.manager,
            "time_leave.leaves",
            PermissionLevel.operate,
            PermissionScope.team,
            True,
        ),
        (
            UserRole.manager,
            "time_leave.leaves",
            PermissionLevel.operate,
            PermissionScope.company,
            False,
        ),
        (
            UserRole.owner,
            "company.permissions",
            PermissionLevel.configure,
            PermissionScope.company,
            True,
        ),
    ],
)
def test_G7_the_returned_check_admits_exactly_the_level_and_scope(
    db: Session, company_a: TenantContext, role, key, level, scope, admitted
):
    """G7: the boundary itself, held == required passes, one step short is refused."""
    caller = _caller(company_a, role)
    check = _check(key, level, scope)
    if admitted:
        assert check(user=caller, db=_bound(db, company_a)) is caller
    else:
        with pytest.raises(ForbiddenError) as refused:
            check(user=caller, db=_bound(db, company_a))
        assert refused.value.message == COMPANY_FORBIDDEN_MESSAGE


def test_G7_super_admin_is_refused_even_where_every_role_is_admitted(
    db: Session, company_a: TenantContext
):
    """G7: platform.search admits every company role; super_admin still never passes."""
    check = _check("platform.search", PermissionLevel.view)
    with pytest.raises(ForbiddenError) as refused:
        check(user=_caller(company_a, UserRole.super_admin), db=_bound(db, company_a))
    assert refused.value.message == COMPANY_FORBIDDEN_MESSAGE
    caller = _caller(company_a, UserRole.employee)
    assert check(user=caller, db=_bound(db, company_a)) is caller


def test_G8_the_returned_check_reads_a_stored_row(db: Session, company_a: TenantContext):
    """G8: hr_admin cut to view on locations is refused operate by the check itself."""
    check = _check("company.locations", PermissionLevel.operate, PermissionScope.company)
    hr = _caller(company_a, UserRole.hr_admin)
    assert check(user=hr, db=_bound(db, company_a)) is hr
    _store(db, company_a, UserRole.hr_admin, PermissionLevel.view)
    with pytest.raises(ForbiddenError):
        check(user=hr, db=_bound(db, company_a))


def test_G9_the_guard_labels_its_admitted_roles():
    """G9: the labels the route-policy tests read are the catalogue default's audience."""
    owner_only = _check("company.permissions", PermissionLevel.configure, PermissionScope.company)
    assert owner_only._guard == "require_permission"
    assert owner_only._allowed_roles == (UserRole.owner,)
    assert owner_only._permission.key == "company.permissions"
    assert owner_only._permission.level == PermissionLevel.configure
    assert owner_only._permission.scope == PermissionScope.company

    hr_level = _check("company.permissions", PermissionLevel.view, PermissionScope.company)
    assert hr_level._allowed_roles == (UserRole.owner, UserRole.hr_admin)

    everyone = _check("platform.search", PermissionLevel.view)
    assert everyone._allowed_roles == ()

    # Level is enough for the manager (operate) but the scope (team) is not.
    company_wide = _check("time_leave.leaves", PermissionLevel.operate, PermissionScope.company)
    assert company_wide._allowed_roles == (UserRole.owner, UserRole.hr_admin)


def _store_row(db: Session, tenant: TenantContext, role: UserRole, key: str, level) -> None:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    db.add(
        RolePermission(
            company_id=tenant.company_id,
            role=role,
            permission_key=key,
            level=level,
            scope=PermissionScope.company,
            mode=PermissionMode.direct,
        )
    )
    db.commit()


def test_G10_a_stored_row_applies_only_to_its_own_role(db: Session, company_a: TenantContext):
    """G10: taking locations away from employees leaves the manager's default alone."""
    _store_row(db, company_a, UserRole.employee, "company.locations", PermissionLevel.none)
    check = _check("company.locations", PermissionLevel.view, PermissionScope.company)
    manager = _caller(company_a, UserRole.manager)
    assert check(user=manager, db=_bound(db, company_a)) is manager
    with pytest.raises(ForbiddenError):
        check(user=_caller(company_a, UserRole.employee), db=_bound(db, company_a))


def test_G10_a_stored_row_applies_only_to_its_own_key(db: Session, company_a: TenantContext):
    """G10: HR cut to view on locations still configures notice periods."""
    _store_row(db, company_a, UserRole.hr_admin, "company.locations", PermissionLevel.view)
    check = _check("company.notice_period", PermissionLevel.configure, PermissionScope.company)
    hr = _caller(company_a, UserRole.hr_admin)
    assert check(user=hr, db=_bound(db, company_a)) is hr


@pytest.mark.parametrize(
    ("role", "platform"),
    [
        (UserRole.employee, False),
        (UserRole.hr_admin, False),
        (UserRole.owner, False),
        (UserRole.super_admin, True),
    ],
)
def test_G11_get_tenant_db_binds_the_right_rls_flag(
    db: Session, company_a: TenantContext, role, platform
):
    """G11: an inverted flag would put every company user in platform mode for RLS."""
    user = SimpleNamespace(role=role, company_id=company_a.company_id)
    assert get_tenant_db(db=db, user=user) is db
    assert db.info["tenant"] == (company_a.company_id, platform)
