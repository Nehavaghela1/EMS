"""Package 10.1 — /auth/me tells the screens what the caller may open.

G1  `grants` holds the caller's live grant (level, scope, mode) for every feature key
    they have any access to, and nothing for a key at "no access".
G2  It follows the company's matrix: a change on Roles and permissions shows at once.
G3  It is the caller's own role only (an employee never sees HR's grants), and a
    company's change never reaches another company.
"""

from fastapi.testclient import TestClient

from app.core.permissions import CATALOGUE, catalogue_default
from app.modules.identity.models import PermissionLevel, UserRole
from tests.conftest import TenantContext, _make_user_headers

ME = "/api/v1/auth/me"
PERMS = "/api/v1/companies/me/permissions"


def test_G1_grants_follow_the_catalogue(client: TestClient, company_a: TenantContext):
    grants = client.get(ME, headers=company_a.employee_headers).json()["grants"]
    expected = {
        key
        for key in CATALOGUE
        if catalogue_default(key, UserRole.employee).level != PermissionLevel.none
    }
    assert set(grants) == expected
    assert grants["payroll.payslips"] == {"level": "view", "scope": "own", "mode": "direct"}
    assert "payroll.structures" not in grants


def test_G2_a_matrix_change_shows_at_once(client: TestClient, db, company_a: TenantContext):
    owner = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    assert (
        "payroll.overtime" not in client.get(ME, headers=company_a.manager_headers).json()["grants"]
    )
    resp = client.put(
        PERMS,
        headers=owner,
        json={
            "changes": [
                {"key": "payroll.overtime", "role": "manager", "level": "view", "scope": "company"}
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    grants = client.get(ME, headers=company_a.manager_headers).json()["grants"]
    assert grants["payroll.overtime"] == {"level": "view", "scope": "company", "mode": "direct"}


def test_G3_own_role_and_own_company_only(
    client: TestClient, db, company_a: TenantContext, company_b: TenantContext
):
    owner = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    client.put(
        PERMS,
        headers=owner,
        json={
            "changes": [
                {"key": "payroll.overtime", "role": "hr_admin", "level": "none", "scope": "company"}
            ]
        },
    )
    assert "payroll.overtime" not in client.get(ME, headers=company_a.hr_headers).json()["grants"]
    assert "payroll.overtime" in client.get(ME, headers=company_b.hr_headers).json()["grants"]
    assert (
        "payroll.structures"
        not in client.get(ME, headers=company_a.employee_headers).json()["grants"]
    )
