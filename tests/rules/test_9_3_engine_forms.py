"""Package 9.3 — goals and timesheet entries decided through the approval engine.

Two new forms, `goal` and `timesheet`, each configurable on the Approvals screen.
Their shipped flows keep the rule from before the engine exactly:

G1  Goal, shipped flow: the direct reporting manager (or HR) approves; a manager higher
    up the chain or elsewhere is refused (403), as before.
G2  Goal, a two-level flow (direct manager, then HR): the manager's approval leaves
    the goal pending and moves it on (audited); HR settles it.
    HR, named only on level 2, may not settle it before the manager.
G3  Goal: a rejection at the first level settles it as rejected.
T1  Timesheet, shipped flow: the reporting chain (or HR) approves; nobody approves their
    own entry, the owner included; another manager is refused.
T2  Timesheet, a two-level flow: the first approval leaves the entry submitted and moves
    it on; the second approves it.
T3  Timesheet, a flow naming someone outside the reporting chain: they may decide; the
    chain manager the flow does not name may not.
F1  The forms list includes both, with their shipped levels.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.platform.models import ApprovalRequest, ApprovalStatus, AuditLog
from tests.rules.test_6_1_6_2_cycles_and_goals import (  # noqa: F401  (fixtures)
    _auth_headers,
    active_cycle,
    p1_setup,
)
from tests.rules.test_7_5_7_7_time_and_costs import (  # noqa: F401  (fixture)
    _create_project_with_members,
    p3_setup,
)

FLOWS = "/api/v1/approval-flows"
GOALS = "/api/v1/performance/goals"
ENTRIES = "/api/v1/projects/time-entries"


@pytest.fixture
def goals(request: pytest.FixtureRequest) -> dict[str, Any]:
    setup = request.getfixturevalue("p1_setup")
    return {**setup, "cycle": request.getfixturevalue("active_cycle")}


@pytest.fixture
def ts(request: pytest.FixtureRequest) -> dict[str, Any]:
    return request.getfixturevalue("p3_setup")


def _flow(client: TestClient, hr: dict, form: str, levels: list[dict], **extra: Any) -> None:
    body = {"form": form, "name": f"{form} flow {uuid.uuid4().hex[:4]}", "levels": levels}
    body.update(extra)
    resp = client.post(FLOWS, headers=hr, json=body)
    assert resp.status_code == 201, resp.text


def _pending_goal(client: TestClient, g: dict[str, Any]) -> str:
    resp = client.post(
        GOALS,
        headers=_auth_headers(g["emp_user_a"]),
        json={
            "cycle_id": g["cycle"],
            "employee_id": str(g["emp_a"].id),
            "goals": [{"title": f"Ship {uuid.uuid4().hex[:4]}", "weightage": 40}],
        },
    )
    assert resp.status_code == 201, resp.text
    goal = resp.json()[0]
    assert goal["approval_status"] == "pending_approval"
    return goal["id"]


def _actions(db: Session, cid: uuid.UUID, action: str) -> int:
    return len(
        list(
            db.scalars(
                select(AuditLog).where(AuditLog.company_id == cid, AuditLog.action == action)
            )
        )
    )


def test_G1_goal_shipped_flow_is_the_old_rule(client: TestClient, goals: dict[str, Any]):
    goal = _pending_goal(client, goals)
    # other_emp_user_a is not the employee's manager.
    other = client.post(f"{GOALS}/{goal}/approve", headers=_auth_headers(goals["other_emp_user_a"]))
    assert other.status_code == 403
    mine = client.post(f"{GOALS}/{goal}/approve", headers=_auth_headers(goals["mgr_user_a"]))
    assert mine.status_code == 200, mine.text
    assert mine.json()["approval_status"] == "approved"
    again = client.post(f"{GOALS}/{goal}/approve", headers=_auth_headers(goals["mgr_user_a"]))
    assert again.status_code == 409


def test_G2_goal_two_levels(client: TestClient, db: Session, goals: dict[str, Any]):
    hr = _auth_headers(goals["hr_a"])
    mgr = _auth_headers(goals["mgr_user_a"])
    _flow(
        client,
        hr,
        "goal",
        [{"kind": "reporting_manager"}, {"kind": "role", "role": "hr_admin"}],
        hr_can_always_decide=False,
    )
    goal = _pending_goal(client, goals)
    # HR is level 2 only: it may not settle the goal before the manager.
    assert client.post(f"{GOALS}/{goal}/approve", headers=hr).status_code == 403
    first = client.post(f"{GOALS}/{goal}/approve", headers=mgr)
    assert first.status_code == 200, first.text
    assert first.json()["approval_status"] == "pending_approval"
    assert _actions(db, goals["cid_a"], "PERFORMANCE_GOAL_APPROVAL_ADVANCED") == 1
    # The manager has had their turn.
    assert client.post(f"{GOALS}/{goal}/approve", headers=mgr).status_code == 403
    second = client.post(f"{GOALS}/{goal}/approve", headers=hr)
    assert second.status_code == 200, second.text
    assert second.json()["approval_status"] == "approved"


def test_G3_goal_rejected_at_level_one(client: TestClient, db: Session, goals: dict[str, Any]):
    hr = _auth_headers(goals["hr_a"])
    _flow(
        client,
        hr,
        "goal",
        [{"kind": "reporting_manager"}, {"kind": "role", "role": "hr_admin"}],
    )
    goal = _pending_goal(client, goals)
    resp = client.post(
        f"{GOALS}/{goal}/reject",
        headers=_auth_headers(goals["mgr_user_a"]),
        json={"reason": "Too broad"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["approval_status"] == "rejected"
    assert resp.json()["rejection_reason"] == "Too broad"
    request = db.scalars(
        select(ApprovalRequest).where(ApprovalRequest.entity_id == uuid.UUID(goal))
    ).one()
    assert request.status == ApprovalStatus.rejected


def test_G4_flow_that_does_not_name_the_manager(client: TestClient, goals: dict[str, Any]):
    _flow(
        client,
        _auth_headers(goals["hr_a"]),
        "goal",
        [{"kind": "role", "role": "hr_admin"}],
        hr_can_always_decide=False,
    )
    goal = _pending_goal(client, goals)
    resp = client.post(f"{GOALS}/{goal}/approve", headers=_auth_headers(goals["mgr_user_a"]))
    assert resp.status_code == 403
    assert resp.json()["error"]["message"] == "You are not an approver of this goal."


def _entry(client: TestClient, ts: dict[str, Any]) -> str:
    proj_id, task_id = _create_project_with_members(client, ts)
    resp = client.post(
        ENTRIES,
        headers=_auth_headers(ts["emp1_u"]),
        json={
            "project_id": proj_id,
            "task_id": task_id,
            "date": utcnow().date().isoformat(),
            "hours": "3.00",
            "description": "Work",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _decide(client: TestClient, user, entry: str, action: str = "approved", reason: str = ""):
    q = f"?status_action={action}" + (f"&rejection_reason={reason}" if reason else "")
    return client.post(f"{ENTRIES}/{entry}/approve{q}", headers=_auth_headers(user))


def test_T1_timesheet_shipped_flow(client: TestClient, ts: dict[str, Any]):
    entry = _entry(client, ts)
    assert _decide(client, ts["emp1_u"], entry).status_code == 403
    assert _decide(client, ts["other_mgr_u"], entry).status_code == 403
    resp = _decide(client, ts["pm_u"], entry)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
    assert _decide(client, ts["pm_u"], entry).status_code == 409


def test_T1b_owner_cannot_approve_own_time(client: TestClient, ts: dict[str, Any]):
    proj_id, task_id = _create_project_with_members(client, ts)
    client.post(
        f"/api/v1/projects/{proj_id}/members",
        json={"employee_id": str(ts["owner_e"].id), "role": "member", "hourly_rate": "1.00"},
        headers=_auth_headers(ts["hr_u"]),
    )
    own = client.post(
        ENTRIES,
        headers=_auth_headers(ts["owner_u"]),
        json={
            "project_id": proj_id,
            "date": utcnow().date().isoformat(),
            "hours": "1.00",
            "description": "x",
        },
    )
    assert own.status_code == 201, own.text
    assert _decide(client, ts["owner_u"], own.json()["id"]).status_code == 403


def test_T2_timesheet_two_levels(client: TestClient, db: Session, ts: dict[str, Any]):
    hr = _auth_headers(ts["hr_u"])
    _flow(
        client,
        hr,
        "timesheet",
        [{"kind": "reporting_manager"}, {"kind": "role", "role": "hr_admin"}],
        hr_can_always_decide=False,
    )
    entry = _entry(client, ts)
    first = _decide(client, ts["pm_u"], entry)
    assert first.status_code == 200, first.text
    assert first.json()["status"] != "approved"
    assert _actions(db, ts["cid_a"], "time_entry_approval_advanced") == 1
    assert _decide(client, ts["pm_u"], entry).status_code == 403
    second = _decide(client, ts["hr_u"], entry)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "approved"


def test_T3_flow_names_someone_outside_the_chain(client: TestClient, ts: dict[str, Any]):
    hr = _auth_headers(ts["hr_u"])
    _flow(
        client,
        hr,
        "timesheet",
        [{"kind": "employee", "employee_id": str(ts["other_mgr_e"].id)}],
        hr_can_always_decide=False,
    )
    entry = _entry(client, ts)
    refused = _decide(client, ts["pm_u"], entry)
    assert refused.status_code == 403
    assert refused.json()["error"]["message"] == "Not authorized to approve this request."
    resp = _decide(client, ts["other_mgr_u"], entry, "rejected", "Wrong project")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "rejected"


def test_F1_forms_list(client: TestClient, ts: dict[str, Any]):
    forms = {
        f["key"]: f
        for f in client.get("/api/v1/approval-forms", headers=_auth_headers(ts["hr_u"])).json()
    }
    assert [lvl["kind"] for lvl in forms["goal"]["default_levels"]] == ["reporting_manager"]
    assert [lvl["kind"] for lvl in forms["timesheet"]["default_levels"]] == ["reporting_chain"]
