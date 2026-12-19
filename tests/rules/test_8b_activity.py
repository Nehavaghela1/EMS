"""Package 8b F7 — the pay run's activity rail (PAYRUN_SPEC P19, P40).

GET /payroll/runs/{id}/activity lists who did what to the run, newest first,
from the audit log; refused or aborted actions are flagged for red.
POST /payroll/runs/{id}/finalize-aborted keeps an aborted Finalize attempt.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import _fill, _month_back, _post_run, _staff, _structure

RUNS = "/api/v1/payroll/runs"


def _bind(db: Session, ctx: TenantContext) -> None:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


@pytest.fixture
def run(client: TestClient, db: Session, company_a: TenantContext) -> dict:
    year, month = _month_back()
    a = _staff(client, db, company_a, _structure(client, company_a.hr_headers))
    _fill(db, company_a, a["id"], year, month)
    res = _post_run(client, company_a.hr_headers, year, month)
    assert res.status_code == 202, res.text
    return res.json()


def test_activity_lists_steps_and_shows_an_aborted_finalize_in_red(
    client: TestClient, db: Session, company_a: TenantContext, run: dict
):
    hr = company_a.hr_headers
    url = f"{RUNS}/{run['id']}"
    assert client.post(f"{url}/steps/leaves_attendance/complete", headers=hr).status_code == 200
    assert client.post(f"{url}/finalize-aborted", headers=hr).status_code == 204

    # Every row of one test transaction shares now() and audit_logs is append-only, so
    # the order cannot be varied here; ORDER BY created_at DESC decides it live.
    rows = client.get(f"{url}/activity", headers=hr).json()

    by_action = {r["action"]: r for r in rows}
    assert {
        "payroll.run_finalize_aborted",
        "payroll.run_step_completed",
        "PAYROLL_RUN_CREATED",
    } <= set(by_action)
    assert by_action["payroll.run_finalize_aborted"]["alert"] is True
    assert by_action["payroll.run_finalize_aborted"]["label"] == "Payroll finalization aborted"
    assert by_action["payroll.run_step_completed"]["alert"] is False
    assert by_action["payroll.run_step_completed"]["step_key"] == "leaves_attendance"
    assert by_action["PAYROLL_RUN_CREATED"]["alert"] is False
    assert all(r["actor_name"] for r in rows)


def test_another_companys_run_is_404_on_both_routes(
    client: TestClient, company_b: TenantContext, run: dict
):
    url = f"{RUNS}/{run['id']}"
    assert client.get(f"{url}/activity", headers=company_b.hr_headers).status_code == 404
    assert client.post(f"{url}/finalize-aborted", headers=company_b.hr_headers).status_code == 404


def test_another_companys_rows_never_reach_the_rail(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext, run: dict
):
    year, month = _month_back()
    b = _staff(client, db, company_b, _structure(client, company_b.hr_headers))
    _fill(db, company_b, b["id"], year, month)
    other = _post_run(client, company_b.hr_headers, year, month).json()
    client.post(f"{RUNS}/{other['id']}/finalize-aborted", headers=company_b.hr_headers)
    rows = client.get(f"{RUNS}/{run['id']}/activity", headers=company_a.hr_headers).json()
    assert "payroll.run_finalize_aborted" not in [r["action"] for r in rows]
