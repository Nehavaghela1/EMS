# ruff: noqa: F811  (every test takes the imported `world` fixture)
"""Package 9 Part C (P53): releasing and holding back a finalized run's payslips.

P1  Default ("on_finalize", the behaviour before this package): a finalized payslip is on the
    employee's My Payslips; Hold Back hides it (list and PDF); Release shows it again.
P2  "manual": nothing is visible until released; release is per employee.
P3  Releasing closes the unlock window under until_paid (409), same as Mark as Paid.
P4  Delivery channels: only email is set up; SMS and WhatsApp are not offered and refused.
    Email skips a relieved employee and a held payslip, and marks Email Sent.
P5  The list shows Released / Email Sent; filters by search; another company 404; not
    finalized 409; generate gives a zip of PDFs; release and hold are audited.
"""

import io
import uuid
import zipfile
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_5_8_bank_accounts import (  # noqa: F401  (fixtures)
    _approved,
    _code,
    _pending_run,
    _seed_rates,
    world,
)

RUNS = "/api/v1/payroll/runs"
CONFIG = "/api/v1/payroll/statutory-config"
MINE = "/api/v1/payroll/payslips/me"


def _mine(client: TestClient, w: dict[str, Any], run_id: str) -> list[dict[str, Any]]:
    res = client.get(MINE, headers=w["emp"]["h"])
    assert res.status_code == 200, res.text
    return [i for i in res.json()["items"] if str(i["payroll_run_id"]) == run_id]


def _act(client: TestClient, w: dict[str, Any], run_id: str, action: str, *who: str):
    return client.post(
        f"{RUNS}/{run_id}/payslips/{action}",
        json={"employee_ids": [w[k]["id"] for k in who]},
        headers=w["hr1"],
    )


def test_P1_on_finalize_default_hold_hides_release_shows(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    mine = _mine(client, world, run["id"])
    assert len(mine) == 1
    item_id = mine[0]["id"]
    pdf = f"{MINE}/{item_id}/pdf"
    assert client.get(pdf, headers=world["emp"]["h"]).status_code == 200

    held = _act(client, world, run["id"], "hold", "emp")
    assert held.status_code == 200, held.text
    assert held.json() == {"updated": 1}
    assert _mine(client, world, run["id"]) == []
    assert client.get(pdf, headers=world["emp"]["h"]).status_code == 404

    shown = _act(client, world, run["id"], "release", "emp")
    assert shown.status_code == 200, shown.text
    assert len(_mine(client, world, run["id"])) == 1
    assert client.get(pdf, headers=world["emp"]["h"]).status_code == 200

    actions = db.scalars(
        select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(run["id"]))
    ).all()
    assert "PAYSLIPS_HELD_BACK" in actions and "PAYSLIPS_RELEASED" in actions


