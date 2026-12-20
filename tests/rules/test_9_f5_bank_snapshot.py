# ruff: noqa: F811  (every test takes the imported `world` fixture)
"""Package 9 F5: an employee changes their own bank account; a finalized run's payment line
never changes because of it, even when a salary hold is placed or released afterwards.

Before this package, placing or releasing a hold rebuilt the employee's line from their
*current* account, so a later bank change reached an already-written payment file.
"""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.rules.test_5_8_bank_accounts import (  # noqa: F401  (fixtures)
    _approved,
    _file_url,
    _save,
    _seed_rates,
    world,
)

HOLDS = "/api/v1/payroll/holds"


def test_F5_a_hold_after_a_bank_change_keeps_the_written_account(
    client: TestClient,
    db: Session,
    world: dict[str, Any],
) -> None:
    run = _approved(client, db, world)
    before = client.get(_file_url(run["id"]), headers=world["hr1"])
    assert before.status_code == 200, before.text

    _save(client, world, "emp", account_number="999999999999", bank_name="Other Bank")
    hold = client.post(
        HOLDS,
        headers=world["hr1"],
        json={
            "employee_id": world["emp"]["id"],
            "year": world["year"],
            "month": world["month"],
            "reason": "Pending exit clearance",
        },
    )
    assert hold.status_code == 201, hold.text
    released = client.post(f"{HOLDS}/{hold.json()['id']}/release", headers=world["hr1"])
    assert released.status_code == 200, released.text

    after = client.get(_file_url(run["id"]), headers=world["hr1"])
    assert after.status_code == 200, after.text
    assert after.content == before.content, "F5: the written payment line must not change"
    assert "Other Bank" not in after.text
    assert "999999999999" not in after.text
