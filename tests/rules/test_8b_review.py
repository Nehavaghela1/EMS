"""Package 8b step G — Net Salary Review and the compare drawer are real (spec 8.6).

Previous period = the company's latest approved or paid regular run before this
run's month. Payable days = working days - LOP days. Reasons name what moved
(LOP days, then each pay item that changed, appeared or disappeared), or
"Processed for first time". Compare returns EVERY earning, deduction and
contribution of either period. All money Decimal, ROUND_HALF_UP.
"""

import uuid
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.payroll.models import PayrollItem, PayrollRun, PayrollRunStatus, PayrollRunType
from tests.conftest import TenantContext

API = "/api/v1/payroll"


def _emp(db: Session, t: TenantContext) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=t.company_id, is_platform_admin=False)
    e = Employee(
        company_id=t.company_id,
        first_name="Rev",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        employee_code=f"RV-{uuid.uuid4().hex[:6]}",
        hire_date=utcnow().date(),
    )
    db.add(e)
    db.commit()
    return e.id


def _run(db: Session, t: TenantContext, year: int, month: int, status: PayrollRunStatus):
    run = PayrollRun(
        company_id=t.company_id,
        year=year,
        month=month,
        run_type=PayrollRunType.regular,
        status=status,
        idempotency_key=f"rv-{uuid.uuid4()}",
        run_by=db.execute(
            select(User.id).where(User.email == f"hr_admin@{t.company_id}.test")
        ).scalar_one(),
    )
    db.add(run)
    db.commit()
    return run.id


def _line(code: str, name: str, amount: str) -> dict[str, str]:
    return {"code": code, "name": name, "amount": amount}


def _item(
    db: Session,
    t: TenantContext,
    run_id: uuid.UUID,
    emp_id: uuid.UUID,
    *,
    gross: str,
    lop: str,
    earnings: list[dict[str, str]],
    deductions: list[dict[str, str]] | None = None,
    contributions: list[dict[str, str]] | None = None,
) -> None:
    ded = sum((Decimal(d["amount"]) for d in deductions or []), Decimal("0"))
    db.add(
        PayrollItem(
            company_id=t.company_id,
            payroll_run_id=run_id,
            employee_id=emp_id,
            ctc_snapshot=Decimal("600000"),
            gross_salary=Decimal(gross),
            total_deductions=ded,
            net_salary=Decimal(gross) - ded,
            employer_cost=Decimal(gross),
            earnings_json=earnings,
            deductions_json=deductions or [],
            employer_contributions_json=contributions or [],
            working_days=Decimal("30"),
            present_days=Decimal("30") - Decimal(lop),
            lop_days=Decimal(lop),
        )
    )
    db.commit()


