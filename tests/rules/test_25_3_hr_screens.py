"""Package 25 phase 3, hr (finding 23): the backend holes the new screens would expose.

Rules:
1. Adding a personal email sends its 6-digit verification code to that address; the code
   from the email verifies it. (Before, the code was made and thrown away, so no personal
   email could ever be verified.)
2. The resignation queue lists every employee with a resignation, however many employees
   the company has. (Before, it read the first 100 employees and filtered those, so a
   resignation further down the list never showed.)
3. The queue lists only employees with a resignation.
"""

import re
import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.hr.models import Employee, ResignationStatus
from tests.conftest import TenantContext


def test_personal_email_code_is_emailed_and_verifies(
    client: TestClient, company_a: TenantContext, email_outbox: list[dict[str, str]]
) -> None:
    added = client.post(
        "/api/v1/me/contacts/emails",
        json={"value": "Asha.Personal@Example.com", "label": "personal"},
        headers=company_a.employee_headers,
    )
    assert added.status_code == 201, added.text

    mails = [m for m in email_outbox if m["to"] == "asha.personal@example.com"]
    assert len(mails) == 1
    found = re.search(r"\b(\d{6})\b", mails[0]["text_body"])
    assert found, mails[0]["text_body"]

    verified = client.post(
        f"/api/v1/me/contacts/emails/{added.json()['id']}/verify",
        json={"code": found.group(1)},
        headers=company_a.employee_headers,
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["verified_at"] is not None


def _employee(db: Session, company_id: uuid.UUID, n: int, **extra: object) -> Employee:
    e = Employee(
        company_id=company_id,
        employee_code=f"Q{n:04d}{uuid.uuid4().hex[:4]}",
        first_name="Queue",
        last_name=f"Person{n}",
        email=f"queue{n}-{uuid.uuid4().hex[:6]}@example.test",
        hire_date=utcnow().date(),
        **extra,
    )
    db.add(e)
    return e


def test_resignation_queue_is_not_cut_at_the_first_hundred(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    resigner = _employee(
        db,
        company_a.company_id,
        0,
        resignation_status=ResignationStatus.submitted,
        resignation_date=utcnow().date(),
        # The test runs in one transaction, where now() never moves: date it explicitly.
        created_at=utcnow() - timedelta(days=30),
    )
    db.commit()
    # 110 newer employees: the list is newest first, so the resigner is past row 100.
    for n in range(1, 111):
        _employee(db, company_a.company_id, n)
    db.commit()

    resp = client.get("/api/v1/employees/resignations", headers=company_a.hr_headers)
    assert resp.status_code == 200, resp.text
    ids = [row["id"] for row in resp.json()]
    assert str(resigner.id) in ids
    assert all(row["resignation_status"] != "none" for row in resp.json())


# --- Asset edit (rules 4 to 6) ------------------------------------------------------------
# 4. HR may set an asset's status by hand only to available, damaged, lost or retired;
#    "assigned" comes from Issue alone, and any other word is refused (422).
# 5. The status of an asset someone still holds cannot be changed by hand (409): return it.
# 6. Every asset edit is audited (ASSET_UPDATED) with the changed field names.

import pytest  # noqa: E402

from app.modules.identity.models import UserRole  # noqa: E402
from app.modules.platform.models import AuditLog  # noqa: E402
from tests.rules.test_pkg06_assets import (  # noqa: E402
    _asset,
    _category,
    _issue,
    _person,
    _two_years_ago,
)


@pytest.fixture
def world(db: Session, company_a: TenantContext) -> dict:
    """An owner (assigns), an HR admin (edits) and a worker, as in the asset tests."""
    cid = company_a.company_id
    return {
        "cid": cid,
        "owner": _person(db, cid, UserRole.owner),
        "hr": _person(db, cid, UserRole.hr_admin),
        "worker": _person(db, cid, UserRole.employee),
    }


def test_asset_status_by_hand_is_limited_and_audited(
    client: TestClient, db: Session, world: dict
) -> None:
    h = world["hr"].h
    asset = _asset(client, h, _category(client, h), "50000.00", _two_years_ago())
    url = f"/api/v1/assets/{asset['id']}"

    assert client.put(url, json={"status": "assigned"}, headers=h).status_code == 422
    assert client.put(url, json={"status": "borrowed"}, headers=h).status_code == 422

    ok = client.put(url, json={"status": "retired", "notes": "End of life"}, headers=h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "retired"

    row = (
        db.query(AuditLog)
        .filter(AuditLog.company_id == world["cid"], AuditLog.action == "ASSET_UPDATED")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert row is not None
    assert row.details == {"fields": ["notes", "status"]}


def test_held_asset_status_cannot_be_changed_by_hand(client: TestClient, world: dict) -> None:
    h = world["hr"].h
    asset = _asset(client, h, _category(client, h), "50000.00", _two_years_ago())
    _issue(client, world["owner"].h, asset, world["worker"].emp)

    resp = client.put(f"/api/v1/assets/{asset['id']}", json={"status": "available"}, headers=h)
    assert resp.status_code == 409, resp.text
    # Other details of a held asset can still be corrected.
    fixed = client.put(
        f"/api/v1/assets/{asset['id']}", json={"notes": "Charger missing"}, headers=h
    )
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["status"] == "assigned"


def test_retired_or_lost_asset_cannot_be_assigned(client: TestClient, world: dict) -> None:
    """7. Only an available asset is assigned: a retired, lost or damaged one is refused (409)."""
    h = world["hr"].h
    for status in ("retired", "lost", "damaged"):
        asset = _asset(client, h, _category(client, h), "1000.00", _two_years_ago())
        put = client.put(f"/api/v1/assets/{asset['id']}", json={"status": status}, headers=h)
        assert put.status_code == 200, put.text
        resp = client.post(
            f"/api/v1/assets/{asset['id']}/issue",
            json={"employee_id": str(world["worker"].emp.id)},
            headers=world["owner"].h,
        )
        assert resp.status_code == 409, (status, resp.text)
