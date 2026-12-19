"""Package 8b B9 — the pay run takes each open recovery plan's instalment.

After the engine works out an employee's pay, every open plan
(payroll_deduction_recoveries, outstanding > 0) takes one instalment, capped so
net pay stays at the company's min_net_pay_floor. The amount taken becomes one
payroll_adjustments deduction (category recovery, recovery_id set, included in
the run) and reaches the payslip as ADJ_RECOVERY; the plan's outstanding falls.
A month already holding a line for the plan never takes a second one.
"""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.payroll.models import (
    PayrollAdjustment,
    PayrollDeductionRecovery,
    StatutoryConfig,
)
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import _fill, _month_back, _post_run, _staff, _structure

RUNS = "/api/v1/payroll/runs"
PLANS = "/api/v1/payroll/recoveries"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _two(client, db: Session, ctx: TenantContext, year: int, month: int):
    structure = _structure(client, ctx.hr_headers)
    a = _staff(client, db, ctx, structure)
    b = _staff(client, db, ctx, structure)
    for who in (a, b):
        _fill(db, ctx, who["id"], year, month)
    return a, b


def _plan(client, ctx: TenantContext, emp_id: str, total: str, count: int) -> str:
    res = client.post(
        PLANS,
        headers=ctx.hr_headers,
        json={
            "employee_id": emp_id,
            "origin_type": "loan",
            "origin_id": "LN-RUN",
            "total_amount": total,
            "instalment_count": count,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _items(client: TestClient, ctx: TenantContext, run_id: str) -> dict[str, dict]:
    body = client.get(f"{RUNS}/{run_id}", headers=ctx.hr_headers).json()
    return {i["employee_id"]: i for i in body["items"]}


def _recovery(item: dict) -> Decimal | None:
    for line in item["deductions_json"]:
        if line["code"] == "ADJ_RECOVERY":
            return Decimal(str(line["amount"]))
    return None


def _plan_row(db: Session, ctx: TenantContext, plan_id: str) -> PayrollDeductionRecovery:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.expire_all()
    return db.query(PayrollDeductionRecovery).filter_by(id=plan_id).one()


def _lines(db: Session, plan_id: str) -> list[PayrollAdjustment]:
    db.expire_all()
    return (
        db.query(PayrollAdjustment)
        .filter(PayrollAdjustment.recovery_id == plan_id, PayrollAdjustment.deleted_at.is_(None))
        .all()
    )


def test_a_run_takes_one_instalment_into_the_payslip(
    client: TestClient, db: Session, company_a: TenantContext
):
    year, month = _month_back()
    a, b = _two(client, db, company_a, year, month)
    plan_id = _plan(client, company_a, a["id"], "6000", 3)

    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    items = _items(client, company_a, run.json()["id"])

    assert _recovery(items[a["id"]]) == Decimal("2000.00")
    assert _recovery(items[b["id"]]) is None
    assert Decimal(str(items[b["id"]]["net_salary"])) - Decimal(
        str(items[a["id"]]["net_salary"])
    ) == Decimal("2000.00")
    plan = _plan_row(db, company_a, plan_id)
    assert (plan.recovered_to_date, plan.outstanding) == (Decimal("2000.00"), Decimal("4000.00"))
    (line,) = _lines(db, plan_id)
    assert (line.kind, line.category, line.status, str(line.payroll_run_id)) == (
        "deduction",
        "recovery",
        "included",
        run.json()["id"],
    )


def test_the_floor_caps_the_instalment(client: TestClient, db: Session, company_a: TenantContext):
    year, month = _month_back()
    a, b = _two(client, db, company_a, year, month)
    # Learn the plain net pay first, then set the floor 500 below it.
    probe = _post_run(client, company_a.hr_headers, year, month).json()
    plain_net = Decimal(str(_items(client, company_a, probe["id"])[a["id"]]["net_salary"]))
    assert client.delete(f"{RUNS}/{probe['id']}", headers=company_a.hr_headers).status_code in (
        200,
        204,
    )
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    cfg = db.query(StatutoryConfig).filter_by(company_id=company_a.company_id).one()
    cfg.min_net_pay_floor = plain_net - Decimal("500.00")
    db.commit()
    plan_id = _plan(client, company_a, a["id"], "6000", 3)

    run = _post_run(client, company_a.hr_headers, year, month).json()
    assert _recovery(_items(client, company_a, run["id"])[a["id"]]) == Decimal("500.00")
    plan = _plan_row(db, company_a, plan_id)
    assert plan.outstanding == Decimal("5500.00")
    assert plan.floor_adjusted is True


def test_running_the_month_again_never_takes_a_second_instalment(
    client: TestClient, db: Session, company_a: TenantContext
):
    year, month = _month_back()
    a, _ = _two(client, db, company_a, year, month)
    plan_id = _plan(client, company_a, a["id"], "6000", 3)

    first = _post_run(client, company_a.hr_headers, year, month).json()
    assert client.delete(f"{RUNS}/{first['id']}", headers=company_a.hr_headers).status_code in (
        200,
        204,
    )
    again = _post_run(client, company_a.hr_headers, year, month).json()

    assert _recovery(_items(client, company_a, again["id"])[a["id"]]) == Decimal("2000.00")
    assert _plan_row(db, company_a, plan_id).outstanding == Decimal("4000.00")
    assert len(_lines(db, plan_id)) == 1


def test_a_fully_recovered_plan_takes_nothing(
    client: TestClient, db: Session, company_a: TenantContext
):
    year, month = _month_back()
    a, _ = _two(client, db, company_a, year, month)
    plan_id = _plan(client, company_a, a["id"], "6000", 3)
    plan = _plan_row(db, company_a, plan_id)
    plan.recovered_to_date = Decimal("6000.00")
    plan.outstanding = Decimal("0.00")
    db.commit()

    run = _post_run(client, company_a.hr_headers, year, month).json()
    assert _recovery(_items(client, company_a, run["id"])[a["id"]]) is None
    assert _lines(db, plan_id) == []
