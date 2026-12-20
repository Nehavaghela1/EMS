"""Package 9A Part F — performance jobs are granted separately.

Building templates (and the KRA / skill / competency libraries), running cycles,
setting multi-rater rules and publishing results are different jobs. Taking one
grant away from HR closes exactly that job's routes and leaves the others open.

A request that passes the guard fails later for its empty body or unknown id
(422 / 404); only the guard answers 403.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import (
    PermissionLevel,
    PermissionMode,
    PermissionScope,
    RolePermission,
    UserRole,
)
from tests.conftest import TenantContext, _make_user_headers

P = "/api/v1/performance"
CYCLE_ID = str(uuid.uuid4())

JOBS = {
    "performance.templates": [("POST", f"{P}/templates"), ("POST", f"{P}/kras")],
    "performance.cycles": [("POST", f"{P}/cycles")],
    "performance.multirater": [("POST", f"{P}/multi-rater-types")],
    "performance.publish": [("POST", f"{P}/cycles/{CYCLE_ID}/publish")],
}


def _take_away(db: Session, tenant: TenantContext, key: str) -> None:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    db.add(
        RolePermission(
            company_id=tenant.company_id,
            role=UserRole.hr_admin,
            permission_key=key,
            level=PermissionLevel.none,
            scope=PermissionScope.company,
            mode=PermissionMode.direct,
        )
    )
    db.commit()


@pytest.mark.parametrize("removed", sorted(JOBS))
def test_taking_one_job_away_closes_only_that_job(
    client: TestClient, db: Session, company_a: TenantContext, removed: str
):
    _take_away(db, company_a, removed)
    for key, routes in JOBS.items():
        for method, url in routes:
            status = client.request(method, url, headers=company_a.hr_headers, json={}).status_code
            if key == removed:
                assert status == 403, (removed, method, url, status)
            else:
                assert status != 403, (removed, key, method, url, status)


def test_by_default_hr_and_owner_hold_every_job(
    client: TestClient, db: Session, company_a: TenantContext
):
    owner = _make_user_headers(db, company_a.company_id, UserRole.owner)
    for headers in (company_a.hr_headers, owner):
        for routes in JOBS.values():
            for method, url in routes:
                assert client.request(method, url, headers=headers, json={}).status_code != 403
