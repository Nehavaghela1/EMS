# ruff: noqa: F811  (every test takes the imported `world` fixture)
"""Package 9 Part E (L22): the payroll dashboard.

E1  This period: the run, its steps, people in the run, and Total Payroll Cost = gross +
    employer contributions, each the exact sum of the run's own items.
E2  The filter: every figure follows the department filter; zero is shown as zero.
E3  Cost over time: one point per period; cost per head = total / headcount, half-up.
E4  Statutory liabilities: configured components only; a due date only where the company
    set one; the rows behind the dashboard add up to its total.
E5  Scope: HR only (an employee gets 403); another company's run is 404; no run yet is an
    empty dashboard, not an error.
"""

import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from tests.conftest import TenantContext
from tests.rules.test_5_8_bank_accounts import (  # noqa: F401  (fixtures)
    _approved,
    _seed_rates,
    world,
)

DASH = "/api/v1/payroll/dashboard"
RUNS = "/api/v1/payroll/runs"
CONFIG = "/api/v1/payroll/statutory-config"


def _items(client: TestClient, w: dict[str, Any], run_id: str) -> list[dict[str, Any]]:
    return client.get(f"{RUNS}/{run_id}", headers=w["hr1"]).json()["items"]


def _er(item: dict[str, Any]) -> Decimal:
    lines = item.get("employer_contributions") or item.get("employer_contributions_json") or []
    return sum((Decimal(str(ln["amount"])) for ln in lines), Decimal("0"))


def test_E1_this_period_cost_equation(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    res = client.get(DASH, headers=world["hr1"])
    assert res.status_code == 200, res.text
    period = res.json()["period"]
    assert period["run_id"] == run["id"]
    assert (period["year"], period["month"]) == (world["year"], world["month"])
    items = _items(client, world, run["id"])
    assert period["employees_in_run"] == len(items) == 3
    gross = sum((Decimal(str(i["gross_salary"])) for i in items), Decimal("0"))
    er = sum((_er(i) for i in items), Decimal("0"))
    cost = period["cost"]
    assert Decimal(cost["gross"]) == gross
    assert Decimal(cost["employer_contributions"]) == er
    assert Decimal(cost["total"]) == gross + er
    assert period["steps_total"] == 6

    waiting = {w["key"]: w["count"] for w in res.json()["waiting"]}
    assert set(waiting) == {"cannot_process", "claims", "fnf_due", "on_hold", "overrides"}


def test_E2_every_figure_follows_the_filter(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    dept = client.post("/api/v1/departments", json={"name": "Dash Dept"}, headers=world["hr1"])
    assert dept.status_code == 201, dept.text
    dept_id = dept.json()["id"]
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    db.execute(
        update(Employee)
        .where(Employee.id == uuid.UUID(world["emp"]["id"]))
        .values(department_id=uuid.UUID(dept_id))
    )
    db.commit()

    body = client.get(DASH, params={"department_id": dept_id}, headers=world["hr1"]).json()
    item = next(
        i for i in _items(client, world, run["id"]) if i["employee_id"] == world["emp"]["id"]
    )
    assert body["period"]["employees_in_run"] == 1
    assert Decimal(body["period"]["cost"]["gross"]) == Decimal(str(item["gross_salary"]))
    assert [s["name"] for s in body["by_department"]] == ["Dash Dept"]
    assert [p["headcount"] for p in body["trend"]] == [1]

    nobody = client.get(DASH, params={"department_id": str(uuid.uuid4())}, headers=world["hr1"])
    empty = nobody.json()
    assert empty["period"]["employees_in_run"] == 0
    assert Decimal(empty["period"]["cost"]["total"]) == 0
    assert all(w["count"] == 0 for w in empty["waiting"])
    assert all(Decimal(s["amount"]) == 0 for s in empty["statutory"])


def test_E3_cost_over_time(client: TestClient, db: Session, world: dict[str, Any]) -> None:
    run = _approved(client, db, world)
    body = client.get(DASH, headers=world["hr1"]).json()
    [point] = body["trend"]
    assert point["run_id"] == run["id"]
    assert point["headcount"] == 3
    assert Decimal(point["total_cost"]) == Decimal(body["period"]["cost"]["total"])
    assert Decimal(point["cost_per_head"]) == (Decimal(point["total_cost"]) / 3).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def test_E4_liabilities_and_rows(client: TestClient, db: Session, world: dict[str, Any]) -> None:
    run = _approved(client, db, world)
    steps = client.get(f"{RUNS}/{run['id']}/steps", headers=world["hr1"]).json()
    configured = steps["statutory_components"]
    first = configured[0]
    put = client.put(CONFIG, json={"statutory_due_days": {first: 15}}, headers=world["hr1"])
    assert put.status_code == 200, put.text
    bad = client.put(CONFIG, json={"statutory_due_days": {first: 40}}, headers=world["hr1"])
    assert bad.status_code == 422

    body = client.get(DASH, headers=world["hr1"]).json()
    blocks = {s["component"]: s for s in body["statutory"]}
    assert set(blocks) == set(configured)
    y, m = world["year"], world["month"]
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    assert blocks[first]["due_date"] == f"{ny:04d}-{nm:02d}-15"
    for c in configured[1:]:
        assert blocks[c]["due_date"] is None and blocks[c]["overdue"] is False

    # The world's period is last month, so day 1 of the next month is this month's 1st:
    # passed once today is past it (checked from the 3rd, clear of any timezone edge).
    client.put(CONFIG, json={"statutory_due_days": {first: 1}}, headers=world["hr1"])
    again = {s["component"]: s for s in client.get(DASH, headers=world["hr1"]).json()["statutory"]}
    if utcnow().date().day >= 3:
        assert again[first]["overdue"] is True
    assert blocks[first]["overdue"] is (utcnow().date().day > 15)

    rows = client.get(f"{DASH}/rows", params={"run_id": run["id"]}, headers=world["hr1"])
    assert rows.status_code == 200, rows.text
    total = sum((Decimal(r["total_cost"]) for r in rows.json()), Decimal("0"))
    assert total == Decimal(body["period"]["cost"]["total"])


def test_E5_scope(
    client: TestClient, db: Session, world: dict[str, Any], company_b: TenantContext
) -> None:
    empty = client.get(DASH, headers=world["hr1"])
    assert empty.status_code == 200, empty.text
    assert empty.json()["period"] is None
    run = _approved(client, db, world)
    assert client.get(DASH, headers=world["emp"]["h"]).status_code == 403
    other = client.get(DASH, params={"run_id": run["id"]}, headers=company_b.hr_headers)
    assert other.status_code == 404
    rows = client.get(f"{DASH}/rows", params={"run_id": run["id"]}, headers=company_b.hr_headers)
    assert rows.status_code == 404
