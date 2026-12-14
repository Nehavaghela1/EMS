"""Package 6.5 — career history.

H1  Joining writes a row for each of position, level, department and location that is
    set, dated the hire date.
H2  Each later change of those fields writes one row (old to new, dated today); other
    edits (phone, name) write none.
H3  A department renamed later still shows its old name in the history.
H4  Whoever can see the employee sees the history: HR, the employee, their manager.
    Another company gets 404.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.identity.models import UserRole
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_4_3_profile_changes import _headers

URL = "/api/v1/employees"


def _dept(client: TestClient, tenant: TenantContext, name: str) -> dict:
    resp = client.post(
        "/api/v1/departments",
        headers=tenant.hr_headers,
        json={"name": f"{name}-{uuid.uuid4().hex[:4]}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _history(client: TestClient, headers: dict, emp_id) -> list[dict]:
    resp = client.get(f"{URL}/{emp_id}/career-history", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_H1_joining_is_recorded(client, company_a):
    finance = _dept(client, company_a, "Finance")
    resp = client.post(
        URL,
        headers=company_a.hr_headers,
        json={
            "first_name": "J",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": "2025-04-01",
            "position": "Analyst",
            "level": "L2",
            "department_id": finance["id"],
        },
    )
    assert resp.status_code == 201, resp.text
    rows = _history(client, company_a.hr_headers, resp.json()["id"])
    got = {r["field"]: (r["old_value"], r["new_value"], r["effective_date"]) for r in rows}
    assert got == {
        "position": (None, "Analyst", "2025-04-01"),
        "level": (None, "L2", "2025-04-01"),
        "department": (None, finance["name"], "2025-04-01"),
    }


def test_H2_each_change_is_one_row(client, db: Session, company_a):
    sales, ops = _dept(client, company_a, "Sales"), _dept(client, company_a, "Ops")
    emp, _ = _emp(client, db, company_a, None, position="Rep", department_id=sales["id"])
    before = len(_history(client, company_a.hr_headers, emp.id))
    resp = client.put(
        f"{URL}/{emp.id}",
        headers=company_a.hr_headers,
        json={"position": "Senior Rep", "department_id": ops["id"], "phone": "9876543210"},
    )
    assert resp.status_code == 200, resp.text
    rows = _history(client, company_a.hr_headers, emp.id)
    assert len(rows) == before + 2
    today = default_company_today().isoformat()
    new = {r["field"]: (r["old_value"], r["new_value"]) for r in rows[:2]}
    assert new == {"position": ("Rep", "Senior Rep"), "department": (sales["name"], ops["name"])}
    assert {r["effective_date"] for r in rows[:2]} == {today}
    client.put(f"{URL}/{emp.id}", headers=company_a.hr_headers, json={"first_name": "Renamed"})
    assert len(_history(client, company_a.hr_headers, emp.id)) == before + 2


def test_H3_old_department_names_are_kept(client, db: Session, company_a):
    old = _dept(client, company_a, "Old")
    emp, _ = _emp(client, db, company_a, None, department_id=old["id"])
    renamed = client.put(
        f"/api/v1/departments/{old['id']}",
        headers=company_a.hr_headers,
        json={"name": f"New-{uuid.uuid4().hex[:4]}"},
    )
    assert renamed.status_code == 200, renamed.text
    rows = _history(client, company_a.hr_headers, emp.id)
    assert rows[0]["new_value"] == old["name"]


def test_H4_who_can_see_it(client, db: Session, company_a, company_b):
    boss, boss_u = _emp(client, db, company_a, UserRole.manager)
    worker, worker_u = _emp(
        client, db, company_a, UserRole.employee, position="Dev", reporting_manager_id=str(boss.id)
    )
    _, peer_u = _emp(client, db, company_a, UserRole.employee)
    assert _history(client, _headers(worker_u, company_a), worker.id)[0]["new_value"] == "Dev"
    assert _history(client, _headers(boss_u, company_a), worker.id)
    peer = client.get(f"{URL}/{worker.id}/career-history", headers=_headers(peer_u, company_a))
    assert peer.status_code in (403, 404)
    other = client.get(f"{URL}/{worker.id}/career-history", headers=company_b.hr_headers)
    assert other.status_code == 404
