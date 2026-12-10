"""Package 8.5 — statutory overrides for one employee.

O1  With PF switched off for one employee, their run item has no employee PF while a
    colleague on the same salary keeps it.
O2  A different tax regime for one employee uses that regime's slabs: their tax differs
    from a colleague's on the same salary.
O3  Clearing the override puts the company's treatment back; overrides never touch an
    item already made.
O4  Checks: an unknown regime is 422, an unknown employee 404; other roles 403.

The month is computed from utcnow(); the run is only for a completed month.
"""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

RUNS = "/api/v1/payroll/runs"
URL = "/api/v1/payroll/statutory-overrides"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _pair(client, db: Session, ctx: TenantContext, year: int, month: int, ctc: str):
    structure = _structure(client, ctx.hr_headers)
    a = _staff(client, db, ctx, structure, ctc=ctc)
    b = _staff(client, db, ctx, structure, ctc=ctc)
    for who in (a, b):
        _fill(db, ctx, who["id"], year, month)
    return a, b


def _items(client: TestClient, ctx: TenantContext, run_id: str) -> dict[str, dict]:
    body = client.get(f"{RUNS}/{run_id}", headers=ctx.hr_headers).json()
    return {i["employee_id"]: i for i in body["items"]}


def _deductions(item: dict) -> dict[str, Decimal]:
    return {d["code"]: Decimal(str(d["amount"])) for d in item["deductions_json"]}


def test_O1_pf_switched_off_for_one_employee(client, db: Session, company_a):
    year, month = _month_back()
    a, b = _pair(client, db, company_a, year, month, "600000.00")
    put = client.put(
        f"{URL}/{a['id']}",
        headers=company_a.hr_headers,
        json={"pf_enabled": False, "note": "Excluded employee"},
    )
    assert put.status_code == 200, put.text
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    items = _items(client, company_a, run.json()["id"])
    assert "EPF_EE" in _deductions(items[b["id"]])
    assert "EPF_EE" not in _deductions(items[a["id"]])


def test_O2_another_tax_regime(client, db: Session, company_a):
    year, month = _month_back()
    a, b = _pair(client, db, company_a, year, month, "2400000.00")
    client.put(f"{URL}/{a['id']}", headers=company_a.hr_headers, json={"tax_regime": "old"})
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    items = _items(client, company_a, run.json()["id"])
    tds_a = _deductions(items[a["id"]]).get("TDS", Decimal("0"))
    tds_b = _deductions(items[b["id"]]).get("TDS", Decimal("0"))
    # The old regime has no rebate at this income: the employee on it pays more tax.
    assert tds_a > tds_b


def test_O3_clearing_and_items_already_made(client, db: Session, company_a):
    year, month = _month_back()
    a, _ = _pair(client, db, company_a, year, month, "600000.00")
    client.put(f"{URL}/{a['id']}", headers=company_a.hr_headers, json={"pf_enabled": False})
    first = _post_run(client, company_a.hr_headers, year, month).json()
    assert client.delete(f"{URL}/{a['id']}", headers=company_a.hr_headers).status_code == 204
    # The item already made keeps what it was made with.
    assert "EPF_EE" not in _deductions(_items(client, company_a, first["id"])[a["id"]])
    assert client.get(URL, headers=company_a.hr_headers).json() == []
    client.delete(f"{RUNS}/{first['id']}", headers=company_a.hr_headers)
    again = _post_run(client, company_a.hr_headers, year, month).json()
    assert "EPF_EE" in _deductions(_items(client, company_a, again["id"])[a["id"]])


def test_O4_checks(client, db: Session, company_a):
    year, month = _month_back()
    a, _ = _pair(client, db, company_a, year, month, "600000.00")
    h = company_a.hr_headers
    assert client.put(f"{URL}/{a['id']}", headers=h, json={"tax_regime": "flat"}).status_code == 422
    assert client.put(f"{URL}/{uuid.uuid4()}", headers=h, json={}).status_code == 404
    assert client.delete(f"{URL}/{a['id']}", headers=h).status_code == 404
    for other in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(URL, headers=other).status_code == 403
        assert client.put(f"{URL}/{a['id']}", headers=other, json={}).status_code == 403
