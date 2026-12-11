"""Package 8.8 — overtime policies (ws_phase8_answers.md, 2).

V1  Policies are checked: multiplier 1.0, 1.5 or 2.0 and a known wage base (422), a
    known group (422), one company default and unique names (409); other roles 403.
V2  A group's policy pays approved overtime hours at wage base / working days /
    full-day hours x multiplier; the run carries it as an overtime line.
V3  Someone outside every group gets the company default; with no policy at all, only
    hourly staff get the built-in default (salaried staff get nothing).
V4  HR overwrites or dismisses the line; a dismissed line is never made again.

The month is computed from utcnow() (one month back).
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.projects.models import TimeEntry
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _days_of,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

URL = "/api/v1/payroll/overtime-policies"
ADJ = "/api/v1/payroll/adjustments"
RUNS = "/api/v1/payroll/runs"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _policy(client, ctx, **fields) -> dict:
    body = {
        "name": f"OT {uuid.uuid4().hex[:5]}",
        "multiplier": "2.0",
        "wage_base": "basic",
        **fields,
    }
    resp = client.post(URL, headers=ctx.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _group(client, ctx, *emp_ids) -> str:
    resp = client.post(
        "/api/v1/groups",
        headers=ctx.hr_headers,
        json={
            "name": f"G {uuid.uuid4().hex[:5]}",
            "match": "any",
            "members": [{"employee_id": e, "mode": "include"} for e in emp_ids],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _overtime(client, db: Session, ctx: TenantContext, emp_id: str, year, month, hours: str):
    project = client.post(
        "/api/v1/projects",
        headers=ctx.hr_headers,
        json={"name": f"P {uuid.uuid4().hex[:4]}", "code": f"P-{uuid.uuid4().hex[:6]}"},
    )
    assert project.status_code == 201, project.text
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    day = [d for d in _days_of(year, month) if d.isoweekday() < 6][3]
    db.add(
        TimeEntry(
            company_id=ctx.company_id,
            project_id=uuid.UUID(project.json()["id"]),
            employee_id=uuid.UUID(emp_id),
            date=day,
            hours=Decimal(hours),
            status="approved",
            is_overtime=True,
            approved_at=datetime.now(UTC).replace(tzinfo=None),
        )
    )
    db.commit()


def _work_out(client, ctx, year, month) -> list[dict]:
    resp = client.post(
        f"{ADJ}/work-out", headers=ctx.hr_headers, json={"year": year, "month": month}
    )
    assert resp.status_code == 200, resp.text
    return [r for r in resp.json() if r["auto_source"] == "overtime"]


def test_V1_checks(client, company_a):
    h = company_a.hr_headers
    made = _policy(client, company_a)
    for bad in ({"multiplier": "1.2"}, {"wage_base": "ctc"}, {"group_id": str(uuid.uuid4())}):
        body = {
            "name": f"B {uuid.uuid4().hex[:4]}",
            "multiplier": "2.0",
            "wage_base": "basic",
            **bad,
        }
        assert client.post(URL, headers=h, json=body).status_code == 422, bad
    second_default = {"name": "Another", "multiplier": "1.5", "wage_base": "gross"}
    assert client.post(URL, headers=h, json=second_default).status_code == 409
    same_name = {
        "name": made["name"].upper(),
        "multiplier": "1.5",
        "wage_base": "gross",
        "group_id": None,
    }
    assert client.post(URL, headers=h, json=same_name).status_code == 409
    for other in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(URL, headers=other).status_code == 403


def test_V2_group_policy_pays_and_the_run_carries_it(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    _policy(
        client,
        company_a,
        name="Factory 1.5x",
        multiplier="1.5",
        wage_base="basic",
        group_id=_group(client, company_a, emp["id"]),
        priority=1,
    )
    _overtime(client, db, company_a, emp["id"], year, month, "4")
    lines = _work_out(client, company_a, year, month)
    assert len(lines) == 1 and "1.5x" in lines[0]["label"]
    run = _post_run(client, company_a.hr_headers, year, month).json()
    item = client.get(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).json()["items"][0]
    earnings = {e["code"]: Decimal(str(e["amount"])) for e in item["earnings_json"]}
    working_days = Decimal(str(item["working_days"]))
    expected = (earnings["BASIC"] / working_days / Decimal("8") * Decimal("1.5") * 4).quantize(
        Decimal("0.01")
    )
    assert earnings["ADJ_OVERTIME"] == expected == Decimal(lines[0]["amount"])


def test_V3_default_policy_and_the_built_in_one(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    salaried = _staff(client, db, company_a, structure)
    _overtime(client, db, company_a, salaried["id"], year, month, "2")
    # No policy at all: salaried staff get nothing (the built-in default is hourly staff only).
    assert _work_out(client, company_a, year, month) == []
    _policy(client, company_a, name="Company default", multiplier="2.0", wage_base="basic")
    lines = _work_out(client, company_a, year, month)
    assert len(lines) == 1 and "Company default" in lines[0]["label"]


def test_V4_overwrite_and_dismiss(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _policy(client, company_a)
    _overtime(client, db, company_a, emp["id"], year, month, "3")
    line = _work_out(client, company_a, year, month)[0]
    assert (
        client.put(
            f"{ADJ}/{line['id']}", headers=company_a.hr_headers, json={"amount": "999.00"}
        ).status_code
        == 200
    )
    assert _work_out(client, company_a, year, month)[0]["amount"] == "999.00"
    assert client.delete(f"{ADJ}/{line['id']}", headers=company_a.hr_headers).status_code == 204
    assert [r["status"] for r in _work_out(client, company_a, year, month)] == ["dismissed"]
    gate = client.get(
        f"{RUNS}/readiness?month={month}&year={year}", headers=company_a.hr_headers
    ).json()
    assert next(c for c in gate["checks"] if c["key"] == "auto_lines")["count"] == 0
