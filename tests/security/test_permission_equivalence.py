"""Package 1.2 — the matrix gives the same answer the old guard gave.

Every company route, every company role. No route uses the matrix yet; this test
is the proof that switching them over (packages 1.3 to 1.8) changes nobody's
access. If it fails after a route is switched, fix the matrix, never the test.

The old answer comes from ``POLICY`` (tests/security/route_policy.py), which
``test_route_policy_roles_match_code`` keeps equal to the guards in the code, read
with the guard's own rule: no roles listed admits every company user, and listing
hr_admin admits owner too. ``test_policy_reading_matches_the_live_guard`` proves
that reading against the guard itself while it still exists.

Five routes are deliberately narrower in the matrix than at the guard: the guard
admits every role, but the service already refuses manager and employee by role
alone. ``test_narrowed_cells_are_already_refused_today`` proves each refusal over
HTTP, so narrowing them changes no response.
"""

import uuid
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError
from app.core.permissions import CATALOGUE, COMPANY_ROLES, RouteRequirement, has_permission
from app.core.security import create_access_token, hash_password
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.main import app
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from tests.conftest import TenantContext
from tests.security.route_permissions import ROUTE_PERMISSIONS
from tests.security.route_policy import AUTHENTICATED, POLICY, extract_guards_from_route
from tests.security.test_route_access_matrix import _discover_app_routes

API = "/api/v1"

#: The guard admits every role here; the service refuses manager and employee by
#: role before it looks at the record. Written out independently of the derivation.
NARROWED: dict[tuple[str, str], frozenset[UserRole]] = {
    (m, API + p): frozenset({UserRole.manager, UserRole.employee})
    for m, p in (
        ("GET", "/employees/{employee_id}/fnf"),
        ("POST", "/employees/{employee_id}/education/{entry_id}/verify"),
        ("POST", "/employees/{employee_id}/education/{entry_id}/unverify"),
        ("POST", "/employees/{employee_id}/experience/{entry_id}/verify"),
        ("POST", "/employees/{employee_id}/experience/{entry_id}/unverify"),
    )
}


COMPANY_GUARDS = frozenset({"require_company_role", "require_permission"})


def _company_routes() -> list[tuple[str, str, Any]]:
    return [
        (m, p, r)
        for m, p, r in _discover_app_routes(app)
        if extract_guards_from_route(r) & COMPANY_GUARDS
    ]


def _route_requirement(dependant: Any) -> RouteRequirement | None:
    """The requirement a converted route's require_permission guard carries."""
    found = getattr(dependant.call, "_permission", None)
    if found is not None:
        return found
    for sub in dependant.dependencies:
        found = _route_requirement(sub)
        if found is not None:
            return found
    return None


def _requirement(method: str, path: str, route: Any) -> RouteRequirement:
    """A converted route's own requirement; the recorded one for the rest. The two are
    asserted equal for every converted route, so this never picks between them."""
    return _route_requirement(route.dependant) or ROUTE_PERMISSIONS[(method, path)]


def _old_guard_admits(policy: Any, role: UserRole) -> bool:
    """``require_company_role``'s rule, applied to the recorded policy."""
    if role is UserRole.super_admin:
        return False
    if policy == AUTHENTICATED:
        return True
    return role in policy or (role is UserRole.owner and UserRole.hr_admin in policy)


def _guard_callables(dependant: Any) -> list[Any]:
    found: list[Any] = []
    if getattr(dependant.call, "_guard", None) == "require_company_role":
        found.append(dependant.call)
    for sub in dependant.dependencies:
        found.extend(_guard_callables(sub))
    return found


def test_every_company_route_has_exactly_one_requirement():
    """The map records every company route and nothing else, and a route switched to
    require_permission carries exactly the requirement the map records for it."""
    routes = _company_routes()
    discovered = {(m, p) for m, p, _ in routes}
    assert discovered - set(ROUTE_PERMISSIONS) == set(), "company routes with no requirement"
    assert set(ROUTE_PERMISSIONS) - discovered == set(), "requirements for routes that are gone"
    drift = [
        f"{m} {p}: route says {own}, map says {ROUTE_PERMISSIONS[(m, p)]}"
        for m, p, r in routes
        if (own := _route_requirement(r.dependant)) is not None and own != ROUTE_PERMISSIONS[(m, p)]
    ]
    assert drift == []


def test_the_catalogue_is_closed_in_both_directions():
    """A route names only catalogue keys, and every catalogue key is named by a route."""
    used = {_requirement(m, p, r).key for m, p, r in _company_routes()}
    assert used - set(CATALOGUE) == set(), "routes name keys missing from the catalogue"
    assert set(CATALOGUE) - used == set(), "catalogue keys no route uses"


