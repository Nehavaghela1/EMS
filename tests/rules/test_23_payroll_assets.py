"""Package 23, boxes 10 (Payroll) and 14 (Assets).

Y1 The unlock policy is a setting now (the statutory_configs columns are gone): never
   refuses, "until anyone is paid" with a second person waits (202); "needs a second
   person" is inactive while reopening is never allowed (S68).
Y2 ``payroll.recovery_max_instalments`` refuses a longer plan; "no limit" allows it.
Y3 ``payroll.bonus_remainder_default`` decides the unpaid part when the payer does not.
Y4 S13: a pay setting changed after a period is finalized never reaches it — the
   finalized run's figures stay, the month cannot be run again, and the impact names
   the first period it applies to. A change during a run is refused (E12 covers that).
A1 ``proposed_recovery``: each basis and percentage, half up.
A2 The proposal on a damaged return follows the company's basis and percentage.
A3 ``assets.salary_recovery_instalments`` above one makes a payroll recovery plan (the
   package 8 path), not a second deduction path; one keeps the single deduction.
A4 ``assets.return_photos`` = required refuses a return without a photo.
"""

from __future__ import annotations

import io
import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationError
from app.db.rls import bind_tenant_to_session
from app.modules.hr.asset_lifecycle import proposed_recovery
from app.modules.hr.asset_schemas import AssetValuation
from app.modules.hr.models import Department
from app.modules.identity.models import User, UserRole
from app.modules.payroll.models import (
    PayrollBonus,
    PayrollDeductionRecovery,
    PayrollRun,
    PayrollRunStatus,
)
from app.modules.payroll.payrun_steps_service import PayrunStepsService
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import _month_back, _post_run
from tests.rules.test_8b_recovery_in_run import _items, _rates, _two  # noqa: F401
from tests.rules.test_pkg06_assets import (
    PNG,
    A,
    _asset,
    _category,
    _damaged_return,
    _issue,
    _person,
    _two_years_ago,
)
from tests.settings_helpers import set_company_setting

BASE = "/api/v1/companies/me/settings"


@pytest.fixture
def world(db: Session, company_a: TenantContext) -> dict:
    """The asset world of test_pkg06_assets: owner, department head, worker, HR."""
    cid = company_a.company_id
    owner = _person(db, cid, UserRole.owner)
    head = _person(db, cid, UserRole.manager)
    dept = Department(
        company_id=cid, name=f"Ops {uuid.uuid4().hex[:4]}", head_employee_id=head.emp.id
    )
    db.add(dept)
    db.commit()
    worker = _person(db, cid, UserRole.employee, dept.id)
    hr = _person(db, cid, UserRole.hr_admin)
    return {"cid": cid, "owner": owner, "head": head, "dept": dept, "worker": worker, "hr": hr}


API = "/api/v1/payroll"


def _ok(resp, status: int = 200) -> Any:
    assert resp.status_code == status, resp.text
    return resp.json()


def _approved_run(db: Session, ctx: TenantContext) -> PayrollRun:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    hr = db.query(User).filter_by(company_id=ctx.company_id, role=UserRole.hr_admin).first()
    assert hr is not None
    run = PayrollRun(
        company_id=ctx.company_id,
        run_by=hr.id,
        year=2026,
        month=11,
        status=PayrollRunStatus.approved,
        idempotency_key=f"p23-{uuid.uuid4()}",
    )
    db.add(run)
    db.commit()
    return run


# ------------------------------------------------------------------------------ Y1


def test_Y1_unlock_policy_is_a_setting(client: TestClient, db: Session, company_a: TenantContext):
    h = company_a.hr_headers
    run = _approved_run(db, company_a)
    url = f"{API}/runs/{run.id}/unlock"
    set_company_setting(db, company_a.company_id, payroll__unlock_window="never")
    assert client.post(url, json={"reason": "fix"}, headers=h).status_code == 409
    # S68: a second person means nothing while reopening is never allowed.
    off = client.put(f"{BASE}/payroll.unlock_requires_approval", json={"value": True}, headers=h)
    assert off.status_code == 422
    _ok(client.put(f"{BASE}/payroll.unlock_window", json={"value": "until_paid"}, headers=h))
    _ok(client.put(f"{BASE}/payroll.unlock_requires_approval", json={"value": True}, headers=h))
    waits = client.post(url, json={"reason": "fix"}, headers=h)
    assert waits.status_code == 202, waits.text
    assert waits.json()["status"] == "pending"


