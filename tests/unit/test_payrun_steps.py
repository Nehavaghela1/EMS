"""Package 8: Unit and isolation tests for six-step pay run service."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.hr.models import Employee
from app.modules.identity.models import Company, User
from app.modules.payroll.models import (
    PayrollRun,
    PayrollRunStatus,
    PayrollRunType,
    StatutoryConfig,
)
from app.modules.payroll.payrun_steps_service import PayrunStepsService
from tests.settings_helpers import set_company_setting


def _seed_company_and_emp(db, name: str = "Acme"):
    from sqlalchemy import text

    cid = uuid.uuid4()
    eid = uuid.uuid4()
    uid = uuid.uuid4()
    db.execute(text("SELECT set_config('app.current_company_id', :cid, false)"), {"cid": str(cid)})
    db.add(Company(id=cid, name=name, code=f"C-{cid.hex[:6]}", email=f"{cid.hex[:6]}@co.com"))
    db.flush()
    db.add(
        User(
            id=uid,
            company_id=cid,
            email=f"{uid.hex[:8]}@example.com",
            hashed_password="x",
        )
    )
    db.add(
        Employee(
            id=eid,
            company_id=cid,
            employee_code=f"E-{eid.hex[:6]}",
            first_name="Test",
            last_name="User",
            email=f"{eid.hex[:8]}@example.com",
            hire_date=date(2025, 1, 1),
        )
    )
    db.flush()
    return cid, uid, eid


def test_lop_summary_and_reversal(db):
    cid, uid, eid = _seed_company_and_emp(db, "LopCo")
    svc = PayrunStepsService(db)

    # O47 / P23: "Actual LOP" is the pay run's resolver figure, never a caller's number.
    from app.modules.payroll.attendance_resolver import MonthAttendanceResolver

    actual = (
        MonthAttendanceResolver(db, cid)
        .resolve(db.get(Employee, eid), date(2026, 12, 1), date(2026, 12, 31))
        .lop_days
    )
    assert actual > 0  # no attendance at all: every working day is loss of pay

    # Comment mandatory when adjustment is set
    with pytest.raises(ValidationError):
        svc.upsert_lop_summary(cid, uid, 2026, 12, eid, Decimal("1"), None)

    # Negative final LOP rejected
    with pytest.raises(ValidationError):
        svc.upsert_lop_summary(cid, uid, 2026, 12, eid, -(actual + 1), "Fix")

    row = svc.upsert_lop_summary(cid, uid, 2026, 12, eid, Decimal("-0.5"), "Half day")
    assert row.actual_lop_days == actual
    assert row.final_lop_days == actual - Decimal("0.5")

    # Reversal against non-finalized period refused
    with pytest.raises(ConflictError):
        svc.create_lop_reversal(cid, uid, 2026, 12, 2026, 11, eid, Decimal("1"), "Oops")

    # Finalize Nov 2026 and retry
    run_nov = PayrollRun(
        company_id=cid,
        year=2026,
        month=11,
        run_type=PayrollRunType.regular,
        status=PayrollRunStatus.approved,
        idempotency_key=f"key-{uuid.uuid4()}",
        run_by=uid,
    )
    db.add(run_nov)
    db.commit()

    # Package 25: a reversal pays days back at the rate the source month paid, so an
    # employee with no pay in that run has nothing to give back (paid path: test_25).
    with pytest.raises(ValidationError):
        svc.create_lop_reversal(cid, uid, 2026, 12, 2026, 11, eid, Decimal("1"), "Approved")


def test_bonus_partial_pay_and_carry_forward(db):
    cid, uid, eid = _seed_company_and_emp(db, "BonusCo")
    svc = PayrunStepsService(db)

    b = svc.create_bonus(cid, eid, date(2026, 12, 15), "Performance", Decimal("10000.00"))
    updated = svc.apply_bonus_action(
        cid, b.id, "partially_paid", partial_percent=Decimal("40"), remainder_action="carry_forward"
    )
    assert updated.paid_amount == Decimal("4000.00")
    assert updated.carried_forward_amount == Decimal("6000.00")
    assert updated.status == "carried_forward"

    jan_bonuses = svc.list_bonuses(cid, year=2027, month=1)
    assert len(jan_bonuses) == 1
    assert jan_bonuses[0].amount == Decimal("6000.00")
    assert jan_bonuses[0].source_bonus_id == b.id


def test_deduction_recovery_net_pay_floor(db):
    cid, uid, eid = _seed_company_and_emp(db, "RecCo")
    db.add(StatutoryConfig(company_id=cid, country="IN"))
    db.commit()
    set_company_setting(db, cid, payroll__min_net_pay_floor="15000.00")

    svc = PayrunStepsService(db)
    rec = svc.create_recovery(cid, eid, "loan", "LN-101", Decimal("50000.00"), 5)
    assert rec.instalment_amount == Decimal("10000.00")

    # Net pay is 18000, floor is 15000 -> max allowed deduction is 3000
    rec_after, deducted = svc.apply_recovery_instalment(
        cid, rec.id, Decimal("18000.00"), month=date(2026, 12, 1)
    )
    assert deducted == Decimal("3000.00")
    assert rec_after.floor_adjusted is True
    assert rec_after.outstanding == Decimal("47000.00")


def test_unlock_policy_and_tenant_isolation(db):
    cid1, uid1, eid1 = _seed_company_and_emp(db, "UnlockCo1")
    cid2, uid2, eid2 = _seed_company_and_emp(db, "UnlockCo2")

    from sqlalchemy import text

    db.execute(text("SELECT set_config('app.current_company_id', :cid, false)"), {"cid": str(cid1)})
    cfg = StatutoryConfig(company_id=cid1, country="IN")
    db.add(cfg)
    run = PayrollRun(
        company_id=cid1,
        year=2026,
        month=12,
        run_type=PayrollRunType.regular,
        status=PayrollRunStatus.approved,
        idempotency_key=f"key-{uuid.uuid4()}",
        run_by=uid1,
    )
    db.add(run)
    db.commit()

    svc = PayrunStepsService(db)

    # Tenant isolation -> 404
    with pytest.raises(NotFoundError):
        svc.get_steps(cid2, run.id)

    # Missing configure perm -> 403
    with pytest.raises(ForbiddenError):
        svc.unlock_run(cid1, uid1, run.id, "Fix", has_configure_perm=False)

    # unlock_window == never -> 409
    set_company_setting(db, cid1, payroll__unlock_window="never")
    with pytest.raises(ConflictError):
        svc.unlock_run(cid1, uid1, run.id, "Fix", has_configure_perm=True)

    # Switch to until_paid + requires_approval -> 202
    set_company_setting(
        db, cid1, payroll__unlock_window="until_paid", payroll__unlock_requires_approval=True
    )

    unlock, code = svc.unlock_run(cid1, uid1, run.id, "Fix", has_configure_perm=True)
    assert code == 202
    assert unlock.status == "pending"

    # Empty reason -> 422
    with pytest.raises(ValidationError):
        svc.unlock_run(cid1, uid1, run.id, "   ", has_configure_perm=True)
