"""Package 9.4 — an appraisal cycle for one group.

C1  A cycle may name a group (from the Groups screen); it is returned and audited. A
    group from another company is 404. Without a group a cycle is for everyone, as before.
C2  Activating a group cycle notifies only the group's members.
C3  Goals: only for the group's members (409 for anyone else), whoever sets them.
C4  The appraisal summary: only for the group's members (409 otherwise).
C5  The report counts only the group's members.
C6  The group can be changed, or cleared with null, while the cycle is a draft; not once
    it is active (409).
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.platform.models import AuditLog, Notification
from tests.rules.test_6_1_6_2_cycles_and_goals import (  # noqa: F401  (fixture)
    _auth_headers,
    p1_setup,
)

CYCLES = "/api/v1/performance/cycles"
GOALS = "/api/v1/performance/goals"


@pytest.fixture
def g(request: pytest.FixtureRequest, client: TestClient) -> dict[str, Any]:
    """p1_setup plus a group holding only emp_a (not other_emp_a)."""
    setup = request.getfixturevalue("p1_setup")
    hr = _auth_headers(setup["hr_a"])
    group = client.post(
        "/api/v1/groups",
        headers=hr,
        json={
            "name": "Sales",
            "members": [{"employee_id": str(setup["emp_a"].id), "mode": "include"}],
        },
    )
    assert group.status_code == 201, group.text
    return {**setup, "hr": hr, "group_id": group.json()["id"]}


def _cycle(client: TestClient, g: dict[str, Any], **extra: Any) -> dict:
    body = {
        "name": f"FY {uuid.uuid4().hex[:4]}",
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
    }
    body.update(extra)
    resp = client.post(CYCLES, headers=g["hr"], json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _activate(client: TestClient, g: dict[str, Any], cycle_id: str) -> None:
    resp = client.put(f"{CYCLES}/{cycle_id}", headers=g["hr"], json={"status": "active"})
    assert resp.status_code == 200, resp.text


def test_C1_a_cycle_for_a_group(client: TestClient, db: Session, g: dict[str, Any]):
    cycle = _cycle(client, g, group_id=g["group_id"])
    assert cycle["group_id"] == g["group_id"]
    audit = db.scalars(
        select(AuditLog).where(
            AuditLog.company_id == g["cid_a"], AuditLog.action == "PERFORMANCE_CYCLE_CREATED"
        )
    ).one()
    assert audit.details["group_id"] == g["group_id"]
    # Another company's group, or none at all.
    other = client.post(
        "/api/v1/groups", headers=_auth_headers(g["hr_b"]), json={"name": "B team"}
    ).json()
    resp = client.post(
        CYCLES,
        headers=g["hr"],
        json={
            "name": "X",
            "start_date": "2027-01-01",
            "end_date": "2027-06-30",
            "group_id": other["id"],
        },
    )
    assert resp.status_code == 404
    assert (
        _cycle(client, g, name="All", start_date="2027-07-01", end_date="2027-12-31")["group_id"]
        is None
    )


def test_C2_activation_notifies_members_only(client: TestClient, db: Session, g: dict[str, Any]):
    cycle = _cycle(client, g, group_id=g["group_id"])
    _activate(client, g, cycle["id"])
    notified = {
        n.user_id
        for n in db.scalars(
            select(Notification).where(
                Notification.company_id == g["cid_a"],
                Notification.type == "performance_cycle_activated",
            )
        )
    }
    assert g["emp_user_a"].id in notified
    assert g["other_emp_user_a"].id not in notified


def test_C3_goals_only_for_members(client: TestClient, g: dict[str, Any]):
    cycle = _cycle(client, g, group_id=g["group_id"])
    _activate(client, g, cycle["id"])

    def goal(headers: dict, emp) -> int:
        return client.post(
            GOALS,
            headers=headers,
            json={
                "cycle_id": cycle["id"],
                "employee_id": str(emp.id),
                "goals": [{"title": "T", "weightage": 20}],
            },
        ).status_code

    assert goal(_auth_headers(g["emp_user_a"]), g["emp_a"]) == 201
    assert goal(_auth_headers(g["other_emp_user_a"]), g["other_emp_a"]) == 409
    assert goal(g["hr"], g["other_emp_a"]) == 409
    assert goal(g["hr"], g["emp_a"]) == 201


def test_C4_summary_only_for_members(client: TestClient, g: dict[str, Any]):
    cycle = _cycle(client, g, group_id=g["group_id"])
    _activate(client, g, cycle["id"])
    body = {"cycle_id": cycle["id"], "overall_comments": "x"}
    resp = client.post(
        f"/api/v1/performance/summary/{g['other_emp_a'].id}", headers=g["hr"], json=body
    )
    assert resp.status_code == 409, resp.text
    assert "not in the group" in resp.json()["error"]["message"]


def test_C5_report_counts_members_only(client: TestClient, g: dict[str, Any]):
    cycle = _cycle(client, g, group_id=g["group_id"])
    _activate(client, g, cycle["id"])
    report = client.get("/api/v1/performance/report", headers=g["hr"])
    assert report.status_code == 200, report.text
    assert report.json()["total_employees"] == 1


def test_C6_group_changes_only_while_draft(client: TestClient, g: dict[str, Any]):
    cycle = _cycle(client, g)
    url = f"{CYCLES}/{cycle['id']}"
    set_group = client.put(url, headers=g["hr"], json={"group_id": g["group_id"]})
    assert set_group.status_code == 200, set_group.text
    assert set_group.json()["group_id"] == g["group_id"]
    cleared = client.put(url, headers=g["hr"], json={"group_id": None})
    assert cleared.json()["group_id"] is None
    # A deadline change alone leaves the group as it is.
    client.put(url, headers=g["hr"], json={"group_id": g["group_id"]})
    kept = client.put(url, headers=g["hr"], json={"self_review_deadline": "2026-11-30"})
    assert kept.json()["group_id"] == g["group_id"]
    _activate(client, g, cycle["id"])
    assert client.put(url, headers=g["hr"], json={"group_id": None}).status_code == 409