def test_policy_reading_matches_the_live_guard():
    """The old answer read from POLICY equals what the guard function itself decides."""
    mismatches: list[str] = []
    for m, p, route in _company_routes():
        guards = _guard_callables(route.dependant)
        if not guards:  # converted: the old guard is gone from this route
            continue
        for role in COMPANY_ROLES:
            admitted = True
            for guard in guards:
                try:
                    guard(user=SimpleNamespace(role=role))
                except ForbiddenError:
                    admitted = False
            if admitted != _old_guard_admits(POLICY[(m, p)], role):
                mismatches.append(f"{m} {p} {role.value}: guard says {admitted}")
    assert mismatches == []


def test_the_matrix_gives_the_old_guards_answer_for_every_route_and_role(
    db: Session, company_a: TenantContext
):
    """219 company routes x 4 roles: has_permission == the old guard, except NARROWED."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)

    mismatches: list[str] = []
    cells = 0
    narrowed_seen: set[tuple[str, str, UserRole]] = set()
    for m, p, route in _company_routes():
        need = _requirement(m, p, route)
        for role in COMPANY_ROLES:
            cells += 1
            old = _old_guard_admits(POLICY[(m, p)], role)
            new = has_permission(
                db,
                company_id=company_a.company_id,
                role=role,
                key=need.key,
                required=need.level,
                scope=need.scope,
            )
            if role in NARROWED.get((m, p), frozenset()):
                # The shipped guard on these routes was bare, so it admitted this role.
                # POLICY now records the narrowed guard (package 1.4); the old answer
                # stays pinned here, and the matrix must say no.
                narrowed_seen.add((m, p, role))
                if new:
                    mismatches.append(f"{m} {p} {role.value}: narrowed cell old=True new={new}")
            elif old != new:
                mismatches.append(f"{m} {p} {role.value} [{need.key}]: old={old} new={new}")

    # Every cell is counted, the narrowed ones included: they are asserted (old yes,
    # matrix no), never skipped. All 10 must be found, so a renamed route cannot
    # quietly drop out of the narrowed set.
    assert cells == len(ROUTE_PERMISSIONS) * len(COMPANY_ROLES) == 876
    expected_narrowed = {(m, p, r) for (m, p), roles in NARROWED.items() for r in roles}
    assert len(expected_narrowed) == 10
    assert narrowed_seen == expected_narrowed, expected_narrowed - narrowed_seen
    assert mismatches == [], f"{len(mismatches)} cells differ:\n" + "\n".join(mismatches)


def test_super_admin_is_refused_on_every_company_route(db: Session, company_a: TenantContext):
    """The old guard refuses super_admin everywhere; so does the matrix."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    for m, p, route in _company_routes():
        need = _requirement(m, p, route)
        assert not has_permission(
            db,
            company_id=company_a.company_id,
            role=UserRole.super_admin,
            key=need.key,
            required=need.level,
            scope=need.scope,
        ), need


def _employee_headers(
    client: TestClient, db: Session, tenant: TenantContext, role: UserRole
) -> tuple[str, dict[str, str]]:
    """A caller of ``role`` linked to their own employee record."""
    resp = client.post(
        f"{API}/employees",
        headers=tenant.hr_headers,
        json={
            "first_name": "Narrowed",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": (utcnow().date() - timedelta(days=365)).isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    employee_id = resp.json()["id"]
    user = User(
        company_id=tenant.company_id,
        email=f"{role.value}-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("Test1234pass!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    employee = db.get(Employee, uuid.UUID(employee_id))
    assert employee is not None
    employee.user_id = user.id
    db.commit()
    token = create_access_token(
        sub=str(user.id), company_id=str(tenant.company_id), role=role.value
    )
    return employee_id, {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("role", [UserRole.manager, UserRole.employee])
def test_narrowed_cells_are_already_refused_today(
    client: TestClient, db: Session, company_a: TenantContext, role: UserRole
):
    """Each narrowed cell already answers 403 today — even on the caller's own record."""
    employee_id, headers = _employee_headers(client, db, company_a, role)
    failures: list[str] = []
    for m, p in NARROWED:
        url = p.replace("{employee_id}", employee_id).replace("{entry_id}", str(uuid.uuid4()))
        resp = client.request(m, url, headers=headers)
        if resp.status_code != 403:
            failures.append(f"{role.value} {m} {p}: {resp.status_code} {resp.text[:120]}")
    assert len(NARROWED) == 5
    assert failures == [], "\n".join(failures)