# ------------------------------------------------------------------------------ Y2 / Y3


def _employee_id(client: TestClient, ctx: TenantContext) -> uuid.UUID:
    body = {
        "first_name": "Lalit",
        "last_name": f"P{uuid.uuid4().hex[:5]}",
        "email": f"p23pay.{uuid.uuid4().hex[:8]}@example.com",
        "employment_type": "full_time",
        "hire_date": "2026-01-01",
    }
    return uuid.UUID(
        _ok(client.post("/api/v1/employees", json=body, headers=ctx.hr_headers), 201)["id"]
    )


def test_Y2_recovery_plans_respect_the_limit(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = _employee_id(client, company_a)
    svc = PayrunStepsService(db)
    cid = company_a.company_id
    assert svc.create_recovery(cid, emp, "loan", "L1", Decimal("6000"), 24).instalment_count == 24
    set_company_setting(db, cid, payroll__recovery_max_instalments="6")
    with pytest.raises(ValidationError):
        svc.create_recovery(cid, emp, "loan", "L2", Decimal("6000"), 7)
    assert svc.create_recovery(cid, emp, "loan", "L3", Decimal("6000"), 6).instalment_count == 6
    # A custom limit, checked the same way (S66).
    set_company_setting(db, cid, payroll__recovery_max_instalments="9")
    with pytest.raises(ValidationError):
        svc.create_recovery(cid, emp, "loan", "L4", Decimal("6000"), 10)
    bad = client.put(
        f"{BASE}/payroll.recovery_max_instalments",
        json={"value": "61"},
        headers=company_a.hr_headers,
    )
    assert bad.status_code == 422


def test_Y3_bonus_remainder_follows_the_company_default(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp = _employee_id(client, company_a)
    cid = company_a.company_id
    svc = PayrunStepsService(db)

    def partly_paid() -> PayrollBonus:
        bonus = svc.create_bonus(cid, emp, utcnow_date(), "Festival", Decimal("10000.00"))
        return svc.apply_bonus_action(
            cid, bonus.id, "partially_paid", partial_amount=Decimal("4000.00")
        )

    assert partly_paid().status == "paid"  # default: the rest is not paid
    set_company_setting(db, cid, payroll__bonus_remainder_default="carry_forward")
    carried = partly_paid()
    assert carried.status == "carried_forward"
    assert carried.carried_forward_amount == Decimal("6000.00")


def utcnow_date():
    from app.core.time import utcnow

    return utcnow().date()


# ------------------------------------------------------------------------------ Y4


def test_Y4_a_pay_setting_never_reaches_a_finalized_period(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    year, month = _month_back()
    a, _ = _two(client, db, company_a, year, month)
    run = _post_run(client, h, year, month)
    assert run.status_code == 202, run.text
    run_id = run.json()["id"]
    before = {k: v["net_salary"] for k, v in _items(client, company_a, run_id).items()}
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = db.get(PayrollRun, uuid.UUID(run_id))
    assert row is not None
    row.status = PayrollRunStatus.approved
    db.commit()

    impact = _ok(client.get(f"{BASE}/payroll.min_net_pay_floor/impact", headers=h))
    assert impact["affects_pay"] is True
    assert impact["finalized_through"] is not None
    _ok(client.put(f"{BASE}/payroll.min_net_pay_floor", json={"value": "99999.00"}, headers=h))
    _ok(client.put(f"{BASE}/payroll.working_days_basis", json={"value": "fixed_30"}, headers=h))

    again = _post_run(client, h, year, month)
    assert again.status_code == 409, again.text
    after = {k: v["net_salary"] for k, v in _items(client, company_a, run_id).items()}
    assert after == before


def test_Y4_pay_settings_wait_for_a_run_being_calculated(
    client: TestClient, db: Session, company_a: TenantContext
):
    """S13: a run half-computed under one rule and half under another is wrong pay, so
    the new pay settings cannot move while a run is processing; the others can."""
    h = company_a.hr_headers
    year, month = _month_back()
    _two(client, db, company_a, year, month)
    run = _post_run(client, h, year, month)
    assert run.status_code == 202, run.text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = db.get(PayrollRun, uuid.UUID(run.json()["id"]))
    assert row is not None
    row.status = PayrollRunStatus.processing
    db.commit()
    for key, value in (
        ("payroll.min_net_pay_floor", "500.00"),
        ("payroll.bonus_remainder_default", "carry_forward"),
    ):
        resp = client.put(f"{BASE}/{key}", json={"value": value}, headers=h)
        assert resp.status_code == 409, (key, resp.text)
    _ok(client.put(f"{BASE}/payroll.unlock_window", json={"value": "always"}, headers=h))


# ------------------------------------------------------------------------------ A1


def _value(purchase: str | None, current: str | None) -> AssetValuation:
    return AssetValuation(
        purchase_amount=Decimal(purchase) if purchase else None,
        current_value=Decimal(current) if current else None,
        depreciation_rate_percent=None,
        rate_set=False,
        months_elapsed=None,
    )


@pytest.mark.parametrize(
    ("basis", "percent", "expected"),
    [
        ("current_value", "100", "30000.00"),
        ("current_value", "50", "15000.00"),
        ("purchase_cost", "100", "50000.00"),
        ("purchase_cost", "25", "12500.00"),
        ("none", "100", "0.00"),
        ("current_value", "33", "9900.00"),
    ],
)
def test_A1_proposed_recovery(basis: str, percent: str, expected: str):
    assert proposed_recovery(basis, percent, _value("50000.00", "30000.00")) == Decimal(expected)


def test_A1_rounding_and_missing_values():
    assert proposed_recovery("current_value", "33", _value("1.00", "0.05")) == Decimal("0.02")
    assert proposed_recovery("purchase_cost", "100", _value(None, None)) == Decimal("0.00")


# ------------------------------------------------------------------------------ A2 / A3


def test_A2_the_proposal_follows_the_company_rule(client: TestClient, db: Session, world: dict):
    set_company_setting(
        db, world["cid"], assets__recovery_basis="purchase_cost", assets__recovery_percent="50"
    )
    _, ret = _damaged_return(client, world, "50000.00")
    assert Decimal(ret["damage"]["proposed_recovery"]) == Decimal("25000.00")
    set_company_setting(db, world["cid"], assets__recovery_basis="none")
    _, ret = _damaged_return(client, world, "50000.00")
    assert Decimal(ret["damage"]["proposed_recovery"]) == Decimal("0.00")


def test_A3_instalments_make_a_payroll_recovery_plan(client: TestClient, db: Session, world: dict):
    set_company_setting(db, world["cid"], assets__salary_recovery_instalments="3")
    _, ret = _damaged_return(client, world)
    damage_id = ret["damage"]["id"]
    _ok(
        client.post(
            f"{A}/damages/{damage_id}/charge",
            json={"recovery_mode": "salary_deduction"},
            headers=world["owner"].h,
        )
    )
    bind_tenant_to_session(db, company_id=world["cid"], is_platform_admin=False)
    plan = (
        db.query(PayrollDeductionRecovery)
        .filter_by(origin_type="asset_damage", origin_id=damage_id)
        .one()
    )
    assert plan.instalment_count == 3
    assert plan.total_amount == Decimal("30000.00")
    assert plan.instalment_amount == Decimal("10000.00")
    assert plan.employee_id == world["worker"].emp.id


def test_A3_one_instalment_keeps_the_single_deduction(client: TestClient, db: Session, world: dict):
    _, ret = _damaged_return(client, world)
    damage_id = ret["damage"]["id"]
    _ok(
        client.post(
            f"{A}/damages/{damage_id}/charge",
            json={"recovery_mode": "salary_deduction"},
            headers=world["owner"].h,
        )
    )
    bind_tenant_to_session(db, company_id=world["cid"], is_platform_admin=False)
    assert db.query(PayrollDeductionRecovery).filter_by(origin_id=damage_id).count() == 0


# ------------------------------------------------------------------------------ A4


def test_A4_photos_can_be_required(client: TestClient, db: Session, world: dict):
    cat = _category(client, world["owner"].h)
    asset = _asset(client, world["owner"].h, cat, "1000.00", _two_years_ago())
    assignment = _issue(client, world["owner"].h, asset, world["worker"].emp)
    set_company_setting(db, world["cid"], assets__return_photos="required")
    url = f"{A}/assignments/{assignment['id']}/submit-return"
    data = {"head_id": str(world["head"].emp.id)}
    bare = client.post(url, data=data, headers=world["worker"].h)
    assert bare.status_code == 422, bare.text
    with_photo = client.post(
        url,
        data=data,
        files=[("photos", ("p.png", io.BytesIO(PNG), "image/png"))],
        headers=world["worker"].h,
    )
    assert with_photo.status_code == 201, with_photo.text