def test_P2_manual_release_shows_only_released(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    res = client.put(CONFIG, json={"payslip_release": "manual"}, headers=world["hr1"])
    assert res.status_code == 200, res.text
    assert res.json()["payslip_release"] == "manual"
    run = _approved(client, db, world)
    assert _mine(client, world, run["id"]) == []
    rows = client.get(f"{RUNS}/{run['id']}/payslips", headers=world["hr1"]).json()
    assert {r["released"] for r in rows} == {False}

    assert _act(client, world, run["id"], "release", "emp2").status_code == 200
    assert _mine(client, world, run["id"]) == []  # someone else's release shows nothing here
    assert _act(client, world, run["id"], "release", "emp").status_code == 200
    assert len(_mine(client, world, run["id"])) == 1

    bad = client.put(CONFIG, json={"payslip_release": "sometimes"}, headers=world["hr1"])
    assert bad.status_code == 422


def test_P3_hold_back_alone_leaves_the_window_open(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    assert _act(client, world, run["id"], "hold", "emp").status_code == 200
    # Holding back alone does not close the window.
    ok = client.post(f"{RUNS}/{run['id']}/unlock", json={"reason": "Fix LOP"}, headers=world["hr1"])
    assert ok.status_code == 200, ok.text


def test_P3_release_closes_the_unlock_window_after_release(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    assert _act(client, world, run["id"], "release", "emp").status_code == 200
    refused = client.post(
        f"{RUNS}/{run['id']}/unlock", json={"reason": "Fix LOP"}, headers=world["hr1"]
    )
    assert refused.status_code == 409, refused.text
    assert "payslips have been released" in refused.text


def test_P4_channels_and_email_delivery(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    channels = client.get(f"{RUNS}/{run['id']}/payslips/channels", headers=world["hr1"])
    assert channels.status_code == 200, channels.text
    assert [c["key"] for c in channels.json()] == ["email"]
    for key in ("sms", "whatsapp"):
        no = client.post(
            f"{RUNS}/{run['id']}/payslips/deliver",
            json={"channel": key, "employee_ids": [world["emp"]["id"]]},
            headers=world["hr1"],
        )
        assert no.status_code == 409, (key, no.text)

    assert _act(client, world, run["id"], "hold", "emp2").status_code == 200
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    db.execute(
        update(Employee)
        .where(Employee.id == uuid.UUID(world["manager"]["id"]))
        .values(is_active=False)
    )
    db.commit()

    sent = client.post(
        f"{RUNS}/{run['id']}/payslips/deliver",
        json={
            "channel": "email",
            "employee_ids": [world[k]["id"] for k in ("emp", "emp2", "manager")],
        },
        headers=world["hr1"],
    )
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["sent"] == 1
    reasons = {s["employee_id"]: s["reason"] for s in body["skipped"]}
    assert reasons[world["emp2"]["id"]] == "Payslip is held back"
    assert reasons[world["manager"]["id"]] == "Relieved employees do not receive payslips"

    rows = client.get(f"{RUNS}/{run['id']}/payslips", headers=world["hr1"]).json()
    by = {r["employee_id"]: r for r in rows}
    assert by[world["emp"]["id"]]["email_sent"] is True
    assert by[world["emp2"]["id"]]["email_sent"] is False
    assert by[world["emp2"]["id"]]["released"] is False
    assert by[world["emp2"]["id"]]["held"] is True
    assert by[world["manager"]["id"]]["active"] is False


def test_P5_list_search_generate_and_scope(
    client: TestClient, db: Session, world: dict[str, Any], company_b: TenantContext
) -> None:
    run = _approved(client, db, world)
    code = _code(client, world, "emp")
    rows = client.get(
        f"{RUNS}/{run['id']}/payslips", params={"search": code}, headers=world["hr1"]
    ).json()
    assert [r["employee_code"] for r in rows] == [code]
    assert rows[0]["released"] is True and rows[0]["email_sent"] is False

    z = _act(client, world, run["id"], "generate", "emp", "emp2")
    assert z.status_code == 200, z.text
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert len(names) == 2 and all(n.endswith(".pdf") for n in names)

    stranger = str(uuid.uuid4())
    bad = client.post(
        f"{RUNS}/{run['id']}/payslips/release",
        json={"employee_ids": [stranger]},
        headers=world["hr1"],
    )
    assert bad.status_code == 404

    other = client.get(f"{RUNS}/{run['id']}/payslips", headers=company_b.hr_headers)
    assert other.status_code == 404
    other_rel = client.post(
        f"{RUNS}/{run['id']}/payslips/release",
        json={"employee_ids": [world["emp"]["id"]]},
        headers=company_b.hr_headers,
    )
    assert other_rel.status_code == 404


def test_P5_not_finalized_is_409(client: TestClient, db: Session, world: dict[str, Any]) -> None:
    pending = _pending_run(client, db, world)
    assert client.get(f"{RUNS}/{pending['id']}/payslips", headers=world["hr1"]).status_code == 409
    assert _act(client, world, pending["id"], "release", "emp").status_code == 409
