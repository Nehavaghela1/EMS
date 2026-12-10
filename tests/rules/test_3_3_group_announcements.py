"""Package 3.3 — announcements use groups.

A1  HR posts to a group: its members see the post, others do not, HR sees everything.
A2  A department post is stored with the department's product-kept group and reaches
    exactly that department; deleting the department still hides it.
A3  A manager may post to their own department, directly or through its group, but not
    to another department's group or to any other group (403).
A4  Naming both a department and a group is refused (422); a group of another company
    or no group at all answers 404.
A5  Membership is live: someone who joins the group later sees the post.
A6  A group still used by an announcement cannot be deleted (409); once the post is
    deleted, it can.
A7  A department post without a group (one the backfill did not reach) still follows
    the rule from before groups.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Department, Employee, EmployeeGroup
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import Announcement
from tests.conftest import TenantContext

ANN = "/api/v1/announcements"
GROUPS = "/api/v1/groups"


def _dept(client: TestClient, tenant: TenantContext, name: str) -> str:
    resp = client.post(
        "/api/v1/departments",
        headers=tenant.hr_headers,
        json={"name": f"{name}-{uuid.uuid4().hex[:4]}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _person(
    client: TestClient, db: Session, tenant: TenantContext, role: UserRole, **fields
) -> tuple[str, dict[str, str]]:
    """An employee with their own login, so they can read announcements."""
    resp = client.post(
        "/api/v1/employees",
        headers=tenant.hr_headers,
        json={
            "first_name": "P",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": utcnow().date().isoformat(),
            **fields,
        },
    )
    assert resp.status_code == 201, resp.text
    emp_id = resp.json()["id"]
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    user = User(
        company_id=tenant.company_id,
        email=f"{role.value}-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("Test1234pass!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.get(Employee, uuid.UUID(emp_id)).user_id = user.id
    db.commit()
    token = create_access_token(
        sub=str(user.id), company_id=str(tenant.company_id), role=role.value
    )
    return emp_id, {"Authorization": f"Bearer {token}"}


def _post(client: TestClient, headers: dict, **body) -> object:
    return client.post(ANN, headers=headers, json={"title": "Hello", "content": "Body", **body})


def _titles(client: TestClient, headers: dict) -> set[str]:
    resp = client.get(ANN, headers=headers)
    assert resp.status_code == 200, resp.text
    return {a["title"] for a in resp.json()}


@pytest.fixture
def org(client: TestClient, db: Session, company_a: TenantContext) -> dict:
    sales, eng = _dept(client, company_a, "Sales"), _dept(client, company_a, "Eng")
    s_id, s_h = _person(client, db, company_a, UserRole.employee, department_id=sales)
    e_id, e_h = _person(client, db, company_a, UserRole.employee, department_id=eng, level="L2")
    m_id, m_h = _person(client, db, company_a, UserRole.manager, department_id=sales)
    return {
        "sales": sales,
        "eng": eng,
        "sales_emp": (s_id, s_h),
        "eng_emp": (e_id, e_h),
        "sales_mgr": (m_id, m_h),
    }


def test_A1_hr_posts_to_a_group(client, company_a, org):
    group = client.post(
        GROUPS,
        headers=company_a.hr_headers,
        json={
            "name": "L2s",
            "conditions": [{"field": "level", "operator": "in", "values": ["L2"]}],
        },
    ).json()
    resp = _post(client, company_a.hr_headers, title="For L2", group_id=group["id"])
    assert resp.status_code == 201, resp.text
    assert resp.json()["group_id"] == group["id"]

    assert "For L2" in _titles(client, org["eng_emp"][1])
    assert "For L2" not in _titles(client, org["sales_emp"][1])
    assert "For L2" in _titles(client, company_a.hr_headers)


def test_A2_a_department_post_uses_the_department_group(client, db, company_a, org):
    resp = _post(client, company_a.hr_headers, title="Sales only", department_id=org["sales"])
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["department_id"] == org["sales"] and body["group_id"] is not None

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    group = db.get(EmployeeGroup, uuid.UUID(body["group_id"]))
    assert group is not None and group.system_key == f"department:{org['sales']}"

    assert "Sales only" in _titles(client, org["sales_emp"][1])
    assert "Sales only" not in _titles(client, org["eng_emp"][1])

    # A second post to the same department reuses the group.
    again = _post(client, company_a.hr_headers, title="Sales 2", department_id=org["sales"]).json()
    assert again["group_id"] == body["group_id"]

    db.get(Department, uuid.UUID(org["sales"])).deleted_at = utcnow()
    db.commit()
    assert "Sales only" not in _titles(client, org["sales_emp"][1])


def test_A3_what_a_manager_may_post_to(client, company_a, org):
    mgr = org["sales_mgr"][1]
    assert _post(client, mgr, title="Own", department_id=org["sales"]).status_code == 201
    assert _post(client, mgr, department_id=org["eng"]).status_code == 403

    own_group = _post(client, company_a.hr_headers, department_id=org["sales"]).json()["group_id"]
    eng_group = _post(client, company_a.hr_headers, department_id=org["eng"]).json()["group_id"]
    assert _post(client, mgr, title="Via group", group_id=own_group).status_code == 201
    assert _post(client, mgr, group_id=eng_group).status_code == 403

    custom = client.post(GROUPS, headers=company_a.hr_headers, json={"name": "Custom"}).json()
    assert _post(client, mgr, group_id=custom["id"]).status_code == 403
    assert "Via group" in _titles(client, org["sales_emp"][1])


def test_A4_bad_audiences(client, company_a, company_b, org):
    group = client.post(GROUPS, headers=company_a.hr_headers, json={"name": "G"}).json()
    both = _post(client, company_a.hr_headers, department_id=org["sales"], group_id=group["id"])
    assert both.status_code == 422, both.text
    other = client.post(GROUPS, headers=company_b.hr_headers, json={"name": "Theirs"}).json()
    assert _post(client, company_a.hr_headers, group_id=other["id"]).status_code == 404
    assert _post(client, company_a.hr_headers, group_id=str(uuid.uuid4())).status_code == 404


def test_A5_membership_is_live(client, company_a, org):
    group = client.post(GROUPS, headers=company_a.hr_headers, json={"name": "Later"}).json()
    _post(client, company_a.hr_headers, title="Late joiner", group_id=group["id"])
    assert "Late joiner" not in _titles(client, org["sales_emp"][1])
    resp = client.put(
        f"{GROUPS}/{group['id']}",
        headers=company_a.hr_headers,
        json={
            "name": "Later",
            "members": [{"employee_id": org["sales_emp"][0], "mode": "include"}],
        },
    )
    assert resp.status_code == 200, resp.text
    assert "Late joiner" in _titles(client, org["sales_emp"][1])


def test_A6_a_group_in_use_cannot_be_deleted(client, company_a, org):
    group = client.post(GROUPS, headers=company_a.hr_headers, json={"name": "Used"}).json()
    post = _post(client, company_a.hr_headers, group_id=group["id"]).json()
    resp = client.delete(f"{GROUPS}/{group['id']}", headers=company_a.hr_headers)
    assert resp.status_code == 409, resp.text
    assert "1 announcement" in resp.text
    assert client.delete(f"{ANN}/{post['id']}", headers=company_a.hr_headers).status_code in (
        200,
        204,
    )
    assert client.delete(f"{GROUPS}/{group['id']}", headers=company_a.hr_headers).status_code == 204


def test_A7_a_department_post_without_a_group_keeps_the_old_rule(client, db, company_a, org):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(
        Announcement(
            company_id=company_a.company_id,
            title="Legacy",
            content="Body",
            target_role="all",
            department_id=uuid.UUID(org["sales"]),
        )
    )
    db.commit()
    assert "Legacy" in _titles(client, org["sales_emp"][1])
    assert "Legacy" not in _titles(client, org["eng_emp"][1])
    rows = db.scalars(select(Announcement).where(Announcement.title == "Legacy")).all()
    assert rows[0].group_id is None
