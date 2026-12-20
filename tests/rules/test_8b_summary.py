"""Package 8b F2 — the pay run summary band's figures (spec 8.9, 8.8).

GET /payroll/runs/{id}/summary, for this run and the previous finalized period:
employees (with joiners and leavers in the month), calendar days, processed x/y
(x = not on hold), and Total Payroll Cost = Employee Deposit + Total Deductions +
Total Contributions, each with its breakdown by pay line. Decimal, ROUND_HALF_UP.
"""

import uuid
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.payroll.models import PayrollItem, PayrollRun, PayrollRunStatus, PayrollRunType
from tests.conftest import TenantContext

API = "/api/v1/payroll"


def _emp(db: Session, t: TenantContext, hired: date, last_day: date | None = None) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=t.company_id, is_platform_admin=False)
    e = Employee(
        company_id=t.company_id,
        first_name="Sum",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        employee_code=f"SM-{uuid.uuid4().hex[:6]}",
        hire_date=hired,
        last_working_date=last_day,
    )
    db.add(e)
    db.commit()
    return e.id


def _run(db: Session, t: TenantContext, year: int, month: int, status: PayrollRunStatus):
    bind_tenant_to_session(db, company_id=t.company_id, is_platform_admin=False)
    run = PayrollRun(
        company_id=t.company_id,
        year=year,
        month=month,
        run_type=PayrollRunType.regular,
        status=status,
        idempotency_key=f"sm-{uuid.uuid4()}",
        run_by=db.execute(
            select(User.id).where(User.email == f"hr_admin@{t.company_id}.test")
        ).scalar_one(),
    )
    db.add(run)
    db.commit()
    return run.id


def _item(db, t, run_id, emp_id, *, gross, deductions, contributions, on_hold=False):
    ded = sum((Decimal(a) for _, a in deductions), Decimal("0"))
    con = sum((Decimal(a) for _, a in contributions), Decimal("0"))
    db.add(
        PayrollItem(
            company_id=t.company_id,
            payroll_run_id=run_id,
            employee_id=emp_id,
            ctc_snapshot=Decimal("600000"),
            gross_salary=Decimal(gross),
            total_deductions=ded,
            net_salary=Decimal(gross) - ded,
            employer_cost=Decimal(gross) + con,
            earnings_json=[{"code": "BASIC", "name": "Basic", "amount": gross}],
            deductions_json=[{"code": c, "name": c, "amount": a} for c, a in deductions],
            employer_contributions_json=[
                {"code": c, "name": c, "amount": a} for c, a in contributions
            ],
            working_days=Decimal("30"),
            present_days=Decimal("30"),
            on_hold=on_hold,
        )
    )
    db.commit()


def test_summary_band_figures_and_the_equation(
    client: TestClient, db: Session, company_a: TenantContext
):
    old = _emp(db, company_a, date(2025, 1, 1))
    joiner = _emp(db, company_a, date(2026, 11, 10))
    leaver = _emp(db, company_a, date(2025, 1, 1), last_day=date(2026, 11, 20))
    prev = _run(db, company_a, 2026, 10, PayrollRunStatus.paid)
    cur = _run(db, company_a, 2026, 11, PayrollRunStatus.draft)
    _item(
        db,
        company_a,
        prev,
        old,
        gross="40000.00",
        deductions=[("EPF_EE", "1800.00")],
        contributions=[("EPF_ER", "1800.00")],
    )
    _item(
        db,
        company_a,
        cur,
        old,
        gross="40000.00",
        deductions=[("EPF_EE", "1800.00"), ("PT", "200.00"), ("ADJ_RECOVERY", "100.00")],
        contributions=[("EPF_ER", "1800.00")],
    )
    _item(
        db,
        company_a,
        cur,
        joiner,
        gross="30000.00",
        deductions=[("EPF_EE", "1800.00")],
        contributions=[("EPF_ER", "1800.00")],
    )
    _item(
        db, company_a, cur, leaver, gross="20000.00", deductions=[], contributions=[], on_hold=True
    )

    res = client.get(f"{API}/runs/{cur}/summary", headers=company_a.hr_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    now = body["current"]
    assert (now["employees"], now["joiners"], now["leavers"]) == (3, 1, 1)
    assert now["calendar_days"] == 30
    assert (now["processed"], now["total"]) == (2, 3)
    assert now["employee_deposit"] == "86100.00"
    assert now["total_deductions"] == "3900.00"
    assert now["total_contributions"] == "3600.00"
    assert now["total_payroll_cost"] == "93600.00"
    assert Decimal(now["total_payroll_cost"]) == Decimal(now["employee_deposit"]) + Decimal(
        now["total_deductions"]
    ) + Decimal(now["total_contributions"])
    # P16: the lines are the company's configured statutory components plus "Other".
    configured = client.get(f"{API}/runs/{cur}/steps", headers=company_a.hr_headers).json()[
        "statutory_components"
    ]
    assert "EPF" in configured and "PT" in configured
    expected_ded = {c: "0.00" for c in configured} | {"EPF": "3600.00", "PT": "200.00"}
    assert now["deduction_lines"] == [
        {"name": c, "amount": expected_ded[c]} for c in configured
    ] + [{"name": "Other", "amount": "100.00"}]
    expected_con = {c: "0.00" for c in configured} | {"EPF": "3600.00"}
    assert now["contribution_lines"] == [
        {"name": c, "amount": expected_con[c]} for c in configured
    ] + [{"name": "Other", "amount": "0.00"}]

    before = body["previous"]
    assert before["year"] == 2026 and before["month"] == 10
    assert before["total_payroll_cost"] == "41800.00"
    assert before["employees"] == 1


def test_first_ever_run_has_no_previous_period(
    client: TestClient, db: Session, company_a: TenantContext
):
    e = _emp(db, company_a, date(2025, 1, 1))
    cur = _run(db, company_a, 2026, 2, PayrollRunStatus.draft)
    _item(db, company_a, cur, e, gross="10000.00", deductions=[], contributions=[])

    body = client.get(f"{API}/runs/{cur}/summary", headers=company_a.hr_headers).json()
    assert body["previous"] is None
    assert body["current"]["calendar_days"] == 28


def test_another_companys_run_summary_is_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    cur = _run(db, company_a, 2026, 11, PayrollRunStatus.draft)
    res = client.get(f"{API}/runs/{cur}/summary", headers=company_b.hr_headers)
    assert res.status_code == 404
