"""Package 8b step D — every six-step write is audited (CLAUDE.md audit rule, spec 8.5).

Each change writes exactly one audit row in the same commit, naming the actor and
the entity. Details are ids, actions and statuses only: never a reason, comment
or amount. Unlock is stricter (8.5): EVERY outcome is audited, refusals included.
"""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import RolePermission, User, UserRole
from app.modules.payroll.models import (
    PayrollItem,
    PayrollRun,
    PayrollRunStatus,
    PayrollRunType,
)
from app.modules.payroll.payrun_steps_service import PayrunStepsService
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.settings_helpers import set_company_setting

API = "/api/v1/payroll"
SECRET_WORDS = ("Diwali-secret-comment", "Unlock-secret-reason")


def _hr_id(db: Session, tenant: TenantContext) -> uuid.UUID:
    return db.execute(
        select(User.id).where(User.email == f"hr_admin@{tenant.company_id}.test")
    ).scalar_one()


def _employee(db: Session, tenant: TenantContext) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    emp = Employee(
        company_id=tenant.company_id,
        first_name="Aud",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        employee_code=f"AU-{uuid.uuid4().hex[:6]}",
        hire_date=utcnow().date(),
    )
    db.add(emp)
    db.commit()
    return emp.id


def _run(
    db: Session, tenant: TenantContext, status: PayrollRunStatus, years_back: int = 0
) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    today = utcnow().date()
    run = PayrollRun(
        company_id=tenant.company_id,
        year=today.year - years_back,
        month=today.month,
        run_type=PayrollRunType.regular,
        status=status,
        idempotency_key=f"aud-{uuid.uuid4()}",
        run_by=_hr_id(db, tenant),
    )
    db.add(run)
    db.commit()
    return run.id


def _grant_configure(db: Session, tenant: TenantContext) -> None:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    exists = db.execute(
        select(RolePermission.id).where(
            RolePermission.company_id == tenant.company_id,
            RolePermission.role == UserRole.hr_admin.value,
            RolePermission.permission_key == "payroll.runs",
        )
    ).first()
    if exists is None:
        db.add(
            RolePermission(
                company_id=tenant.company_id,
                role=UserRole.hr_admin.value,
                permission_key="payroll.runs",
                level=PermissionLevel.configure.value,
                scope=PermissionScope.company.value,
            )
        )
        db.commit()


def _set_policy(db: Session, tenant: TenantContext, window: str, approval: bool) -> None:
    set_company_setting(db, tenant.company_id, payroll__unlock_window=window)
    if window != "never":
        set_company_setting(db, tenant.company_id, payroll__unlock_requires_approval=approval)


def _audits(db: Session, tenant: TenantContext, action: str) -> list[AuditLog]:
    db.expire_all()
    return list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.company_id == tenant.company_id, AuditLog.action == action
            )
        )
    )


def _assert_clean(row: AuditLog) -> None:
    text = str(row.details or {})
    for word in SECRET_WORDS:
        assert word not in text, (row.action, text)
    for key in ("reason", "comment", "amount", "paid_amount", "total_amount"):
        assert key not in (row.details or {}), (row.action, key)


