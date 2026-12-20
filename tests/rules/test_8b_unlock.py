"""Package 8b step E1/E2 — who may unlock, and what blocks it (spec 8.5).

E1: owner and hr_admin hold payroll.runs at configure by default, so they may
TRY to unlock; the company's unlock_window decides whether it succeeds.
E2: under until_paid, unlock is refused (409, naming the blocker) once a payment
batch is paid, once payslips were released, or once a statutory filing exists.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import User, UserRole
from app.modules.payroll.models import (
    PayrollRun,
    PayrollRunStatus,
    PayrollRunType,
    StatutoryConfig,
)
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext, _make_user_headers

API = "/api/v1/payroll"


def _run(
    db: Session, tenant: TenantContext, status=PayrollRunStatus.approved, years_back: int = 0
) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    today = utcnow().date()
    run = PayrollRun(
        company_id=tenant.company_id,
        year=today.year - years_back,
        month=today.month,
        run_type=PayrollRunType.regular,
        status=status,
        idempotency_key=f"unl-{uuid.uuid4()}",
        run_by=db.execute(
            select(User.id).where(User.email == f"hr_admin@{tenant.company_id}.test")
        ).scalar_one(),
    )
    db.add(run)
    db.commit()
    return run.id


def _window(db: Session, tenant: TenantContext, window: str) -> None:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    cfg = db.query(StatutoryConfig).filter_by(company_id=tenant.company_id).one()
    cfg.unlock_window = window
    cfg.unlock_requires_approval = False
    db.commit()


def _payslips_released(db: Session, tenant: TenantContext, run_id: uuid.UUID) -> None:
    """What send_payslips leaves behind: its PAYSLIPS_EMAILED audit row for the run."""
    db.add(
        AuditLog(
            company_id=tenant.company_id,
            action="PAYSLIPS_EMAILED",
            entity_type="payroll_run",
            entity_id=run_id,
            details={"count": 1},
        )
    )
    db.commit()


@pytest.mark.parametrize("role", [UserRole.hr_admin, UserRole.owner])
def test_owner_and_hr_may_unlock_without_a_custom_grant(
    client: TestClient, db: Session, company_a: TenantContext, role: UserRole
):
    run_id = _run(db, company_a)
    headers = (
        company_a.hr_headers
        if role is UserRole.hr_admin
        else _make_user_headers(db, company_a.company_id, UserRole.owner)
    )
    db.commit()
    res = client.post(f"{API}/runs/{run_id}/unlock", json={"reason": "Fix LOP"}, headers=headers)
    assert res.status_code == 200, res.text


def test_a_manager_still_may_not_unlock(client: TestClient, db: Session, company_a: TenantContext):
    run_id = _run(db, company_a)
    res = client.post(
        f"{API}/runs/{run_id}/unlock", json={"reason": "x"}, headers=company_a.manager_headers
    )
    assert res.status_code == 403


def test_released_payslips_block_unlock_under_until_paid(
    client: TestClient, db: Session, company_a: TenantContext
):
    run_id = _run(db, company_a)
    _payslips_released(db, company_a, run_id)
    res = client.post(
        f"{API}/runs/{run_id}/unlock", json={"reason": "Fix"}, headers=company_a.hr_headers
    )
    assert res.status_code == 409, res.text
    assert "payslip" in res.json()["error"]["message"].lower()


def test_a_paid_batch_names_itself_as_the_blocker(
    client: TestClient, db: Session, company_a: TenantContext
):
    run_id = _run(db, company_a, PayrollRunStatus.paid)
    res = client.post(
        f"{API}/runs/{run_id}/unlock", json={"reason": "Fix"}, headers=company_a.hr_headers
    )
    assert res.status_code == 409, res.text
    assert "paid" in res.json()["error"]["message"].lower()


def test_always_window_ignores_released_payslips(
    client: TestClient, db: Session, company_a: TenantContext
):
    _window(db, company_a, "always")
    run_id = _run(db, company_a)
    _payslips_released(db, company_a, run_id)
    res = client.post(
        f"{API}/runs/{run_id}/unlock", json={"reason": "Fix"}, headers=company_a.hr_headers
    )
    assert res.status_code == 200, res.text


def test_another_runs_released_payslips_do_not_block(
    client: TestClient, db: Session, company_a: TenantContext
):
    other = _run(db, company_a, years_back=1)
    _payslips_released(db, company_a, other)
    run_id = _run(db, company_a)
    res = client.post(
        f"{API}/runs/{run_id}/unlock", json={"reason": "Fix"}, headers=company_a.hr_headers
    )
    assert res.status_code == 200, res.text
