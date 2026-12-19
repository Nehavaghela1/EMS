"""Package 8b F5 — Preview Run Payroll recomputes the same run (spec 8.11, P5, P40).

POST /payroll/runs/{id}/preview works a draft regular run out again in place:
anything saved since (a one-off line, a step-3 bonus) reaches the figures, the
run keeps its id and its completed steps, and approved or paid runs are refused.
"""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.payroll.models import PayrollRun, PayrollRunStatus
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import _fill, _month_back, _post_run, _staff, _structure

RUNS = "/api/v1/payroll/runs"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _setup(client, db: Session, ctx: TenantContext):
    year, month = _month_back()
    structure = _structure(client, ctx.hr_headers)
    a = _staff(client, db, ctx, structure)
    _fill(db, ctx, a["id"], year, month)
    run = _post_run(client, ctx.hr_headers, year, month)
    assert run.status_code == 202, run.text
    return year, month, a, run.json()


def _item(client, ctx: TenantContext, run_id: str, emp_id: str) -> dict:
    body = client.get(f"{RUNS}/{run_id}", headers=ctx.hr_headers).json()
    return next(i for i in body["items"] if i["employee_id"] == emp_id)


def test_preview_takes_in_what_was_saved_since_and_keeps_the_run(
    client: TestClient, db: Session, company_a: TenantContext
):
    year, month, a, run = _setup(client, db, company_a)
    hr = company_a.hr_headers
    gross_before = Decimal(str(_item(client, company_a, run["id"], a["id"])["gross_salary"]))
    assert (
        client.post(f"{RUNS}/{run['id']}/steps/leaves_attendance/complete", headers=hr).status_code
        == 200
    )
    added = client.post(
        "/api/v1/payroll/adjustments",
        headers=hr,
        json={
            "employee_id": a["id"],
            "year": year,
            "month": month,
            "kind": "earning",
            "category": "bonus",
            "label": "Spot bonus",
            "amount": "4000.00",
        },
    )
    assert added.status_code == 201, added.text

    res = client.post(f"{RUNS}/{run['id']}/preview", headers=hr)
    assert res.status_code == 200, res.text
    assert res.json()["id"] == run["id"]

    item = _item(client, company_a, run["id"], a["id"])
    assert Decimal(str(item["gross_salary"])) - gross_before == Decimal("4000.00")
    assert "ADJ_BONUS" in {line["code"] for line in item["earnings_json"]}
    steps = client.get(f"{RUNS}/{run['id']}/steps", headers=hr).json()["steps"]
    assert {s["step_key"]: s["completed"] for s in steps}["leaves_attendance"] is True
    db.expire_all()
    assert db.scalars(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.action == "PAYROLL_RUN_PREVIEWED",
            AuditLog.entity_id == uuid.UUID(run["id"]),
        )
    ).all()


def test_preview_twice_gives_the_same_figures(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, _, a, run = _setup(client, db, company_a)
    hr = company_a.hr_headers
    first = client.post(f"{RUNS}/{run['id']}/preview", headers=hr).json()
    second = client.post(f"{RUNS}/{run['id']}/preview", headers=hr).json()
    assert (first["total_gross"], first["total_net"]) == (
        second["total_gross"],
        second["total_net"],
    )
    body = client.get(f"{RUNS}/{run['id']}", headers=hr).json()
    assert [i["employee_id"] for i in body["items"]] == [a["id"]]


def test_a_finalized_run_is_not_previewed(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, _, _, run = _setup(client, db, company_a)
    hr = company_a.hr_headers
    # The maker cannot approve their own run (maker-checker); the status is what matters.
    for status in (PayrollRunStatus.approved, PayrollRunStatus.paid):
        db.execute(
            update(PayrollRun).where(PayrollRun.id == uuid.UUID(run["id"])).values(status=status)
        )
        db.commit()
        res = client.post(f"{RUNS}/{run['id']}/preview", headers=hr)
        assert res.status_code == 409, res.text
    res = client.post(f"{RUNS}/{run['id']}/preview", headers=hr)
    assert res.status_code == 409, res.text


def test_another_companys_run_is_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, _, _, run = _setup(client, db, company_a)
    res = client.post(f"{RUNS}/{run['id']}/preview", headers=company_b.hr_headers)
    assert res.status_code == 404


def test_preview_gives_back_and_retakes_one_recovery_instalment(
    client: TestClient, db: Session, company_a: TenantContext
):
    from app.db.rls import bind_tenant_to_session
    from app.modules.payroll.models import PayrollAdjustment, PayrollDeductionRecovery
    from tests.rules.test_8b_recovery_in_run import _plan

    year, month = _month_back()
    hr = company_a.hr_headers
    structure = _structure(client, hr)
    a = _staff(client, db, company_a, structure)
    _fill(db, company_a, a["id"], year, month)
    plan_id = _plan(client, company_a, a["id"], "3000.00", 3)
    run = _post_run(client, hr, year, month).json()

    for _ in range(2):
        assert client.post(f"{RUNS}/{run['id']}/preview", headers=hr).status_code == 200

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.expire_all()
    plan = db.query(PayrollDeductionRecovery).filter_by(id=plan_id).one()
    assert (plan.recovered_to_date, plan.outstanding) == (Decimal("1000.00"), Decimal("2000.00"))
    lines = db.query(PayrollAdjustment).filter_by(recovery_id=plan.id).all()
    assert [(line.amount, line.status) for line in lines] == [(Decimal("1000.00"), "included")]
    deductions = _item(client, company_a, run["id"], a["id"])["deductions_json"]
    taken = [Decimal(str(d["amount"])) for d in deductions if d["code"] == "ADJ_RECOVERY"]
    assert taken == [Decimal("1000.00")]