def test_each_step_write_leaves_exactly_one_clean_audit_row(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = str(_employee(db, company_a))
    hr = company_a.hr_headers
    hr_id = _hr_id(db, company_a)
    today = utcnow().date()

    res = client.put(
        f"{API}/lop-summaries",
        json={
            "period_year": today.year,
            "period_month": today.month,
            "employee_id": emp,
            "actual_lop_days": "1",
            "lop_adjustment_days": "1",
            "comment": SECRET_WORDS[0],
        },
        headers=hr,
    )
    assert res.status_code == 200, res.text
    source_run = _run(db, company_a, PayrollRunStatus.approved, years_back=1)  # finalized
    # Package 25: a reversal is priced from what the source month paid, so it needs a paid
    # item there with at least the reversed day lost.
    pay = Decimal("29000.00")
    db.add(
        PayrollItem(
            company_id=company_a.company_id,
            payroll_run_id=source_run,
            employee_id=uuid.UUID(emp),
            ctc_snapshot=pay * 12,
            gross_salary=pay,
            total_deductions=Decimal("0"),
            net_salary=pay,
            employer_cost=pay,
            earnings_json=[{"code": "BASIC", "name": "Basic", "amount": str(pay)}],
            deductions_json=[],
            employer_contributions_json=[],
            working_days=Decimal("30"),
            present_days=Decimal("29"),
            lop_days=Decimal("1"),
        )
    )
    db.commit()
    res = client.post(
        f"{API}/lop-reversals",
        json={
            "period_year": today.year,
            "period_month": today.month,
            "source_period_year": today.year - 1,
            "source_period_month": today.month,
            "employee_id": emp,
            "reversed_days": "1",
            "comment": SECRET_WORDS[0],
        },
        headers=hr,
    )
    assert res.status_code == 201, res.text
    res = client.post(
        f"{API}/bonuses",
        json={
            "employee_id": emp,
            "payout_date": today.isoformat(),
            "bonus_type": "Festival",
            "amount": "5000",
            "comment": SECRET_WORDS[0],
        },
        headers=hr,
    )
    assert res.status_code == 201, res.text
    bonus_id = res.json()["id"]
    res = client.post(
        f"{API}/bonuses/{bonus_id}/action",
        json={"pay_action": "hold", "comment": SECRET_WORDS[0]},
        headers=hr,
    )
    assert res.status_code == 200, res.text
    res = client.post(
        f"{API}/recoveries",
        json={
            "employee_id": emp,
            "origin_type": "loan",
            "origin_id": "AU-1",
            "total_amount": "1000",
            "instalment_count": 2,
            "comment": SECRET_WORDS[0],
        },
        headers=hr,
    )
    assert res.status_code == 201, res.text
    run_id = _run(db, company_a, PayrollRunStatus.draft)
    res = client.post(f"{API}/runs/{run_id}/steps/leaves_attendance/complete", headers=hr)
    assert res.status_code == 200, res.text

    for action in (
        "payroll.lop_summary_saved",
        "payroll.lop_reversal_created",
        "payroll.bonus_created",
        "payroll.bonus_action_applied",
        "payroll.recovery_created",
        "payroll.run_step_completed",
    ):
        rows = _audits(db, company_a, action)
        assert len(rows) == 1, action
        assert rows[0].actor_user_id == hr_id, action
        assert rows[0].entity_id is not None, action
        _assert_clean(rows[0])


def test_a_recovery_instalment_is_audited(db: Session, company_a: TenantContext):
    emp = _employee(db, company_a)
    svc = PayrunStepsService(db)
    rec = svc.create_recovery(company_a.company_id, emp, "loan", "AU-2", Decimal("1000"), 2)
    svc.apply_recovery_instalment(
        company_a.company_id, rec.id, Decimal("50000"), month=utcnow().date().replace(day=1)
    )
    (row,) = _audits(db, company_a, "payroll.recovery_instalment_taken")
    assert row.entity_id == rec.id
    _assert_clean(row)


@pytest.mark.parametrize(
    ("window", "approval", "run_status", "reason", "code", "action", "outcome"),
    [
        ("until_paid", False, "approved", SECRET_WORDS[1], 200, "payroll.run_unlocked", "unlocked"),
        (
            "until_paid",
            True,
            "approved",
            SECRET_WORDS[1],
            202,
            "payroll.run_unlock_requested",
            "pending_approval",
        ),
        (
            "never",
            False,
            "approved",
            SECRET_WORDS[1],
            409,
            "payroll.run_unlock_refused",
            "policy_never",
        ),
        ("until_paid", False, "paid", SECRET_WORDS[1], 409, "payroll.run_unlock_refused", "paid"),
        ("until_paid", False, "approved", "   ", 422, "payroll.run_unlock_refused", "no_reason"),
    ],
)
def test_every_unlock_outcome_is_audited(
    client: TestClient,
    db: Session,
    company_a: TenantContext,
    window: str,
    approval: bool,
    run_status: str,
    reason: str,
    code: int,
    action: str,
    outcome: str,
):
    _grant_configure(db, company_a)
    _set_policy(db, company_a, window, approval)
    run_id = _run(db, company_a, PayrollRunStatus(run_status))

    res = client.post(
        f"{API}/runs/{run_id}/unlock", json={"reason": reason}, headers=company_a.hr_headers
    )
    assert res.status_code == code, res.text

    rows = _audits(db, company_a, action)
    assert len(rows) == 1, action
    assert rows[0].entity_id == run_id
    assert rows[0].actor_user_id == _hr_id(db, company_a)
    assert (rows[0].details or {}).get("outcome") == outcome
    _assert_clean(rows[0])
