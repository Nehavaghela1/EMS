"""RLS and route isolation for the six pay-run tables (package 8).

Tables: payroll_lop_summaries, payroll_lop_reversals, payroll_bonuses,
payroll_deduction_recoveries, payroll_run_unlocks, payroll_run_steps.

For each table: company B cannot read company A's row, and cannot write a row
tagged with company A. Then, through the HTTP routes: company B gets 404 on
company A's run and bonus, never sees company A's rows in its lists, and cannot
attach a row to company A's employee (a foreign key alone does not stop that,
because Postgres checks foreign keys without RLS).
"""

import uuid
from collections.abc import Callable
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import RolePermission, User, UserRole
from app.modules.payroll.models import (
    PayrollBonus,
    PayrollDeductionRecovery,
    PayrollLopReversal,
    PayrollLopSummary,
    PayrollRun,
    PayrollRunStatus,
    PayrollRunStep,
    PayrollRunType,
    PayrollRunUnlock,
)
from tests.conftest import TenantContext

API = "/api/v1/payroll"


class _Seed:
    """Company A's employee, HR user and payroll run, created under A's RLS context."""

    def __init__(self, db: Session, tenant: TenantContext):
        bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
        self.company_id = tenant.company_id
        self.user_id = db.execute(
            select(User.id).where(
                User.company_id == tenant.company_id,
                User.email == f"hr_admin@{tenant.company_id}.test",
            )
        ).scalar_one()
        emp = Employee(
            company_id=tenant.company_id,
            first_name="Iso",
            email=f"{uuid.uuid4().hex[:8]}@example.com",
            employee_code=f"ISO-{uuid.uuid4().hex[:6]}",
            hire_date=utcnow().date(),
        )
        db.add(emp)
        db.flush()
        self.employee_id = emp.id
        today = utcnow().date()
        run = PayrollRun(
            company_id=tenant.company_id,
            year=today.year,
            month=today.month,
            run_type=PayrollRunType.regular,
            status=PayrollRunStatus.approved,
            idempotency_key=f"iso-{uuid.uuid4()}",
            run_by=self.user_id,
        )
        db.add(run)
        db.commit()
        self.run_id = run.id


def _lop_summary(s: _Seed) -> PayrollLopSummary:
    today = utcnow().date()
    return PayrollLopSummary(
        company_id=s.company_id,
        period_year=today.year,
        period_month=today.month,
        employee_id=s.employee_id,
        actual_lop_days=Decimal("1.00"),
        final_lop_days=Decimal("1.00"),
    )


def _lop_reversal(s: _Seed) -> PayrollLopReversal:
    today = utcnow().date()
    return PayrollLopReversal(
        company_id=s.company_id,
        period_year=today.year,
        period_month=today.month,
        source_period_year=today.year,
        source_period_month=today.month,
        employee_id=s.employee_id,
        reversed_days=Decimal("1.00"),
        comment="Iso",
    )


def _bonus(s: _Seed) -> PayrollBonus:
    return PayrollBonus(
        company_id=s.company_id,
        employee_id=s.employee_id,
        payout_date=utcnow().date(),
        bonus_type="Festival",
        amount=Decimal("1000.00"),
    )


def _recovery(s: _Seed) -> PayrollDeductionRecovery:
    return PayrollDeductionRecovery(
        company_id=s.company_id,
        employee_id=s.employee_id,
        origin_type="loan",
        origin_id="ISO-1",
        total_amount=Decimal("1000.00"),
        outstanding=Decimal("1000.00"),
        instalment_amount=Decimal("500.00"),
        instalment_count=2,
    )


def _unlock(s: _Seed) -> PayrollRunUnlock:
    return PayrollRunUnlock(
        company_id=s.company_id, run_id=s.run_id, unlocked_by=s.user_id, reason="Iso"
    )


def _step(s: _Seed) -> PayrollRunStep:
    return PayrollRunStep(company_id=s.company_id, run_id=s.run_id, step_key="leaves_attendance")


ROW_FACTORIES: list[tuple[type, Callable[[_Seed], object]]] = [
    (PayrollLopSummary, _lop_summary),
    (PayrollLopReversal, _lop_reversal),
    (PayrollBonus, _bonus),
    (PayrollDeductionRecovery, _recovery),
    (PayrollRunUnlock, _unlock),
    (PayrollRunStep, _step),
]
IDS = [model.__tablename__ for model, _ in ROW_FACTORIES]


@pytest.mark.parametrize(("model", "factory"), ROW_FACTORIES, ids=IDS)
def test_a_tenant_cannot_read_another_tenants_row(
    db: Session, company_a: TenantContext, company_b: TenantContext, model, factory
):
    seed = _Seed(db, company_a)
    row = factory(seed)
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(model).filter_by(id=row_id).all() == []


