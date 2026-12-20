"""RLS isolation for payroll_payment_batches (package 9, Part B)."""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.payroll.models import (
    PayrollPaymentBatch,
    PayrollRun,
    PayrollRunStatus,
    PayrollRunType,
)
from tests.conftest import TenantContext


def _batch(company_id: uuid.UUID, run_id: uuid.UUID, user_id: uuid.UUID) -> PayrollPaymentBatch:
    return PayrollPaymentBatch(
        company_id=company_id,
        payroll_run_id=run_id,
        name="Batch",
        status="not_paid",
        total_amount=Decimal("100.00"),
        created_by=user_id,
    )


def _run_and_user(db: Session, company_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """A run and a user of this company; nothing else is needed."""
    user_id = db.execute(
        text("SELECT id FROM users WHERE company_id = :c LIMIT 1"), {"c": str(company_id)}
    ).scalar_one()
    run = PayrollRun(
        company_id=company_id,
        month=1,
        year=2020,
        status=PayrollRunStatus.approved,
        run_type=PayrollRunType.regular,
        idempotency_key=f"iso-{uuid.uuid4()}",
        run_by=user_id,
    )
    db.add(run)
    db.flush()
    run_id = run.id
    return run_id, user_id


def test_a_tenant_cannot_read_another_tenants_batch(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    run_id, user_id = _run_and_user(db, company_a.company_id)
    row = _batch(company_a.company_id, run_id, user_id)
    db.add(row)
    db.commit()
    row_id = row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(PayrollPaymentBatch).filter(PayrollPaymentBatch.id == row_id).all() == []


def test_a_tenant_cannot_write_another_tenants_batch(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    run_id, user_id = _run_and_user(db, company_a.company_id)
    db.commit()
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(_batch(company_a.company_id, run_id, user_id))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
