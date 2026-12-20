# ruff: noqa: F811  (every test takes the imported `world` fixture)
"""Package 9 Part F (L35-L44): the employee's own payroll under My Space.

F1  A finalized month whose payslip is not released shows as "not yet released".
F2  My pay explained: my payslip's own lines and figures; another person's payslip, or a
    held one, is 404. The first payslip says there is nothing to compare.
F3  My salary structure: my own package only, each line with a plain note.
F4  My loans and advances: total, instalment, recovered, outstanding, and the payslip
    each instalment came off; the instalments add up to what was recovered.
F6  Nothing here changes anything: every route is GET only.
"""

from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from tests.rules.test_5_8_bank_accounts import (  # noqa: F401  (fixtures)
    _approved,
    _seed_rates,
    world,
)

RUNS = "/api/v1/payroll/runs"
CONFIG = "/api/v1/payroll/statutory-config"
ME = "/api/v1/payroll/payslips/me"


def _my_item(client: TestClient, w: dict[str, Any], who: str, run_id: str) -> dict[str, Any]:
    items = client.get(ME, headers=w[who]["h"]).json()["items"]
    return next(i for i in items if str(i["payroll_run_id"]) == run_id)


def test_F1_unreleased_month_is_named_not_missing(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    assert (
        client.put(CONFIG, json={"payslip_release": "manual"}, headers=world["hr1"]).status_code
        == 200
    )
    run = _approved(client, db, world)
    res = client.get(f"{ME}/unreleased", headers=world["emp"]["h"])
    assert res.status_code == 200, res.text
    assert res.json() == [{"year": world["year"], "month": world["month"]}]
    released = client.post(
        f"{RUNS}/{run['id']}/payslips/release",
        json={"employee_ids": [world["emp"]["id"]]},
        headers=world["hr1"],
    )
    assert released.status_code == 200
    assert client.get(f"{ME}/unreleased", headers=world["emp"]["h"]).json() == []


def test_F2_my_pay_explained_is_mine_only(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    mine = _my_item(client, world, "emp", run["id"])
    res = client.get(f"{ME}/{mine['id']}/explain", headers=world["emp"]["h"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert Decimal(body["net"]) == Decimal(str(mine["net_salary"]))
    assert Decimal(body["gross"]) == Decimal(str(mine["gross_salary"]))
    assert body["previous_net"] is None and body["net_change"] is None
    assert body["reasons"] == ["This is your first payslip here, so there is nothing to compare."]
    earned = {ln["name"]: Decimal(ln["current_amount"]) for ln in body["lines"]}
    for ln in mine.get("earnings") or mine.get("earnings_json") or []:
        assert earned[ln["name"]] == Decimal(str(ln["amount"]))

    theirs = _my_item(client, world, "emp2", run["id"])
    other = client.get(f"{ME}/{theirs['id']}/explain", headers=world["emp"]["h"])
    assert other.status_code == 404

    client.post(
        f"{RUNS}/{run['id']}/payslips/hold",
        json={"employee_ids": [world["emp"]["id"]]},
        headers=world["hr1"],
    )
    held = client.get(f"{ME}/{mine['id']}/explain", headers=world["emp"]["h"])
    assert held.status_code == 404


def test_F3_my_salary_structure(client: TestClient, db: Session, world: dict[str, Any]) -> None:
    _approved(client, db, world)
    res = client.get(f"{ME}/structure", headers=world["emp"]["h"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert Decimal(body["annual_ctc"]) > 0
    assert body["lines"]
    for ln in body["lines"]:
        assert ln["note"]
        if ln["annual_amount"] is not None:
            assert Decimal(ln["monthly_amount"]) == (Decimal(ln["annual_amount"]) / 12).quantize(
                Decimal("0.01")
            )
    earn = [Decimal(ln["annual_amount"]) for ln in body["lines"] if ln["type"] == "earning"]
    assert sum(earn, Decimal("0")) <= Decimal(body["annual_ctc"])


def test_F4_my_recoveries(client: TestClient, db: Session, world: dict[str, Any]) -> None:
    made = client.post(
        "/api/v1/payroll/recoveries",
        json={
            "employee_id": world["emp"]["id"],
            "origin_type": "loan",
            "origin_id": "L-1",
            "total_amount": "6000.00",
            "instalment_count": 3,
        },
        headers=world["hr1"],
    )
    assert made.status_code == 201, made.text
    _approved(client, db, world)
    res = client.get(f"{ME}/recoveries", headers=world["emp"]["h"])
    assert res.status_code == 200, res.text
    [rec] = res.json()
    assert rec["kind"] == "loan"
    assert Decimal(rec["total_amount"]) == Decimal("6000.00")
    assert Decimal(rec["instalment_amount"]) == Decimal("2000.00")
    assert Decimal(rec["outstanding"]) == Decimal(rec["total_amount"]) - Decimal(
        rec["recovered_to_date"]
    )
    assert len(rec["instalments"]) == 1, rec  # the run took one instalment
    taken = sum((Decimal(i["amount"]) for i in rec["instalments"]), Decimal("0"))
    assert taken > 0
    assert taken == Decimal(rec["recovered_to_date"])
    for i in rec["instalments"]:
        assert (i["year"], i["month"]) == (world["year"], world["month"])
    # Somebody else sees none of it.
    assert client.get(f"{ME}/recoveries", headers=world["emp2"]["h"]).json() == []


def test_F6_own_payroll_routes_are_read_only() -> None:
    own = ("/unreleased", "/structure", "/recoveries", "/explain")
    for route in app.routes:
        path = getattr(route, "path", "")
        if path.startswith("/api/v1/payroll/payslips/me") and path.endswith(own):
            assert getattr(route, "methods", set()) <= {"GET", "HEAD"}, path