def test_review_compares_with_the_last_finalized_period_and_names_what_moved(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = _emp(db, company_a)
    prev = _run(db, company_a, 2026, 10, PayrollRunStatus.paid)
    cur = _run(db, company_a, 2026, 11, PayrollRunStatus.draft)
    _item(
        db,
        company_a,
        prev,
        emp,
        gross="50000.00",
        lop="2",
        earnings=[_line("BASIC", "Basic", "50000.00")],
    )
    _item(
        db,
        company_a,
        cur,
        emp,
        gross="55000.00",
        lop="0",
        earnings=[_line("BASIC", "Basic", "50000.00"), _line("BONUS", "Yearly Bonus", "5000.00")],
    )

    res = client.get(f"{API}/runs/{cur}/net-salary-review", headers=company_a.hr_headers)
    assert res.status_code == 200, res.text
    (row,) = res.json()
    assert row["employee_id"] == str(emp)
    assert (row["previous_gross"], row["current_gross"]) == ("50000.00", "55000.00")
    assert (row["previous_lop_days"], row["current_lop_days"]) == ("2.0", "0.0")
    assert (row["previous_payable_days"], row["current_payable_days"]) == ("28.0", "30.0")
    assert row["percent_change"] == "10.00"
    assert row["reasons"] == ["Loss of pay days", "Yearly Bonus"]


def test_an_employee_new_this_period_is_processed_for_the_first_time(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = _emp(db, company_a)
    _run(db, company_a, 2026, 10, PayrollRunStatus.paid)
    cur = _run(db, company_a, 2026, 11, PayrollRunStatus.draft)
    _item(
        db,
        company_a,
        cur,
        emp,
        gross="30000.00",
        lop="0",
        earnings=[_line("BASIC", "Basic", "30000.00")],
    )

    (row,) = client.get(f"{API}/runs/{cur}/net-salary-review", headers=company_a.hr_headers).json()
    assert row["previous_gross"] == "0.00"
    assert row["reasons"] == ["Processed for first time"]


def test_a_draft_earlier_run_is_not_the_previous_period(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = _emp(db, company_a)
    older = _run(db, company_a, 2026, 9, PayrollRunStatus.approved)
    draft = _run(db, company_a, 2026, 10, PayrollRunStatus.draft)
    cur = _run(db, company_a, 2026, 11, PayrollRunStatus.draft)
    _item(
        db,
        company_a,
        older,
        emp,
        gross="40000.00",
        lop="0",
        earnings=[_line("BASIC", "Basic", "40000.00")],
    )
    _item(
        db,
        company_a,
        draft,
        emp,
        gross="99999.00",
        lop="0",
        earnings=[_line("BASIC", "Basic", "99999.00")],
    )
    _item(
        db,
        company_a,
        cur,
        emp,
        gross="40000.00",
        lop="0",
        earnings=[_line("BASIC", "Basic", "40000.00")],
    )

    (row,) = client.get(f"{API}/runs/{cur}/net-salary-review", headers=company_a.hr_headers).json()
    assert row["previous_gross"] == "40000.00"
    assert row["percent_change"] == "0.00"
    assert row["reasons"] == []


def test_compare_lists_every_item_of_either_period(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = _emp(db, company_a)
    prev = _run(db, company_a, 2026, 10, PayrollRunStatus.approved)
    cur = _run(db, company_a, 2026, 11, PayrollRunStatus.draft)
    _item(
        db,
        company_a,
        prev,
        emp,
        gross="50000.00",
        lop="0",
        earnings=[
            _line("BASIC", "Basic", "40000.00"),
            _line("WEB", "Webinar Allowance", "10000.00"),
        ],
        deductions=[_line("PF", "Provident Fund", "1800.00")],
        contributions=[_line("PF_ER", "Employer PF", "1800.00")],
    )
    _item(
        db,
        company_a,
        cur,
        emp,
        gross="45000.00",
        lop="0",
        earnings=[_line("BASIC", "Basic", "40000.00"), _line("BONUS", "Yearly Bonus", "5000.00")],
        deductions=[_line("PF", "Provident Fund", "1800.00")],
        contributions=[_line("PF_ER", "Employer PF", "1950.00")],
    )

    res = client.get(f"{API}/runs/{cur}/compare/{emp}", headers=company_a.hr_headers)
    assert res.status_code == 200, res.text
    rows = {r["name"]: r for r in res.json()}
    assert set(rows) == {
        "Basic",
        "Yearly Bonus",
        "Webinar Allowance",
        "Provident Fund",
        "Employer PF",
    }
    assert rows["Yearly Bonus"] == {
        "name": "Yearly Bonus",
        "kind": "earning",
        "previous_amount": "0.00",
        "current_amount": "5000.00",
        "change": "5000.00",
        "change_percent": "100.00",
    }
    assert (rows["Webinar Allowance"]["current_amount"], rows["Webinar Allowance"]["change"]) == (
        "0.00",
        "-10000.00",
    )
    assert rows["Webinar Allowance"]["change_percent"] == "-100.00"
    assert rows["Employer PF"]["kind"] == "contribution"
    assert rows["Employer PF"]["change_percent"] == "8.33"
    assert rows["Basic"]["change_percent"] == "0.00"


def test_compare_for_someone_not_in_the_run_is_404(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = _emp(db, company_a)
    cur = _run(db, company_a, 2026, 11, PayrollRunStatus.draft)
    res = client.get(f"{API}/runs/{cur}/compare/{emp}", headers=company_a.hr_headers)
    assert res.status_code == 404
