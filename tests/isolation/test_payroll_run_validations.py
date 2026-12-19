"""RLS isolation for payroll_run_validations (package 5)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.payroll.models import PayrollRunValidation
from tests.conftest import TenantContext


def _finding(company: TenantContext, fingerprint: str = "f1") -> PayrollRunValidation:
    return PayrollRunValidation(
        company_id=company.company_id,
        period_year=2026,
        period_month=10,
        run_type="regular",
        severity="error",
        code="missing_salary",
        message="An employee has no salary structure assigned, so gross cannot be computed.",
        fingerprint=fingerprint,
    )


def test_another_tenant_sees_no_findings(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(_finding(company_a))
    db.commit()
    assert db.query(PayrollRunValidation).count() == 1

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(PayrollRunValidation).count() == 0


def test_a_tenant_cannot_write_a_finding_for_another(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(_finding(company_a, "f2"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
