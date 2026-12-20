# ruff: noqa: F811  (every test takes the imported `world` fixture)
"""Package 9 Part B (P50-P52): payment batches.

B1  "Pay all at once" puts every pending payable line in one batch; its total is the exact
    sum of those lines. Nothing pending afterwards: a second all-batch is refused (409).
B2  A batch of chosen employees holds only them; a held line or one already in a batch
    cannot be added (409); an unknown employee is 404.
B3  Marking a batch paid is final and closes the unlock window under `until_paid`:
    unlock works while the batch is unpaid, and after it is paid returns 409 naming it.
B4  A paid batch cannot be paid again, deleted or changed (409); deleting an unpaid batch
    frees its lines.
B5  No company payout account: no batch (409).
B6  Statements per destination bank, as Excel and PDF; never a full account number.
B7  Another company's run or batch is 404.
"""

import io
import zipfile
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import TenantContext
from tests.rules.test_5_8_bank_accounts import (  # noqa: F401  (fixtures)
    ACCOUNT,
    CONFIG,
    _approved,
    _seed_rates,
    world,
)

RUNS = "/api/v1/payroll/runs"
PAYOUT = {
    "payout_bank_name": "HDFC Bank",
    "payout_account_number": "555566667777",
    "payout_ifsc_code": "HDFC0001234",
    "payout_enabled": True,
}


def _payout(client: TestClient, w: dict[str, Any]) -> None:
    res = client.put(CONFIG, json=PAYOUT, headers=w["hr1"])
    assert res.status_code == 200, res.text


def _batches(run_id: str) -> str:
    return f"{RUNS}/{run_id}/batches"


def _payable(client: TestClient, w: dict[str, Any], run_id: str) -> dict[str, Decimal]:
    """Net pay of the two employees with a bank account (the manager has none)."""
    res = client.get(f"{RUNS}/{run_id}", headers=w["hr1"])
    assert res.status_code == 200, res.text
    wanted = {w["emp"]["id"], w["emp2"]["id"]}
    return {
        i["employee_id"]: Decimal(str(i["net_salary"])).quantize(Decimal("0.01"))
        for i in res.json()["items"]
        if i["employee_id"] in wanted
    }


def _ready(client: TestClient, db: Session, w: dict[str, Any]) -> dict[str, Any]:
    run = _approved(client, db, w)
    _payout(client, w)
    return run


def test_B1_pay_all_at_once(client: TestClient, db: Session, world: dict[str, Any]) -> None:
    run = _ready(client, db, world)
    payable = _payable(client, world, run["id"])
    assert len(payable) == 2

    summary = client.get(f"{_batches(run['id'])}/pending", headers=world["hr1"])
    assert summary.status_code == 200, summary.text
    assert Decimal(summary.json()["amount"]) == sum(payable.values())
    assert summary.json()["employees"] == 2
    assert {ln["employee_id"] for ln in summary.json()["lines"]} == set(payable)
    assert {ln["employee_id"]: Decimal(ln["amount"]) for ln in summary.json()["lines"]} == payable

    res = client.post(_batches(run["id"]), json={"name": "All of December"}, headers=world["hr1"])
    assert res.status_code == 201, res.text
    batch = res.json()
    assert Decimal(batch["total_amount"]) == sum(payable.values())
    assert batch["employee_count"] == 2
    assert batch["status"] == "not_paid"
    assert batch["account_last4"] == "7777"
    assert batch["account_bank_name"] == "HDFC Bank"
    assert batch["account_ifsc"] == "HDFC0001234"
    assert "555566667777" not in res.text

    left = client.get(f"{_batches(run['id'])}/pending", headers=world["hr1"]).json()
    assert left["employees"] == 0 and Decimal(left["amount"]) == 0
    again = client.post(_batches(run["id"]), json={"name": "Again"}, headers=world["hr1"])
    assert again.status_code == 409, again.text


