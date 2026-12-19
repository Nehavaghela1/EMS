"""Package 5 — the payroll run validation log.

V1  Every finding is listed at once: twelve employees without a salary give twelve rows.
V2  The missing-salary sentence names the employee code and says "structure".
V3  An overridable error can be overridden: who and why are recorded, and the row is
    still returned, marked overridden.
V4  A non-overridable error cannot be overridden (409).
V5  The run is refused while an error is open; once every error is fixed or overridden,
    the run goes ahead (processing).
V6  Another company's finding is 404 to override.

The month is computed from utcnow() (a run is only for a completed month).
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import _fill, _month_back, _post_run, _staff, _structure

BASE = "/api/v1/payroll/runs/validations"
SETTINGS = "/api/v1/companies/me/settings"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _gate(client: TestClient, ctx: TenantContext, **values: str) -> None:
    resp = client.put(
        SETTINGS,
        headers=ctx.hr_headers,
        json={"values": {f"payroll.gate_{k}": v for k, v in values.items()}},
    )
    assert resp.status_code == 200, resp.text


def _refresh(client: TestClient, ctx: TenantContext, year: int, month: int) -> dict:
    resp = client.post(f"{BASE}/refresh?month={month}&year={year}", headers=ctx.hr_headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _of(log: dict, code: str) -> list[dict]:
    return [f for f in log["findings"] if f["code"] == code]


def test_V1_V2_every_missing_salary_is_listed_with_code_and_reason(
    client: TestClient, db: Session, company_a: TenantContext
):
    year, month = _month_back()
    _gate(client, company_a, missing_salary="block")
    staff = [_staff(client, db, company_a, None) for _ in range(12)]

    log = _refresh(client, company_a, year, month)
    found = {f["employee_id"]: f for f in _of(log, "missing_salary")}
    for emp in staff:
        row = found[emp["id"]]
        assert row["severity"] == "error"
        assert row["is_overridable"] is False
        code = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()[
            "employee_code"
        ]
        assert f"Employee {code} (" in row["message"]
        assert "structure" in row["message"]
        assert (row["entity_type"], row["entity_id"]) == ("employee", emp["id"])
    assert log["can_run"] is False

    # The stored log reads back the same rows without running the checks again.
    again = client.get(f"{BASE}?month={month}&year={year}", headers=company_a.hr_headers)
    assert again.status_code == 200
    assert len(_of(again.json(), "missing_salary")) == len(_of(log, "missing_salary"))


def test_V3_V4_V5_override_records_who_and_why_and_the_run_goes_ahead(
    client: TestClient, db: Session, company_a: TenantContext
):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    _gate(client, company_a, missing_bank_details="block", missing_salary="block")
    no_salary = _staff(client, db, company_a, None)

    log = _refresh(client, company_a, year, month)
    bank = next(f for f in _of(log, "missing_bank_details") if f["employee_id"] == emp["id"])
    salary = next(f for f in _of(log, "missing_salary") if f["employee_id"] == no_salary["id"])
    assert bank["severity"] == "error" and bank["is_overridable"] is True

    # V4: a missing salary changes what the run computes; it cannot be overridden.
    refused = client.post(
        f"{BASE}/{salary['id']}/override", json={"reason": "later"}, headers=company_a.hr_headers
    )
    assert refused.status_code == 409

    # A blank reason is refused.
    blank = client.post(
        f"{BASE}/{bank['id']}/override", json={"reason": "   "}, headers=company_a.hr_headers
    )
    assert blank.status_code == 422

    # V5: refused while errors are open.
    assert _post_run(client, company_a.hr_headers, year, month).status_code == 409

    # V3: every bank-details error is overridden with a reason; the rows stay, marked.
    for f in _of(log, "missing_bank_details"):
        done = client.post(
            f"{BASE}/{f['id']}/override",
            json={"reason": "Paid by cheque this month"},
            headers=company_a.hr_headers,
        )
        assert done.status_code == 200, done.text
        assert done.json()["override_reason"] == "Paid by cheque this month"
        assert done.json()["overridden_by"] is not None
        assert done.json()["overridden_at"] is not None

    # Fix the salary error the only way it can be fixed: the setting no longer blocks.
    _gate(client, company_a, missing_salary="warn")
    after = _refresh(client, company_a, year, month)
    kept = next(f for f in _of(after, "missing_bank_details") if f["id"] == bank["id"])
    assert kept["overridden_at"] is not None
    assert after["can_run"] is True

    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    assert run.json()["status"] in ("processing", "pending_approval")
    linked = client.get(f"{BASE}?month={month}&year={year}", headers=company_a.hr_headers).json()
    assert {f["run_id"] for f in linked["findings"]} == {run.json()["id"]}


def test_V6_another_companys_finding_is_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    year, month = _month_back()
    _gate(client, company_a, missing_bank_details="block")
    _staff(client, db, company_a, None)
    log = _refresh(client, company_a, year, month)
    target = _of(log, "missing_bank_details")[0]
    resp = client.post(
        f"{BASE}/{target['id']}/override", json={"reason": "x"}, headers=company_b.hr_headers
    )
    assert resp.status_code == 404
