"""Package 9.5 — projects on groups.

P1  Only someone who manages the project adds members: HR level, the project's manager,
    or a member with the manager role. Any other manager gets 404, as for a project
    they cannot see (before 9.5 any manager could add people to any project).
P2  A whole group's members are added in one step: everyone not yet a member, with no
    billing rate (rates stay per person, HR only); already-members are skipped and
    counted. Each new member is notified; one audit row records the group and counts.
P3  The project's manager may add from a group; another manager gets 404.
P4  Another company's group is 404; a group with nobody in it adds nobody.
P5  The route is rate limited with a clean 429.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.platform.models import AuditLog, Notification
from tests.rules.test_7_5_7_7_time_and_costs import (  # noqa: F401  (fixture)
    _auth_headers,
    _create_project_with_members,
    p3_setup,
)


@pytest.fixture
def ts(request: pytest.FixtureRequest) -> dict[str, Any]:
    return request.getfixturevalue("p3_setup")


def _group(client: TestClient, ts: dict[str, Any], *employees) -> str:
    resp = client.post(
        "/api/v1/groups",
        headers=_auth_headers(ts["hr_u"]),
        json={
            "name": f"Team {uuid.uuid4().hex[:4]}",
            "members": [{"employee_id": str(e.id), "mode": "include"} for e in employees],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _members(client: TestClient, ts: dict[str, Any], project_id: str) -> set[str]:
    resp = client.get(f"/api/v1/projects/{project_id}/members", headers=_auth_headers(ts["hr_u"]))
    assert resp.status_code == 200, resp.text
    return {m["employee_id"] for m in resp.json()}


def test_P1_only_project_managers_add_members(client: TestClient, ts: dict[str, Any]):
    project_id, _ = _create_project_with_members(client, ts)
    body = {"employee_id": str(ts["emp2_e"].id), "role": "member"}
    other = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=_auth_headers(ts["other_mgr_u"]),
        json=body,
    )
    assert other.status_code == 404, other.text
    assert str(ts["emp2_e"].id) not in _members(client, ts, project_id)
    mine = client.post(
        f"/api/v1/projects/{project_id}/members", headers=_auth_headers(ts["pm_u"]), json=body
    )
    assert mine.status_code == 201, mine.text


def test_P1b_only_project_managers_remove_members(client: TestClient, ts: dict[str, Any]):
    project_id, _ = _create_project_with_members(client, ts)
    url = f"/api/v1/projects/{project_id}/members/{ts['emp1_e'].id}"
    assert client.delete(url, headers=_auth_headers(ts["other_mgr_u"])).status_code == 404
    assert str(ts["emp1_e"].id) in _members(client, ts, project_id)
    assert client.delete(url, headers=_auth_headers(ts["pm_u"])).status_code == 204


def test_P2_add_a_whole_group(client: TestClient, db: Session, ts: dict[str, Any]):
    project_id, _ = _create_project_with_members(client, ts)  # emp1 is already a member
    group = _group(client, ts, ts["emp1_e"], ts["emp2_e"], ts["non_member_emp_e"])
    resp = client.post(
        f"/api/v1/projects/{project_id}/members/from-group",
        headers=_auth_headers(ts["hr_u"]),
        json={"group_id": group, "role": "member"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert sorted(body["added"]) == sorted([str(ts["emp2_e"].id), str(ts["non_member_emp_e"].id)])
    assert body["already_members"] == 1
    assert _members(client, ts, project_id) >= {
        str(ts["emp1_e"].id),
        str(ts["emp2_e"].id),
        str(ts["non_member_emp_e"].id),
    }
    notified = {
        n.user_id
        for n in db.scalars(select(Notification).where(Notification.type == "project_member_added"))
    }
    assert {ts["emp2_u"].id, ts["non_member_emp_u"].id} <= notified
    audit = db.scalars(select(AuditLog).where(AuditLog.action == "add_members_from_group")).one()
    assert audit.details == {"group_id": group, "added": 2, "already_members": 1}
    # Running it again adds nobody.
    again = client.post(
        f"/api/v1/projects/{project_id}/members/from-group",
        headers=_auth_headers(ts["hr_u"]),
        json={"group_id": group},
    )
    assert again.json() == {"added": [], "already_members": 3}


def test_P3_project_manager_yes_other_manager_no(client: TestClient, ts: dict[str, Any]):
    project_id, _ = _create_project_with_members(client, ts)
    group = _group(client, ts, ts["emp2_e"])
    url = f"/api/v1/projects/{project_id}/members/from-group"
    other = client.post(url, headers=_auth_headers(ts["other_mgr_u"]), json={"group_id": group})
    assert other.status_code == 404
    assert str(ts["emp2_e"].id) not in _members(client, ts, project_id)
    mine = client.post(url, headers=_auth_headers(ts["pm_u"]), json={"group_id": group})
    assert mine.status_code == 200, mine.text
    assert mine.json()["added"] == [str(ts["emp2_e"].id)]
    # An employee cannot use it at all.
    emp = client.post(url, headers=_auth_headers(ts["emp1_u"]), json={"group_id": group})
    assert emp.status_code in (403, 404)


def test_P4_foreign_or_empty_group(client: TestClient, ts: dict[str, Any]):
    project_id, _ = _create_project_with_members(client, ts)
    url = f"/api/v1/projects/{project_id}/members/from-group"
    hr = _auth_headers(ts["hr_u"])
    assert client.post(url, headers=hr, json={"group_id": str(uuid.uuid4())}).status_code == 404
    empty = _group(client, ts)
    resp = client.post(url, headers=hr, json={"group_id": empty})
    assert resp.status_code == 200
    assert resp.json() == {"added": [], "already_members": 0}


def test_P5_rate_limited(client: TestClient, limits_on, ts: dict[str, Any]):
    url = f"/api/v1/projects/{uuid.uuid4()}/members/from-group"
    hr = _auth_headers(ts["hr_u"])
    codes = [
        client.post(url, headers=hr, json={"group_id": str(uuid.uuid4())}).status_code
        for _ in range(32)
    ]
    assert codes.index(429) == 30, codes
