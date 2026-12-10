"""Package 8.4 — salary holds.

H1  A hold placed before the run makes the item `on_hold`: left out of the payment file
    (`salary_on_hold`) and refused when marked paid (409); releasing the hold puts it back
    and it can be paid.
H2  A hold placed after approval holds the unpaid item at once; a salary already paid
    cannot be held (409).
H3  One hold per employee and month (409); releasing twice is 409; an unknown employee is
    404; other roles 403.

The month is computed from utcnow(); the run is only for a completed month.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import UserRole
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _extra_user,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

RUNS = "/api/v1/payroll/runs"
URL = "/api/v1/payroll/holds"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _setup(client, db: Session, ctx: TenantContext):
    year, month = _month_back()
    structure = _structure(client, ctx.hr_headers)
    emp = _staff(client, db, ctx, structure)
    _fill(db, ctx, emp["id"], year, month)
    approver, _ = _extra_user(db, ctx.company_id, UserRole.hr_admin)
    return year, month, emp, approver


def _hold(client, ctx, emp_id, year, month, reason="Pending exit clearance"):
    return client.post(
        URL,
        headers=ctx.hr_headers,
        json={"employee_id": emp_id, "year": year, "month": month, "reason": reason},
    )


def _detail(client: TestClient, ctx: TenantContext, run_id: str) -> dict:
    return client.get(f"{RUNS}/{run_id}", headers=ctx.hr_headers).json()


def _pay(client, ctx, run_id, item_id):
    return client.post(
        f"{RUNS}/{run_id}/payments",
        headers=ctx.hr_headers,
        json={"payments": [{"item_id": item_id, "status": "paid"}]},
    )


def test_H1_hold_before_the_run(client, db: Session, company_a):
    year, month, emp, approver = _setup(client, db, company_a)
    hold = _hold(client, company_a, emp["id"], year, month)
    assert hold.status_code == 201, hold.text
    run = _post_run(client, company_a.hr_headers, year, month).json()
    item = next(
        i for i in _detail(client, company_a, run["id"])["items"] if i["employee_id"] == emp["id"]
    )
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=approver).status_code == 200
    reasons = {
        e["employee_id"]: e["reason"]
        for e in _detail(client, company_a, run["id"])["payment_exclusions"]
    }
    assert reasons[emp["id"]] == "salary_on_hold"
    refused = _pay(client, company_a, run["id"], item["id"])
    assert refused.status_code == 409 and "on hold" in refused.text
    released = client.post(f"{URL}/{hold.json()['id']}/release", headers=company_a.hr_headers)
    assert released.status_code == 200 and released.json()["released_at"] is not None
    reasons = {
        e["employee_id"]: e["reason"]
        for e in _detail(client, company_a, run["id"])["payment_exclusions"]
    }
    assert reasons.get(emp["id"]) != "salary_on_hold"
    assert _pay(client, company_a, run["id"], item["id"]).status_code == 200


def test_H2_hold_after_approval_and_never_a_paid_salary(client, db: Session, company_a):
    year, month, emp, approver = _setup(client, db, company_a)
    structure = _structure(client, company_a.hr_headers)
    paid = _staff(client, db, company_a, structure)
    _fill(db, company_a, paid["id"], year, month)
    run = _post_run(client, company_a.hr_headers, year, month).json()
    items = {i["employee_id"]: i for i in _detail(client, company_a, run["id"])["items"]}
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=approver).status_code == 200
    hold = _hold(client, company_a, emp["id"], year, month)
    assert hold.status_code == 201
    assert _pay(client, company_a, run["id"], items[emp["id"]]["id"]).status_code == 409
    client.post(f"{URL}/{hold.json()['id']}/release", headers=company_a.hr_headers)
    assert _pay(client, company_a, run["id"], items[emp["id"]]["id"]).status_code == 200
    # A salary already paid cannot be held.
    assert _pay(client, company_a, run["id"], items[paid["id"]]["id"]).status_code == 200
    late = _hold(client, company_a, paid["id"], year, month)
    assert late.status_code == 409 and "already paid" in late.text


def test_H3_checks(client, db: Session, company_a):
    year, month, emp, _ = _setup(client, db, company_a)
    first = _hold(client, company_a, emp["id"], year, month)
    assert _hold(client, company_a, emp["id"], year, month).status_code == 409
    assert _hold(client, company_a, emp["id"], year, month, reason="  ").status_code == 422
    assert _hold(client, company_a, str(uuid.uuid4()), year, month).status_code == 404
    release = f"{URL}/{first.json()['id']}/release"
    assert client.post(release, headers=company_a.hr_headers).status_code == 200
    assert client.post(release, headers=company_a.hr_headers).status_code == 409
    listed = client.get(f"{URL}?month={month}&year={year}", headers=company_a.hr_headers).json()
    assert [h["employee_id"] for h in listed] == [emp["id"]]
    for other in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(f"{URL}?month={month}&year={year}", headers=other).status_code == 403
