"""Package 10.3 — several appraisal cycles at once, never two for one employee.

Decided by Neha on 12 Dec: cycles may run at the same time, but an employee is in at
most one active cycle.

K1  Two cycles for groups with nobody in common may overlap in dates and be active at
    the same time.
K2  A cycle that shares anyone with an overlapping one is refused (409): two groups with
    a person in common, or a group and a cycle for everyone (as before 10.3).
K3  Activating a cycle while another active cycle holds some of the same employees is
    refused (409), even when their dates do not overlap.
K4  Each employee's goals come from their own active cycle.
K5  The report is for one cycle: the one asked for, else the latest started active one;
    an unknown cycle is 404.
K6  Changing a draft cycle's group is checked the same way.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.rules.test_6_1_6_2_cycles_and_goals import (  # noqa: F401  (fixture)
    _auth_headers,
    p1_setup,
)

CYCLES = "/api/v1/performance/cycles"
GOALS = "/api/v1/performance/goals"


@pytest.fixture
def k(request: pytest.FixtureRequest, client: TestClient) -> dict[str, Any]:
    """p1_setup with two groups that share nobody: Sales (emp_a), Ops (other_emp_a)."""
    s = request.getfixturevalue("p1_setup")
    hr = _auth_headers(s["hr_a"])

    def group(name: str, emp) -> str:
        resp = client.post(
            "/api/v1/groups",
            headers=hr,
            json={"name": name, "members": [{"employee_id": str(emp.id), "mode": "include"}]},
        )
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]

    return {
        **s,
        "hr": hr,
        "sales": group("Sales", s["emp_a"]),
        "ops": group("Ops", s["other_emp_a"]),
    }


def _cycle(client: TestClient, k: dict, name: str, start: str, end: str, group: str | None):
    return client.post(
        CYCLES,
        headers=k["hr"],
        json={"name": name, "start_date": start, "end_date": end, "group_id": group},
    )


def _activate(client: TestClient, k: dict, cycle_id: str):
    return client.put(f"{CYCLES}/{cycle_id}", headers=k["hr"], json={"status": "active"})


def test_K1_disjoint_groups_run_at_the_same_time(client: TestClient, k: dict[str, Any]):
    a = _cycle(client, k, "Sales H1", "2026-01-01", "2026-06-30", k["sales"])
    b = _cycle(client, k, "Ops year", "2026-01-01", "2026-12-31", k["ops"])
    assert a.status_code == 201, a.text
    assert b.status_code == 201, b.text
    assert _activate(client, k, a.json()["id"]).status_code == 200
    assert _activate(client, k, b.json()["id"]).status_code == 200


def test_K2_overlap_with_shared_people_is_refused(client: TestClient, k: dict[str, Any]):
    assert _cycle(client, k, "Sales H1", "2026-01-01", "2026-06-30", k["sales"]).status_code == 201
    same = _cycle(client, k, "Sales again", "2026-03-01", "2026-09-30", k["sales"])
    assert same.status_code == 409
    assert "same employees" in same.json()["error"]["message"]
    everyone = _cycle(client, k, "Everyone", "2026-05-01", "2026-12-31", None)
    assert everyone.status_code == 409
    # A different group that also holds someone in Sales.
    mixed = client.post(
        "/api/v1/groups",
        headers=k["hr"],
        json={
            "name": "Mixed",
            "members": [
                {"employee_id": str(k["emp_a"].id), "mode": "include"},
                {"employee_id": str(k["other_emp_a"].id), "mode": "include"},
            ],
        },
    ).json()["id"]
    assert _cycle(client, k, "Mixed", "2026-02-01", "2026-04-30", mixed).status_code == 409
    # Not overlapping in dates: fine.
    assert _cycle(client, k, "Sales H2", "2026-07-01", "2026-12-31", k["sales"]).status_code == 201


def test_K3_one_active_cycle_per_employee(client: TestClient, k: dict[str, Any]):
    h1 = _cycle(client, k, "Sales H1", "2026-01-01", "2026-06-30", k["sales"]).json()
    h2 = _cycle(client, k, "Sales H2", "2026-07-01", "2026-12-31", k["sales"]).json()
    assert _activate(client, k, h1["id"]).status_code == 200
    second = _activate(client, k, h2["id"])
    assert second.status_code == 409
    assert "Sales H1" in second.json()["error"]["message"]


def test_K4_each_employee_sees_their_own_cycle(client: TestClient, k: dict[str, Any]):
    a = _cycle(client, k, "Sales H1", "2026-01-01", "2026-06-30", k["sales"]).json()
    b = _cycle(client, k, "Ops year", "2026-01-01", "2026-12-31", k["ops"]).json()
    _activate(client, k, a["id"])
    _activate(client, k, b["id"])
    for cycle, emp in ((a, k["emp_a"]), (b, k["other_emp_a"])):
        resp = client.post(
            GOALS,
            headers=k["hr"],
            json={
                "cycle_id": cycle["id"],
                "employee_id": str(emp.id),
                "goals": [{"title": cycle["name"], "weightage": 30}],
            },
        )
        assert resp.status_code == 201, resp.text
    sales_goals = client.get(f"{GOALS}/{k['emp_a'].id}", headers=k["hr"]).json()
    ops_goals = client.get(f"{GOALS}/{k['other_emp_a'].id}", headers=k["hr"]).json()
    assert [g["title"] for g in sales_goals] == ["Sales H1"]
    assert [g["title"] for g in ops_goals] == ["Ops year"]


def test_K5_report_per_cycle(client: TestClient, k: dict[str, Any]):
    a = _cycle(client, k, "Sales H1", "2026-01-01", "2026-06-30", k["sales"]).json()
    b = _cycle(client, k, "Ops later", "2026-02-01", "2026-12-31", k["ops"]).json()
    _activate(client, k, a["id"])
    _activate(client, k, b["id"])
    default = client.get("/api/v1/performance/report", headers=k["hr"]).json()
    assert default["active_cycle"]["id"] == b["id"]  # the latest started
    asked = client.get(f"/api/v1/performance/report?cycle_id={a['id']}", headers=k["hr"]).json()
    assert asked["active_cycle"]["id"] == a["id"]
    assert asked["total_employees"] == 1
    missing = client.get(f"/api/v1/performance/report?cycle_id={uuid.uuid4()}", headers=k["hr"])
    assert missing.status_code == 404


def test_K6_group_change_is_checked(client: TestClient, k: dict[str, Any]):
    assert _cycle(client, k, "Sales H1", "2026-01-01", "2026-06-30", k["sales"]).status_code == 201
    ops = _cycle(client, k, "Ops H1", "2026-01-01", "2026-06-30", k["ops"]).json()
    moved = client.put(f"{CYCLES}/{ops['id']}", headers=k["hr"], json={"group_id": k["sales"]})
    assert moved.status_code == 409
