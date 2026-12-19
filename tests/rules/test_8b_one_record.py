"""Package 8b step C — one record for this month's pay (L48).

payroll_bonuses and payroll_deduction_recoveries hold the PLAN (schedule,
carry-forward, instalments). The money that reaches a month's pay is always one
payroll_adjustments row linked back to its plan — the table the pay engine and
the adjustments screen already read. A bonus added in step 3 must therefore show
on GET /payroll/adjustments by itself.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.payroll.models import (
    PayrollAdjustment,
    PayrollBonus,
    PayrollRun,
    PayrollRunStatus,
    PayrollRunType,
    StatutoryConfig,
)
from app.modules.payroll.payrun_steps_service import PayrunStepsService
from tests.conftest import TenantContext

API = "/api/v1/payroll"


def _employee(db: Session, tenant: TenantContext) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    emp = Employee(
        company_id=tenant.company_id,
        first_name="Plan",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        employee_code=f"PL-{uuid.uuid4().hex[:6]}",
        hire_date=utcnow().date(),
    )
    db.add(emp)
    db.commit()
    return emp.id


def _first_of_month(d: date) -> date:
    return d.replace(day=1)


def _next_first(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def _bonus_lines(db: Session, tenant: TenantContext, bonus_id: str) -> list[PayrollAdjustment]:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    db.expire_all()
    return (
        db.query(PayrollAdjustment)
        .filter(
            PayrollAdjustment.bonus_id == uuid.UUID(bonus_id),
            PayrollAdjustment.deleted_at.is_(None),
        )
        .all()
    )


def _create_bonus(client: TestClient, tenant: TenantContext, emp_id: uuid.UUID, amount: str):
    res = client.post(
        f"{API}/bonuses",
        json={
            "employee_id": str(emp_id),
            "payout_date": utcnow().date().isoformat(),
            "bonus_type": "Festival",
            "amount": amount,
        },
        headers=tenant.hr_headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_a_step_3_bonus_is_one_adjustment_on_the_adjustments_screen(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp_id = _employee(db, company_a)
    bonus = _create_bonus(client, company_a, emp_id, "5000")

    lines = _bonus_lines(db, company_a, bonus["id"])
    assert len(lines) == 1
    line = lines[0]
    assert (line.kind, line.category, line.status) == ("earning", "bonus", "pending")
    assert line.amount == Decimal("5000.00")
    assert line.month == _first_of_month(utcnow().date())
    assert line.employee_id == emp_id

    today = utcnow().date()
    res = client.get(
        f"{API}/adjustments",
        params={"year": today.year, "month": today.month, "employee_id": str(emp_id)},
        headers=company_a.hr_headers,
    )
    assert res.status_code == 200, res.text
    assert [(r["category"], r["amount"]) for r in res.json()] == [("bonus", "5000.00")]


@pytest.mark.parametrize("action", ["hold", "void", "paid_outside"])
def test_a_bonus_not_paid_through_payroll_leaves_no_pay_line(
    client: TestClient, db: Session, company_a: TenantContext, action: str
):
    emp_id = _employee(db, company_a)
    bonus = _create_bonus(client, company_a, emp_id, "5000")
    res = client.post(
        f"{API}/bonuses/{bonus['id']}/action",
        json={"pay_action": action},
        headers=company_a.hr_headers,
    )
    assert res.status_code == 200, res.text
    assert _bonus_lines(db, company_a, bonus["id"]) == []


def test_changing_the_action_replaces_the_pay_line_never_doubles_it(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp_id = _employee(db, company_a)
    bonus = _create_bonus(client, company_a, emp_id, "5000")
    for action in ("hold", "pay", "pay"):
        res = client.post(
            f"{API}/bonuses/{bonus['id']}/action",
            json={"pay_action": action},
            headers=company_a.hr_headers,
        )
        assert res.status_code == 200, res.text
    lines = _bonus_lines(db, company_a, bonus["id"])
    assert [line.amount for line in lines] == [Decimal("5000.00")]


def test_partial_pay_carries_the_rest_to_next_month_as_its_own_line(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp_id = _employee(db, company_a)
    bonus = _create_bonus(client, company_a, emp_id, "10000")
    res = client.post(
        f"{API}/bonuses/{bonus['id']}/action",
        json={
            "pay_action": "partially_paid",
            "partial_percent": "40",
            "remainder_action": "carry_forward",
        },
        headers=company_a.hr_headers,
    )
    assert res.status_code == 200, res.text

    this_month = _bonus_lines(db, company_a, bonus["id"])
    assert [(line.amount, line.month) for line in this_month] == [
        (Decimal("4000.00"), _first_of_month(utcnow().date()))
    ]
    nxt = db.query(PayrollBonus).filter_by(source_bonus_id=uuid.UUID(bonus["id"])).one()
    next_lines = _bonus_lines(db, company_a, str(nxt.id))
    assert [(line.amount, line.month) for line in next_lines] == [
        (Decimal("6000.00"), _next_first(utcnow().date()))
    ]


def test_a_bonus_already_taken_into_a_run_cannot_change(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp_id = _employee(db, company_a)
    bonus = _create_bonus(client, company_a, emp_id, "5000")
    (line,) = _bonus_lines(db, company_a, bonus["id"])
    line.status = "included"
    db.commit()

    res = client.post(
        f"{API}/bonuses/{bonus['id']}/action",
        json={"pay_action": "void"},
        headers=company_a.hr_headers,
    )
    assert res.status_code == 409, res.text
    lines = _bonus_lines(db, company_a, bonus["id"])
    assert [(x.status, x.amount) for x in lines] == [("included", Decimal("5000.00"))]


def test_a_recovery_instalment_is_one_deduction_line_capped_at_the_floor(
    db: Session, company_a: TenantContext
):
    emp_id = _employee(db, company_a)
    cfg = db.query(StatutoryConfig).filter_by(company_id=company_a.company_id).one()
    cfg.min_net_pay_floor = Decimal("15000.00")
    db.commit()

    svc = PayrunStepsService(db)
    rec = svc.create_recovery(company_a.company_id, emp_id, "loan", "LN-1", Decimal("50000"), 5)
    month = _first_of_month(utcnow().date())
    _, deducted = svc.apply_recovery_instalment(
        company_a.company_id, rec.id, Decimal("18000.00"), month=month
    )
    assert deducted == Decimal("3000.00")

    lines = (
        db.query(PayrollAdjustment)
        .filter(PayrollAdjustment.recovery_id == rec.id, PayrollAdjustment.deleted_at.is_(None))
        .all()
    )
    assert [(x.kind, x.category, x.amount, x.month) for x in lines] == [
        ("deduction", "recovery", Decimal("3000.00"), month)
    ]


def test_a_recovery_instalment_taking_nothing_writes_no_line(db: Session, company_a: TenantContext):
    emp_id = _employee(db, company_a)
    cfg = db.query(StatutoryConfig).filter_by(company_id=company_a.company_id).one()
    cfg.min_net_pay_floor = Decimal("15000.00")
    db.commit()

    svc = PayrunStepsService(db)
    rec = svc.create_recovery(company_a.company_id, emp_id, "loan", "LN-2", Decimal("50000"), 5)
    _, deducted = svc.apply_recovery_instalment(
        company_a.company_id, rec.id, Decimal("14000.00"), month=_first_of_month(utcnow().date())
    )
    assert deducted == Decimal("0.00")
    assert db.query(PayrollAdjustment).filter(PayrollAdjustment.recovery_id == rec.id).all() == []


def test_an_instalment_is_refused_once_the_period_is_finalised(
    db: Session, company_a: TenantContext
):
    """A recovery line may not be written into a month whose run is approved or paid."""
    emp_id = _employee(db, company_a)
    svc = PayrunStepsService(db)
    rec = svc.create_recovery(company_a.company_id, emp_id, "loan", "LN-3", Decimal("1000"), 2)
    today = utcnow().date()
    db.add(
        PayrollRun(
            company_id=company_a.company_id,
            year=today.year,
            month=today.month,
            run_type=PayrollRunType.regular,
            status=PayrollRunStatus.paid,
            idempotency_key=f"fin-{uuid.uuid4()}",
            run_by=db.execute(
                select(User.id).where(User.email == f"hr_admin@{company_a.company_id}.test")
            ).scalar_one(),
        )
    )
    db.commit()
    with pytest.raises(ConflictError):
        svc.apply_recovery_instalment(
            company_a.company_id, rec.id, Decimal("50000"), month=_first_of_month(today)
        )
