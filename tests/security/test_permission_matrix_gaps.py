"""Permission matrix gap tests (work_prompt_1)."""

from __future__ import annotations

import pathlib
import re
import uuid

import pytest
from fastapi.routing import APIRoute

from app.core.permission_catalogue import CATALOGUE_DATA
from app.main import app
from app.modules.platform.models import FileObject
from tests.conftest import TenantContext

# Explicit allowlist of routes that intentionally do not use require_permission
# or require_platform_role: 11 pre-auth/public routes + 18 self-service routes.
UNPERMITTED_ROUTE_ALLOWLIST: set[tuple[str, str]] = {
    # Pre-auth / public / health
    ("GET", "/health"),
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/forgot-password"),
    ("POST", "/api/v1/auth/reset-password"),
    ("POST", "/api/v1/auth/accept-invite"),
    ("GET", "/api/v1/auth/invite-info"),
    ("POST", "/api/v1/auth/mfa/verify"),
    ("GET", "/api/v1/files/download/{file_id}"),
    # Self-service (authenticated user acting on their own account/session)
    ("GET", "/api/v1/auth/me"),
    ("PATCH", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/change-password"),
    ("GET", "/api/v1/auth/sessions"),
    ("DELETE", "/api/v1/auth/sessions/{session_id}"),
    ("POST", "/api/v1/auth/mfa/setup"),
    ("POST", "/api/v1/auth/mfa/confirm"),
    ("POST", "/api/v1/auth/mfa/disable"),
    ("GET", "/api/v1/auth/workspaces"),
    ("POST", "/api/v1/auth/switch-workspace"),
    ("GET", "/api/v1/notifications"),
    ("PATCH", "/api/v1/notifications/{notification_id}/read"),
    ("POST", "/api/v1/notifications/read-all"),
    ("GET", "/api/v1/settings/me"),
    ("PATCH", "/api/v1/settings/me"),
    ("GET", "/api/v1/dashboard"),
    ("GET", "/api/v1/search"),
}


def _collect_app_routes() -> list[tuple[str, str, APIRoute]]:
    out: list[tuple[str, str, APIRoute]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if route.path in {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}:
            continue
        for method in sorted(route.methods or ()):
            if method in {"HEAD", "OPTIONS"}:
                continue
            out.append((method, route.path, route))
    return out


def _dep_names(route: APIRoute) -> set[str]:
    names: set[str] = set()
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        call = dep.call
        if call is not None:
            names.add(getattr(call, "__qualname__", getattr(call, "__name__", str(call))))
        stack.extend(dep.dependencies)
    return names


@pytest.mark.parametrize("method,path,route", _collect_app_routes())
def test_every_route_has_permission_platform_or_allowlist(method: str, path: str, route: APIRoute):
    names = " ".join(_dep_names(route))
    has_guard = (
        "require_permission" in names
        or "require_platform_role" in names
        or (method, path) in UNPERMITTED_ROUTE_ALLOWLIST
    )
    if not has_guard:
        # Also allow routes that depend on get_current_user only if explicitly allowlisted
        pytest.fail(
            f"Route {method} {path} has no permission/platform guard and is not in "
            f"UNPERMITTED_ROUTE_ALLOWLIST (deps: {names})"
        )


def test_require_role_appears_in_no_router_file():
    # Three statutory read routes in payroll/router.py (list_statutory_rates,
    # list_pt_slabs, list_tax_slabs) are pending their own permission-matrix package.
    allowed_legacy = {"app/modules/payroll/router.py": 3}
    router_files = sorted(pathlib.Path("app/modules").glob("*/router.py"))
    assert router_files, "Expected router files under app/modules/*/router.py"
    for path in router_files:
        text = path.read_text(encoding="utf-8")
        count = text.count("require_role(")
        expected = allowed_legacy.get(path.as_posix(), 0)
        assert count == expected, f"Expected {expected} require_role( in {path}, found {count}"


def test_every_require_permission_key_exists_in_catalogue():
    pattern = re.compile(r'require_permission\(\s*["\']([^"\']+)["\']')
    for path in pathlib.Path("app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for key in pattern.findall(text):
            assert key in CATALOGUE_DATA, (
                f"Permission key {key!r} in {path} missing from permission_catalogue.py"
            )


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/payroll/statutory-rates",
        "/api/v1/payroll/pt-slabs",
        "/api/v1/payroll/tax-slabs?financial_year=2025-26",
    ],
)
def test_statutory_read_routes_permission_gating(client, company_a: TenantContext, path: str):
    # HR admin has payroll.statutory_config:view -> 200
    resp_ok = client.get(path, headers=company_a.hr_headers)
    assert resp_ok.status_code == 200

    # Regular employee lacks payroll.statutory_config:view -> 403
    resp_denied = client.get(path, headers=company_a.employee_headers)
    assert resp_denied.status_code == 403


def test_download_file_bad_signature_same_response_for_real_and_random_id(
    client, db, company_a: TenantContext
):
    from app.db.rls import bind_tenant_to_session

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    file_obj = FileObject(
        company_id=company_a.company_id,
        file_name="secret.pdf",
        file_type="application/pdf",
        file_size=123,
        storage_path=f"/nowhere/{uuid.uuid4().hex}.pdf",
    )
    db.add(file_obj)
    db.flush()

    expires = 4102444800  # 2100-01-01T00:00:00Z
    bad_sig = "0" * 64

    resp_real = client.get(
        f"/api/v1/files/download/{file_obj.id}?expires={expires}&signature={bad_sig}"
    )
    resp_fake = client.get(
        f"/api/v1/files/download/{uuid.uuid4()}?expires={expires}&signature={bad_sig}"
    )

    assert resp_real.status_code == 404
    assert resp_fake.status_code == 404
    body_real = {k: v for k, v in resp_real.json()["error"].items() if k != "request_id"}
    body_fake = {k: v for k, v in resp_fake.json()["error"].items() if k != "request_id"}
    assert body_real == body_fake
