# ruff: noqa: F811  (every test takes the imported `world` fixture)
"""Package 9 Part A (P49): the payroll outcome of a finalized run.

O1  Payables are the run's payment lines: bank transfer = the lines in the payment file;
    people left out (no bank, on hold, net pay 0) are counted apart.
O2  One block per configured statutory component (never a fixed list); each block's total
    is employee + employer + other charges; income tax is its own block.
O3  A run not yet finalized has no outcome (409); another company's run is 404.
"""

from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import TenantContext
from tests.rules.test_5_8_bank_accounts import (  # noqa: F401  (fixtures)
    _approved,
    _pending_run,
    _seed_rates,
    world,
)

RUNS = "/api/v1/payroll/runs"


def _outcome(client: TestClient, w: dict[str, Any], run_id: str):
    return client.get(f"{RUNS}/{run_id}/outcome", headers=w["hr1"])


def test_O1_O2_payables_and_configured_blocks(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    res = _outcome(client, world, run["id"])
    assert res.status_code == 200, res.text
    body = res.json()
    detail = client.get(f"{RUNS}/{run['id']}", headers=world["hr1"]).json()
    net = {i["employee_id"]: Decimal(str(i["net_salary"])) for i in detail["items"]}
    banked = net[world["emp"]["id"]] + net[world["emp2"]["id"]]
    pay = body["payables"]
    assert Decimal(pay["bank_transfer"]) == banked.quantize(Decimal("0.01"))
    assert pay["bank_transfer_employees"] == 2
    assert pay["left_out_employees"] == 1  # the manager has no bank account
    assert Decimal(pay["left_out_amount"]) == net[world["manager"]["id"]].quantize(Decimal("0.01"))
    assert Decimal(pay["total"]) == Decimal(pay["bank_transfer"])

    steps = client.get(f"{RUNS}/{run['id']}/steps", headers=world["hr1"]).json()
    configured = [c for c in steps["statutory_components"] if c != "TDS"]
    blocks = body["contributions"]
    assert [b["component"] for b in blocks] == configured
    for b in blocks:
        assert Decimal(b["total"]) == (
            Decimal(b["employee_share"])
            + Decimal(b["employer_share"])
            + Decimal(b["other_charges"])
        )
    # The blocks agree with the pay items, line by line.
    for b in blocks:
        ee = er = Decimal("0")
        for item in detail["items"]:
            for ln in item.get("deductions") or item.get("deductions_json") or []:
                if str(ln["code"]) == b["component"] or str(ln["code"]) == f"{b['component']}_EE":
                    ee += Decimal(str(ln["amount"]))
            for ln in (
                item.get("employer_contributions") or item.get("employer_contributions_json") or []
            ):
                if str(ln["code"]) == f"{b['component']}_ER":
                    er += Decimal(str(ln["amount"]))
        assert Decimal(b["employee_share"]) == ee.quantize(Decimal("0.01")), b
        assert Decimal(b["employer_share"]) == er.quantize(Decimal("0.01")), b


def test_O3_not_finalized_is_409_and_another_company_is_404(
    client: TestClient, db: Session, world: dict[str, Any], company_b: TenantContext
) -> None:
    run = _pending_run(client, db, world)
    assert _outcome(client, world, run["id"]).status_code == 409
    other = client.get(f"{RUNS}/{run['id']}/outcome", headers=company_b.hr_headers)
    assert other.status_code == 404


def test_O4_view_summary_rows_add_up_to_the_block(
    client: TestClient, db: Session, world: dict[str, Any], company_b: TenantContext
) -> None:
    """ "View Summary" lists the people behind one block; their rows add up to it exactly.
    A component the company has not configured is 404, as is another company's run."""
    run = _approved(client, db, world)
    blocks = _outcome(client, world, run["id"]).json()["contributions"]
    assert blocks
    for b in blocks:
        res = client.get(f"{RUNS}/{run['id']}/outcome/{b['component']}", headers=world["hr1"])
        assert res.status_code == 200, res.text
        body = res.json()
        for key in ("employee_share", "employer_share", "other_charges", "total"):
            assert Decimal(body[key]) == Decimal(b[key]), (b["component"], key)
            assert sum((Decimal(r[key]) for r in body["rows"]), Decimal("0")) == Decimal(body[key])
        assert len(body["rows"]) == b["employees"]
        for r in body["rows"]:
            assert Decimal(r["total"]) == (
                Decimal(r["employee_share"])
                + Decimal(r["employer_share"])
                + Decimal(r["other_charges"])
            )
    assert client.get(f"{RUNS}/{run['id']}/outcome/NOPE", headers=world["hr1"]).status_code == 404
    first = blocks[0]["component"]
    other = client.get(f"{RUNS}/{run['id']}/outcome/{first}", headers=company_b.hr_headers)
    assert other.status_code == 404