@pytest.mark.parametrize(("model", "factory"), ROW_FACTORIES, ids=IDS)
def test_a_tenant_cannot_write_another_tenants_row(
    db: Session, company_a: TenantContext, company_b: TenantContext, model, factory
):
    seed = _Seed(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(factory(seed))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()


def test_another_tenants_run_steps_and_unlock_return_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    seed = _Seed(db, company_a)
    db.add(_step(seed))
    db.commit()
    # Unlock needs payroll.runs at configure (8.5 rule 1, 403 first); give company B's
    # HR that grant so the call reaches the run lookup and must answer 404.
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        RolePermission(
            company_id=company_b.company_id,
            role=UserRole.hr_admin.value,
            permission_key="payroll.runs",
            level=PermissionLevel.configure.value,
            scope=PermissionScope.company.value,
        )
    )
    db.commit()

    hdr = company_b.hr_headers
    assert client.get(f"{API}/runs/{seed.run_id}/steps", headers=hdr).status_code == 404
    res = client.post(f"{API}/runs/{seed.run_id}/steps/leaves_attendance/complete", headers=hdr)
    assert res.status_code == 404
    res = client.post(f"{API}/runs/{seed.run_id}/unlock", json={"reason": "x"}, headers=hdr)
    assert res.status_code == 404
    res = client.get(f"{API}/runs/{seed.run_id}/net-salary-review", headers=hdr)
    assert res.status_code == 404
    res = client.get(f"{API}/runs/{seed.run_id}/compare/{seed.employee_id}", headers=hdr)
    assert res.status_code == 404

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.query(PayrollRunUnlock).filter_by(run_id=seed.run_id).all() == []
    step = db.query(PayrollRunStep).filter_by(run_id=seed.run_id).one()
    assert step.completed is False


def test_another_tenants_bonus_action_returns_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    seed = _Seed(db, company_a)
    bonus = _bonus(seed)
    db.add(bonus)
    db.commit()
    bonus_id = bonus.id

    res = client.post(
        f"{API}/bonuses/{bonus_id}/action",
        json={"pay_action": "hold"},
        headers=company_b.hr_headers,
    )
    assert res.status_code == 404
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.get(PayrollBonus, bonus_id).pay_action == "pay"


def test_lists_never_show_another_tenants_rows(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    seed = _Seed(db, company_a)
    for factory in (_lop_summary, _lop_reversal, _bonus, _recovery):
        db.add(factory(seed))
    db.commit()

    today = utcnow().date()
    period = {"year": today.year, "month": today.month}
    hdr = company_b.hr_headers
    for path, params in (
        ("lop-summaries", period),
        ("lop-reversals", period),
        ("bonuses", period),
        ("recoveries", None),
    ):
        res = client.get(f"{API}/{path}", params=params, headers=hdr)
        assert res.status_code == 200, (path, res.text)
        assert str(seed.employee_id) not in res.text, path


def test_rows_cannot_be_attached_to_another_tenants_employee(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Company B posts company A's employee_id: 404, and nothing is written."""
    seed = _Seed(db, company_a)
    today = utcnow().date()
    emp = str(seed.employee_id)
    hdr = company_b.hr_headers

    attempts = [
        (
            "put",
            "lop-summaries",
            {
                "period_year": today.year,
                "period_month": today.month,
                "employee_id": emp,
                "actual_lop_days": "1",
            },
        ),
        (
            "post",
            "lop-reversals",
            {
                "period_year": today.year,
                "period_month": today.month,
                "source_period_year": today.year,
                "source_period_month": today.month,
                "employee_id": emp,
                "reversed_days": "1",
                "comment": "x",
            },
        ),
        (
            "post",
            "bonuses",
            {
                "employee_id": emp,
                "payout_date": today.isoformat(),
                "bonus_type": "Festival",
                "amount": "1000",
            },
        ),
        (
            "post",
            "recoveries",
            {
                "employee_id": emp,
                "origin_type": "loan",
                "origin_id": "X-1",
                "total_amount": "1000",
                "instalment_count": 2,
            },
        ),
    ]
    statuses = {
        path: getattr(client, method)(f"{API}/{path}", json=body, headers=hdr).status_code
        for method, path, body in attempts
    }
    assert statuses == {path: 404 for _, path, _ in attempts}

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    for model in (PayrollLopSummary, PayrollLopReversal, PayrollBonus, PayrollDeductionRecovery):
        assert db.query(model).filter_by(employee_id=seed.employee_id).all() == [], model