def test_B2_a_batch_of_chosen_people(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _ready(client, db, world)
    payable = _payable(client, world, run["id"])
    emp = world["emp"]["id"]
    first = client.post(
        _batches(run["id"]),
        json={"name": "First half", "employee_ids": [emp]},
        headers=world["hr1"],
    )
    assert first.status_code == 201, first.text
    assert Decimal(first.json()["total_amount"]) == payable[emp]
    assert first.json()["employee_count"] == 1

    twice = client.post(
        _batches(run["id"]), json={"name": "Dup", "employee_ids": [emp]}, headers=world["hr1"]
    )
    assert twice.status_code == 409, twice.text
    # The manager has no bank account, so their line is not payable.
    unpayable = client.post(
        _batches(run["id"]),
        json={"name": "No bank", "employee_ids": [world["manager"]["id"]]},
        headers=world["hr1"],
    )
    assert unpayable.status_code == 409, unpayable.text
    unknown = client.post(
        _batches(run["id"]),
        json={"name": "Ghost", "employee_ids": ["00000000-0000-0000-0000-000000000001"]},
        headers=world["hr1"],
    )
    assert unknown.status_code == 404, unknown.text

    listed = client.get(_batches(run["id"]), headers=world["hr1"])
    assert listed.status_code == 200
    assert [b["name"] for b in listed.json()] == ["First half"]
    people = client.get(f"{_batches(run['id'])}/{first.json()['id']}", headers=world["hr1"])
    assert [p["employee_id"] for p in people.json()["employees"]] == [emp]


def test_B3_unlock_works_before_and_is_refused_after_mark_paid(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    run = _ready(client, db, world)
    batch = client.post(_batches(run["id"]), json={"name": "Batch A"}, headers=world["hr1"])
    assert batch.status_code == 201, batch.text
    # Before paying: the window is open.
    ok = client.post(f"{RUNS}/{run['id']}/unlock", json={"reason": "Fix LOP"}, headers=world["hr1"])
    assert ok.status_code == 200, ok.text


def test_B3_mark_paid_closes_the_unlock_window(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    run = _ready(client, db, world)
    emp = world["emp"]["id"]
    batch = client.post(
        _batches(run["id"]),
        json={"name": "Salary batch 1", "employee_ids": [emp]},
        headers=world["hr1"],
    ).json()
    paid = client.post(f"{_batches(run['id'])}/{batch['id']}/mark-paid", headers=world["hr1"])
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "paid"
    assert paid.json()["marked_paid_at"] is not None

    refused = client.post(
        f"{RUNS}/{run['id']}/unlock", json={"reason": "Fix LOP"}, headers=world["hr1"]
    )
    assert refused.status_code == 409, refused.text
    assert "Salary batch 1" in refused.text

    # The batch's employees are paid; the other employee is not yet.
    rows = client.get(f"{RUNS}/{run['id']}/payments", headers=world["hr1"]).json()
    status = {str(r["employee_id"]): r["status"] for r in rows}
    assert status[emp] == "paid"
    assert status[world["emp2"]["id"]] != "paid"


def test_B4_a_paid_batch_is_final_and_an_unpaid_one_can_go(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    run = _ready(client, db, world)
    emp, emp2 = world["emp"]["id"], world["emp2"]["id"]
    a = client.post(
        _batches(run["id"]), json={"name": "A", "employee_ids": [emp]}, headers=world["hr1"]
    ).json()
    b = client.post(
        _batches(run["id"]), json={"name": "B", "employee_ids": [emp2]}, headers=world["hr1"]
    ).json()
    url_a = f"{_batches(run['id'])}/{a['id']}"
    url_b = f"{_batches(run['id'])}/{b['id']}"
    assert client.post(f"{url_a}/mark-paid", headers=world["hr1"]).status_code == 200
    assert client.post(f"{url_a}/mark-paid", headers=world["hr1"]).status_code == 409
    assert client.delete(url_a, headers=world["hr1"]).status_code == 409
    assert client.patch(url_a, json={"name": "Renamed"}, headers=world["hr1"]).status_code == 409

    renamed = client.patch(url_b, json={"name": "B2", "description": "Rest"}, headers=world["hr1"])
    assert renamed.status_code == 200 and renamed.json()["name"] == "B2"
    assert client.delete(url_b, headers=world["hr1"]).status_code == 204
    pending = client.get(f"{_batches(run['id'])}/pending", headers=world["hr1"]).json()
    assert pending["employees"] == 1


def test_B5_no_payout_account_no_batch(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    res = client.post(_batches(run["id"]), json={"name": "X"}, headers=world["hr1"])
    assert res.status_code == 409, res.text
    assert "payout account" in res.text


def test_B6_statements_per_bank_as_excel_and_pdf(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    run = _ready(client, db, world)
    batch = client.post(_batches(run["id"]), json={"name": "S"}, headers=world["hr1"]).json()
    url = f"{_batches(run['id'])}/{batch['id']}"
    detail = client.get(url, headers=world["hr1"]).json()
    banks = detail["instructions"]
    assert sum(Decimal(b["amount"]) for b in banks) == Decimal(batch["total_amount"])
    assert sum(b["employees"] for b in banks) == 2

    xlsx = client.get(f"{url}/statement?format=xlsx", headers=world["hr1"])
    assert xlsx.status_code == 200, xlsx.text
    assert xlsx.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    sheet = zipfile.ZipFile(io.BytesIO(xlsx.content)).read("xl/worksheets/sheet1.xml").decode()
    assert batch["total_amount"] in sheet
    assert ACCOUNT not in sheet and ACCOUNT[:-1] not in sheet

    pdf = client.get(f"{url}/statement?format=pdf", headers=world["hr1"])
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF")
    bad = client.get(f"{url}/statement?format=doc", headers=world["hr1"])
    assert bad.status_code == 422


def test_B7_other_company_gets_404(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
    company_b: TenantContext,
) -> None:
    run = _ready(client, db, world)
    batch = client.post(_batches(run["id"]), json={"name": "Mine"}, headers=world["hr1"]).json()
    other = company_b.hr_headers
    url = f"{_batches(run['id'])}/{batch['id']}"
    assert client.get(_batches(run["id"]), headers=other).status_code == 404
    assert client.post(_batches(run["id"]), json={"name": "X"}, headers=other).status_code == 404
    assert client.get(url, headers=other).status_code == 404
    assert client.post(f"{url}/mark-paid", headers=other).status_code == 404
    assert client.delete(url, headers=other).status_code == 404
    assert client.get(f"{url}/statement?format=pdf", headers=other).status_code == 404


def test_B3_mark_paid_records_who_when_and_the_run_paid(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    """G3: what mark-paid writes, line by line: paid date, who, the run paid once every
    line is paid, the audit row, and a second mark-paid refused with a reason."""
    from sqlalchemy import select, update

    from app.db.rls import bind_tenant_to_session
    from app.modules.payroll.models import PayrollPaymentBatch, StatutoryConfig
    from app.modules.platform.models import AuditLog

    run = _approved(client, db, world, banks=("emp", "emp2", "manager"))
    _payout(client, world)
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    db.execute(
        update(StatutoryConfig)
        .where(StatutoryConfig.company_id == world["ctx"].company_id)
        .values(unlock_window="never")
    )
    db.commit()
    first = client.post(
        _batches(run["id"]),
        json={"name": "One", "employee_ids": [world["emp"]["id"]]},
        headers=world["hr1"],
    ).json()
    paid = client.post(f"{_batches(run['id'])}/{first['id']}/mark-paid", headers=world["hr1"])
    assert paid.status_code == 200, paid.text
    detail = client.get(f"{RUNS}/{run['id']}", headers=world["hr1"]).json()
    assert detail["run"]["status"] != "paid"  # one line still unpaid
    rows = {
        str(r["employee_id"]): r
        for r in client.get(f"{RUNS}/{run['id']}/payments", headers=world["hr1"]).json()
    }
    assert rows[world["emp"]["id"]]["paid_on"] is not None

    again = client.post(f"{_batches(run['id'])}/{first['id']}/mark-paid", headers=world["hr1"])
    assert again.status_code == 409
    assert again.json()["error"]["message"] == "This batch is already marked paid."

    second = client.post(_batches(run["id"]), json={"name": "Two"}, headers=world["hr1"]).json()
    done = client.post(f"{_batches(run['id'])}/{second['id']}/mark-paid", headers=world["hr1"])
    assert done.status_code == 200, done.text
    assert client.get(f"{RUNS}/{run['id']}", headers=world["hr1"]).json()["run"]["status"] == "paid"

    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    batch = db.scalar(select(PayrollPaymentBatch).where(PayrollPaymentBatch.name == "One"))
    assert batch is not None and batch.marked_paid_by is not None
    logs = db.scalars(
        select(AuditLog)
        .where(AuditLog.action == "PAYMENT_BATCH_MARKED_PAID")
        .where(AuditLog.entity_id == batch.id)
    ).all()
    assert len(logs) == 1
    log = logs[0]
    assert log.actor_user_id is not None
    assert log.entity_type == "payroll_payment_batch"
    assert log.company_id == world["ctx"].company_id
    assert log.details == {
        "run_id": run["id"],
        "name": "One",
        "employees": 1,
        "total_amount": first["total_amount"],
        "unlock_window_closed": False,  # the company's window is "never"
    }


def test_B3_until_paid_audit_says_window_closed_and_a_late_hold_blocks_paying(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    """G3: under the default until_paid the audit row says the window closed; a hold put
    on after batching stops Mark as Paid with the employee named."""
    from sqlalchemy import select

    from app.db.rls import bind_tenant_to_session
    from app.modules.platform.models import AuditLog

    run = _ready(client, db, world)
    one = client.post(
        _batches(run["id"]),
        json={"name": "Closes", "employee_ids": [world["emp"]["id"]]},
        headers=world["hr1"],
    ).json()
    two = client.post(_batches(run["id"]), json={"name": "Held"}, headers=world["hr1"]).json()
    hold = client.post(
        "/api/v1/payroll/holds",
        headers=world["hr1"],
        json={
            "employee_id": world["emp2"]["id"],
            "year": world["year"],
            "month": world["month"],
            "reason": "Pending clearance",
        },
    )
    assert hold.status_code == 201, hold.text
    blocked = client.post(f"{_batches(run['id'])}/{two['id']}/mark-paid", headers=world["hr1"])
    assert blocked.status_code == 409, blocked.text
    err = blocked.json()["error"]
    assert err["message"].endswith(
        "'s salary was put on hold after batching; release the hold or delete the batch first."
    )
    assert err["details"] == {"employee_id": world["emp2"]["id"]}

    ok = client.post(f"{_batches(run['id'])}/{one['id']}/mark-paid", headers=world["hr1"])
    assert ok.status_code == 200, ok.text
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    log = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "PAYMENT_BATCH_MARKED_PAID", AuditLog.entity_id == one["id"]
        )
    )
    assert log is not None and log.details["unlock_window_closed"] is True
