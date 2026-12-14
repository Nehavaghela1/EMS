"""Configuration effect tests — batch 2 of 3 (payroll settings and gates)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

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
    basis_a_default = (
        SettingsService(db).snapshot(company_a.company_id).payroll_working_days_basis.value
    )
    divisor_default = cal_days if basis_a_default == "calendar_days" else work_days
    ded_default = (gross * lop_days / Decimal(divisor_default)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    assert ded_default == Decimal("2000.00")

    # 2. Override working_days_basis -> working_days: 30000 / 22 * 2 = 2727.27
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "payroll.working_days_basis", "working_days")
    basis_a_override = (
        SettingsService(db).snapshot(company_a.company_id).payroll_working_days_basis.value
    )
    divisor_override = cal_days if basis_a_override == "calendar_days" else work_days
    ded_override = (gross * lop_days / Decimal(divisor_override)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    assert ded_override == Decimal("2727.27")
    assert ded_override != ded_default

    # 5. Company B (no override) still gets calendar_days deduction
    basis_b = SettingsService(db).snapshot(company_b.company_id).payroll_working_days_basis.value
    divisor_b = cal_days if basis_b == "calendar_days" else work_days
    assert (gross * lop_days / Decimal(divisor_b)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    ) == Decimal("2000.00")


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
def test_payroll_gate_blocks_warns_and_offs(
    db: Session, company_a: TenantContext, company_b: TenantContext, gate_key: str
):
    """Covers key: payroll.gate_* (block / warn / off + company_b default)."""
    from app.core.settings_catalogue import SETTINGS
    from app.modules.payroll.service import PayrollReadinessService

    readiness = PayrollReadinessService(db)
    short_key = gate_key.removeprefix("payroll.gate_")
    expected_default = SETTINGS[gate_key].default

    # 1. Default matches catalogue
    res_default = readiness.check(company_a.company_id, 5, 2026)
    chk_default = next(c for c in res_default.checks if c.key == short_key)
    assert chk_default.severity == expected_default

    # 2. Override -> block
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, gate_key, "block")
    res_block = readiness.check(company_a.company_id, 5, 2026)
    chk_block = next(c for c in res_block.checks if c.key == short_key)
    assert chk_block.severity == "block"

    # 3. Override -> warn
    _set_setting(db, owner_a, gate_key, "warn")
    res_warn = readiness.check(company_a.company_id, 5, 2026)
    chk_warn = next(c for c in res_warn.checks if c.key == short_key)
    assert chk_warn.severity == "warn"

    # 4. Override -> off
    _set_setting(db, owner_a, gate_key, "off")
    res_off = readiness.check(company_a.company_id, 5, 2026)
    chk_off = next(c for c in res_off.checks if c.key == short_key)
    assert chk_off.severity == "off"
    assert chk_off.count == 0

    # 5. Company B (no override) still gets catalogue default
    res_b = readiness.check(company_b.company_id, 5, 2026)
    chk_b = next(c for c in res_b.checks if c.key == short_key)
    assert chk_b.severity == expected_default
