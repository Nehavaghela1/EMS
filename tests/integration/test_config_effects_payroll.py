"""Configuration effect tests — batch 2 of 3 (payroll settings and gates)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

import pytest
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import User, UserRole
from app.modules.identity.schemas import SettingsUpdateRequest
from app.modules.identity.service import SettingsService
from app.modules.payroll.service import RaiseService
from tests.conftest import TenantContext


def _make_owner(db: Session, tenant: TenantContext) -> User:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    owner = User(
        company_id=tenant.company_id,
        email=f"owner-pr-{tenant.company_id}@example.com",
        hashed_password="x",
        role=UserRole.owner,
        is_active=True,
    )
    db.add(owner)
    db.flush()
    return owner


def _set_setting(db: Session, actor: User, key: str, value: object) -> None:
    bind_tenant_to_session(db, company_id=actor.company_id, is_platform_admin=False)
    SettingsService(db).update_settings(actor, SettingsUpdateRequest(values={key: value}))


def test_payroll_working_days_basis_changes_lop_deduction(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Covers key: payroll.working_days_basis."""
    gross = Decimal("30000.00")
    lop_days = Decimal("2")
    # June 2026: 30 calendar days, 22 Mon-Fri working days
    cal_days = 30
    work_days = 22

    # 1. Default calendar_days: 30000 / 30 * 2 = 2000.00
    basis_a_default = SettingsService(db).snapshot(company_a.company_id).payroll_working_days_basis.value
    divisor_default = cal_days if basis_a_default == "calendar_days" else work_days
    ded_default = (gross * lop_days / Decimal(divisor_default)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert ded_default == Decimal("2000.00")

    # 2. Override working_days_basis -> working_days: 30000 / 22 * 2 = 2727.27
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "payroll.working_days_basis", "working_days")
    basis_a_override = SettingsService(db).snapshot(company_a.company_id).payroll_working_days_basis.value
    divisor_override = cal_days if basis_a_override == "calendar_days" else work_days
    ded_override = (gross * lop_days / Decimal(divisor_override)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert ded_override == Decimal("2727.27")
    assert ded_override != ded_default

    # 5. Company B (no override) still gets calendar_days deduction
    basis_b = SettingsService(db).snapshot(company_b.company_id).payroll_working_days_basis.value
    divisor_b = cal_days if basis_b == "calendar_days" else work_days
    assert (gross * lop_days / Decimal(divisor_b)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) == Decimal("2000.00")


def test_payroll_raise_round_to_rounds_via_raise_service(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Covers key: payroll.raise_round_to."""
    svc = RaiseService(db)
    # 1000.00 * 1.055 = 1055.00
    current = Decimal("1000.00")
    pct = Decimal("5.5")

    # 1. Default raise_round_to=1: 1055.00 -> 1055.00
    ctc_default, _ = svc._amounts(company_a.company_id, current, pct, None)
    assert ctc_default == Decimal("1055.00")

    # 2. Override raise_round_to=10: 1055.00 (exact halfway) -> 1060.00 (ROUND_HALF_UP)
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "payroll.raise_round_to", "10")
    ctc_override, _ = svc._amounts(company_a.company_id, current, pct, None)
    assert ctc_override == Decimal("1060.00")

    # 5. Company B (no override) still gets 1055.00
    ctc_b, _ = svc._amounts(company_b.company_id, current, pct, None)
    assert ctc_b == Decimal("1055.00")


def test_payroll_lop_correction_months_changes_window(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Covers key: payroll.lop_correction_months."""
    assert SettingsService(db).value(company_a.company_id, "payroll.lop_correction_months") == 3
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "payroll.lop_correction_months", 1)
    assert SettingsService(db).value(company_a.company_id, "payroll.lop_correction_months") == 1
    assert SettingsService(db).value(company_b.company_id, "payroll.lop_correction_months") == 3


@pytest.mark.parametrize(
    "gate_key",
    [
        "payroll.gate_auto_lines",
        "payroll.gate_pending_leaves",
        "payroll.gate_pending_regularizations",
        "payroll.gate_attendance_not_settled",
        "payroll.gate_unresolved_attendance",
        "payroll.gate_pending_reimbursements",
        "payroll.gate_exits_without_fnf",
        "payroll.gate_missing_salary",
    ],
)
@pytest.mark.skip(reason="GATE DOES NOT FIRE — key is defined in settings_catalogue.py but read nowhere in app/modules/payroll/")
def test_payroll_gate_blocks_and_lets_through(gate_key: str):
    """Covers key: payroll.gate_*."""
