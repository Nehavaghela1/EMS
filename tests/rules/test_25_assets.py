# ruff: noqa: F811
"""Package 25 phase 1, finding 9: asset figures that reach final pay.

A1  A category's useful life is used: straight line to nothing over that many months.
A2  The API values an asset by its category's useful life, and the damage recovery
    proposed from the current value follows it.
A3  A category takes a yearly rate or a useful life, not both (422): one idea, one place.
A4  The F&F asset-recovery override changes the full-and-final statement.
A5  The statement carries its own totals, so no screen adds money up.
"""

from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.hr.asset_lifecycle import valuation
from app.modules.hr.models import ResignationStatus
from tests.rules.test_pkg06_assets import (  # noqa: F401
    PNG,
    A,
    _asset,
    _damaged_return,
    _issue,
    _submit,
    _two_years_ago,
    world,
)


def test_A1_useful_life_is_straight_line_to_nothing():
    bought = date(2024, 3, 15)
    half = valuation(Decimal("48000.00"), bought, None, date(2025, 3, 15), useful_life_months=24)
    assert half.current_value == Decimal("24000.00")
    assert half.rate_set is True
    third = valuation(Decimal("100.00"), bought, None, date(2024, 7, 15), useful_life_months=12)
    assert third.current_value == Decimal("66.67")  # 100 x 8/12, half up
    gone = valuation(Decimal("48000.00"), bought, None, date(2027, 3, 15), useful_life_months=24)
    assert gone.current_value == Decimal("0.00")
    untouched = valuation(Decimal("48000.00"), bought, None, date(2027, 3, 15))
    assert untouched.current_value == Decimal("48000.00")


def _life_category(client: TestClient, h: dict, months: int) -> dict:
    import uuid

    r = client.post(
        f"{A}/categories",
        json={
            "name": f"Phones {uuid.uuid4().hex[:4]}",
            "code": f"PH{uuid.uuid4().hex[:4]}",
            "useful_life_months": months,
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_A2_the_api_values_by_useful_life(client: TestClient, world: dict):
    cat = _life_category(client, world["owner"].h, 48)
    asset = _asset(client, world["owner"].h, cat, "50000.00", _two_years_ago())
    assert Decimal(asset["valuation"]["current_value"]) == Decimal("25000.00")


def test_A3_rate_and_useful_life_together_are_refused(client: TestClient, world: dict):
    r = client.post(
        f"{A}/categories",
        json={
            "name": "Both",
            "code": "BOTH1",
            "depreciation_rate_percent": "20.00",
            "useful_life_months": 36,
        },
        headers=world["owner"].h,
    )
    assert r.status_code == 422, r.text


def _leaver(db: Session, w: dict) -> None:
    w["worker"].emp.resignation_status = ResignationStatus.approved
    w["worker"].emp.resignation_date = utcnow().date()
    w["worker"].emp.last_working_date = utcnow().date() + timedelta(days=20)
    db.commit()


def test_A4_fnf_override_changes_the_statement(client: TestClient, db: Session, world: dict):
    w = world
    _leaver(db, w)
    _, ret = _damaged_return(client, w)
    charge = f"{A}/damages/{ret['damage']['id']}/charge"
    client.post(charge, json={"recovery_mode": "fnf"}, headers=w["owner"].h).raise_for_status()
    fnf_url = f"/api/v1/employees/{w['worker'].emp.id}/fnf"
    before = client.get(fnf_url, headers=w["owner"].h).json()
    assert Decimal(str(before["asset_deductions"])) == Decimal("30000.00")
    rows = client.get(f"{A}/employees/{w['worker'].emp.id}", headers=w["owner"].h).json()
    assignment = next(r for r in rows if Decimal(r["effective_recovery_amount"]) > 0)
    r = client.post(
        f"{A}/assignments/{assignment['id']}/fnf-override",
        json={"recovery_amount": "1200.555", "reason": "Repaired cheaply"},
        headers=w["owner"].h,
    )
    assert r.status_code == 200, r.text
    after = client.get(fnf_url, headers=w["owner"].h).json()
    assert Decimal(str(after["asset_deductions"])) == Decimal("1200.56")  # half up


def test_A5_statement_totals_come_from_the_server(client: TestClient, db: Session, world: dict):
    w = world
    _leaver(db, w)
    fnf = client.get(f"/api/v1/employees/{w['worker'].emp.id}/fnf", headers=w["owner"].h).json()
    d = {
        k: Decimal(str(v))
        for k, v in fnf.items()
        if isinstance(v, (int, float, str))
        and k
        in (
            "total_deductions",
            "notice_recovery_amount",
            "asset_deductions",
            "total_additions",
            "total_settlement_amount",
        )
    }
    assert d["total_deductions"] == d["notice_recovery_amount"] + d["asset_deductions"]
    assert d["total_settlement_amount"] == d["total_additions"] - d["total_deductions"]


def test_A6_damage_recovery_follows_useful_life(client: TestClient, world: dict):
    """The recovery proposed for a damaged item is worked out from its current value, so a
    48-month life halves it after two years (the rate-based case proposes 30,000)."""
    import io

    w = world
    cat = _life_category(client, w["owner"].h, 48)
    asset = _asset(client, w["owner"].h, cat, "50000.00", _two_years_ago())
    ret = _submit(client, w, _issue(client, w["owner"].h, asset, w["worker"].emp))
    resp = client.post(
        f"{A}/returns/{ret['id']}/respond",
        data={"decision": "approve", "defect_level": "major", "damage_detail": "Cracked"},
        files=[("damage_photos", ("d.png", io.BytesIO(PNG), "image/png"))],
        headers=w["head"].h,
    )
    assert resp.status_code == 200, resp.text
    assert Decimal(resp.json()["damage"]["proposed_recovery"]) == Decimal("25000.00")
