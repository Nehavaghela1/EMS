"""Package 1.9 — the Roles and permissions screen's API.

R1  The owner reads the whole matrix: every catalogue key x the four company roles,
    each cell with its current grant, its shipped default and whether it is custom.
R2  HR admin may read the matrix but not change it; manager, employee and
    super_admin may not read it.
R3  A saved cell takes effect on the real route: closing locations for employees
    refuses them, and nobody else changes.
R4  A saved cell can widen too: an employee granted view on the screen can open it.
R5  Saving a cell back to its default removes the override row; the change and the
    revert are both audited with from and to.
R6  A change to the value a cell already has stores nothing and audits nothing.
R7  Bad input is refused with 422 and nothing is stored, even when the same request
    also carries a valid change: the owner column, super_admin, an unknown key,
    a scope no service enforces, a repeated cell, an empty or unexpected body.
R8  Nobody changes their own role's cells: an HR admin given configure on the screen
    may change manager cells but not HR admin cells.
R9  One company's matrix is invisible to another and never changes its routes.
R10 Both routes are rate-limited per user, 30 a minute, with a clean 429.
R11 Only the owner changes the company.permissions row, for any role.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import CATALOGUE
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import RolePermission, UserRole
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext, _make_tenant, _make_user_headers, rate_limits

URL = "/api/v1/companies/me/permissions"
LOCATIONS = "/api/v1/companies/locations"


@pytest.fixture
def owner_a(db: Session, company_a: TenantContext) -> dict[str, str]:
    headers = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    return headers


def _change(key: str, role: str, level: str, scope: str = "company") -> dict[str, str]:
    return {"key": key, "role": role, "level": level, "scope": scope}


def _cell(body: dict, key: str, role: str) -> dict:
    row = next(r for r in body["rows"] if r["key"] == key)
    return next(c for c in row["cells"] if c["role"] == role)


def _rows(db: Session, company_id: uuid.UUID) -> list[RolePermission]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    return list(db.scalars(select(RolePermission).where(RolePermission.company_id == company_id)))


def _audits(db: Session, company_id: uuid.UUID) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.company_id == company_id, AuditLog.action == "PERMISSIONS_UPDATED")
            .order_by(AuditLog.created_at)
        )
    )


def test_R1_owner_reads_the_whole_matrix(client: TestClient, owner_a):
    resp = client.get(URL, headers=owner_a)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["roles"] == ["owner", "hr_admin", "manager", "employee"]
    assert body["scopes"] == ["own", "team", "company"]
    assert body["can_edit"] is True
    assert [r["key"] for r in body["rows"]] == sorted(CATALOGUE)
    for row in body["rows"]:
        assert row["area"] == row["key"].split(".")[0]
        assert row["description"] == CATALOGUE[row["key"]].description
        assert [c["role"] for c in row["cells"]] == body["roles"]
        for cell in row["cells"]:
            default = CATALOGUE[row["key"]].default_for(UserRole(cell["role"]))
            assert (cell["level"], cell["default_level"]) == (default.level, default.level)
            assert cell["is_custom"] is False
            assert cell["editable"] is (cell["role"] != "owner")
    # The screen's own row: owner configures, HR reads, nobody else.
    assert _cell(body, "company.permissions", "owner")["level"] == "configure"
    assert _cell(body, "company.permissions", "hr_admin")["level"] == "view"
    assert _cell(body, "company.permissions", "manager")["level"] == "none"


def test_R2_who_may_read_and_save(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers
):
    hr = client.get(URL, headers=company_a.hr_headers)
    assert hr.status_code == 200, hr.text
    assert hr.json()["can_edit"] is False
    assert all(not c["editable"] for r in hr.json()["rows"] for c in r["cells"])

    for headers in (company_a.manager_headers, company_a.employee_headers, super_admin_headers):
        assert client.get(URL, headers=headers).status_code == 403

    body = {"changes": [_change("company.locations", "employee", "none")]}
    for headers in (
        company_a.hr_headers,
        company_a.manager_headers,
        company_a.employee_headers,
        super_admin_headers,
    ):
        assert client.put(URL, headers=headers, json=body).status_code == 403
    assert _rows(db, company_a.company_id) == []


def test_R3_a_saved_cell_closes_the_real_route(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    assert client.get(LOCATIONS, headers=company_a.employee_headers).status_code == 200

    resp = client.put(
        URL, headers=owner_a, json={"changes": [_change("company.locations", "employee", "none")]}
    )
    assert resp.status_code == 200, resp.text
    cell = _cell(resp.json(), "company.locations", "employee")
    assert (cell["level"], cell["default_level"], cell["is_custom"]) == ("none", "view", True)

    assert client.get(LOCATIONS, headers=company_a.employee_headers).status_code == 403
    assert client.get(LOCATIONS, headers=company_a.manager_headers).status_code == 200
    assert client.get(LOCATIONS, headers=company_a.hr_headers).status_code == 200


def test_R4_a_saved_cell_opens_the_real_route(
    client: TestClient, company_a: TenantContext, owner_a
):
    assert client.get(URL, headers=company_a.employee_headers).status_code == 403
    resp = client.put(
        URL,
        headers=owner_a,
        json={"changes": [_change("company.permissions", "employee", "view")]},
    )
    assert resp.status_code == 200, resp.text
    opened = client.get(URL, headers=company_a.employee_headers)
    assert opened.status_code == 200, opened.text
    assert opened.json()["can_edit"] is False


def test_R5_revert_to_default_removes_the_row_and_both_are_audited(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    change = _change("time_leave.shifts", "manager", "operate", "team")
    default = CATALOGUE["time_leave.shifts"].default_for(UserRole.manager)
    default_label = f"{default.level.value}/{default.scope.value}"
    assert default_label != "operate/team"

    assert client.put(URL, headers=owner_a, json={"changes": [change]}).status_code == 200
    rows = _rows(db, company_a.company_id)
    assert [(r.role, r.permission_key, r.level.value, r.scope.value) for r in rows] == [
        (UserRole.manager, "time_leave.shifts", "operate", "team")
    ]

    back = _change("time_leave.shifts", "manager", default.level.value, default.scope.value)
    resp = client.put(URL, headers=owner_a, json={"changes": [back]})
    assert resp.status_code == 200, resp.text
    assert _cell(resp.json(), "time_leave.shifts", "manager")["is_custom"] is False
    assert _rows(db, company_a.company_id) == []

    audits = _audits(db, company_a.company_id)
    assert [a.details for a in audits] == [
        {
            "changes": [
                {
                    "key": "time_leave.shifts",
                    "role": "manager",
                    "from": default_label,
                    "to": "operate/team",
                }
            ]
        },
        {
            "changes": [
                {
                    "key": "time_leave.shifts",
                    "role": "manager",
                    "from": "operate/team",
                    "to": default_label,
                }
            ]
        },
    ]
    assert all(a.entity_id == company_a.company_id for a in audits)


def test_R6_an_unchanged_cell_stores_and_audits_nothing(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    default = CATALOGUE["company.locations"].default_for(UserRole.manager)
    same = _change("company.locations", "manager", default.level.value, default.scope.value)
    resp = client.put(URL, headers=owner_a, json={"changes": [same]})
    assert resp.status_code == 200, resp.text
    assert _rows(db, company_a.company_id) == []
    assert _audits(db, company_a.company_id) == []


@pytest.mark.parametrize(
    "bad",
    [
        [_change("company.locations", "owner", "view")],
        [_change("company.locations", "super_admin", "view")],
        [_change("company.no_such_key", "employee", "view")],
        [_change("company.locations", "employee", "view", "department")],
        [_change("company.locations", "employee", "view", "location")],
        [
            _change("company.locations", "employee", "none"),
            _change("company.locations", "employee", "view"),
        ],
        [_change("company.locations", "employee", "everything")],
        [{**_change("company.locations", "employee", "none"), "company_id": str(uuid.uuid4())}],
        [],
    ],
    ids=[
        "owner-column",
        "super-admin",
        "unknown-key",
        "department-scope",
        "location-scope",
        "repeated-cell",
        "unknown-level",
        "extra-field",
        "empty",
    ],
)
def test_R7_bad_input_is_refused_and_nothing_is_stored(
    client: TestClient, db: Session, company_a: TenantContext, owner_a, bad: list
):
    valid = _change("hr.departments", "manager", "none")
    resp = client.put(URL, headers=owner_a, json={"changes": [valid, *bad] if bad else []})
    assert resp.status_code == 422, resp.text
    assert _rows(db, company_a.company_id) == []
    assert _audits(db, company_a.company_id) == []


def test_R8_nobody_changes_their_own_role(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    grant = _change("company.permissions", "hr_admin", "configure")
    assert client.put(URL, headers=owner_a, json={"changes": [grant]}).status_code == 200

    matrix = client.get(URL, headers=company_a.hr_headers).json()
    assert matrix["can_edit"] is True
    assert _cell(matrix, "company.locations", "hr_admin")["editable"] is False
    assert _cell(matrix, "company.locations", "owner")["editable"] is False
    assert _cell(matrix, "company.locations", "manager")["editable"] is True

    own = {"changes": [_change("payroll.runs", "hr_admin", "configure")]}
    resp = client.put(URL, headers=company_a.hr_headers, json=own)
    assert resp.status_code == 422, resp.text
    assert "own role" in resp.text

    other = {"changes": [_change("company.locations", "manager", "none")]}
    assert client.put(URL, headers=company_a.hr_headers, json=other).status_code == 200
    stored = {(r.role, r.permission_key) for r in _rows(db, company_a.company_id)}
    assert stored == {
        (UserRole.hr_admin, "company.permissions"),
        (UserRole.manager, "company.locations"),
    }


def test_R9_one_company_never_sees_or_changes_another(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    company_b = _make_tenant(db, name="Company B", code=f"COB{uuid.uuid4().hex[:5].upper()}")
    owner_b = _make_user_headers(db, company_b.company_id, UserRole.owner)
    db.commit()

    close = {"changes": [_change("company.locations", "employee", "none")]}
    assert client.put(URL, headers=owner_b, json=close).status_code == 200

    matrix_a = client.get(URL, headers=owner_a).json()
    assert _cell(matrix_a, "company.locations", "employee")["is_custom"] is False
    assert client.get(LOCATIONS, headers=company_a.employee_headers).status_code == 200
    assert client.get(LOCATIONS, headers=company_b.employee_headers).status_code == 403
    assert _rows(db, company_a.company_id) == []
    assert _audits(db, company_a.company_id) == []


def test_R10_rate_limited_with_a_clean_429(client: TestClient, owner_a):
    body = {"changes": [_change("company.locations", "employee", "view")]}
    with rate_limits():
        for i in range(30):
            assert client.get(URL, headers=owner_a).status_code == 200, i
        assert client.get(URL, headers=owner_a).status_code == 429
    with rate_limits():
        for i in range(30):
            assert client.put(URL, headers=owner_a, json=body).status_code == 200, i
        assert client.put(URL, headers=owner_a, json=body).status_code == 429


def test_R11_only_the_owner_changes_who_manages_permissions(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    """R11: an HR admin delegated configure on the screen may change every other key,
    but not the company.permissions row: otherwise HR could give a manager configure
    there, and the manager could then raise HR (two steps to full access)."""
    grant = _change("company.permissions", "hr_admin", "configure")
    assert client.put(URL, headers=owner_a, json={"changes": [grant]}).status_code == 200

    matrix = client.get(URL, headers=company_a.hr_headers).json()
    assert _cell(matrix, "company.permissions", "manager")["editable"] is False
    assert _cell(matrix, "company.permissions", "employee")["editable"] is False
    assert _cell(matrix, "payroll.runs", "manager")["editable"] is True

    escalate = {"changes": [_change("company.permissions", "manager", "configure")]}
    resp = client.put(URL, headers=company_a.hr_headers, json=escalate)
    assert resp.status_code == 422, resp.text
    assert "only the owner" in resp.text.lower()

    other = {"changes": [_change("payroll.runs", "manager", "view")]}
    assert client.put(URL, headers=company_a.hr_headers, json=other).status_code == 200
    stored = {(r.role, r.permission_key) for r in _rows(db, company_a.company_id)}
    assert stored == {
        (UserRole.hr_admin, "company.permissions"),
        (UserRole.manager, "payroll.runs"),
    }

    # The owner still may.
    by_owner = {"changes": [_change("company.permissions", "manager", "view")]}
    assert client.put(URL, headers=owner_a, json=by_owner).status_code == 200
