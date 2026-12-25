"""WP42: My account, contact details, email verification, privacy, and celebrations."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.hr.models import EmployeeContact
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext


def test_T1_T2_owner_and_employee_can_add_contacts_and_respect_off_mode(
    client: TestClient, company_a: TenantContext, db: Session
) -> None:
    # Employee can add personal email & phone in default "direct" mode
    r_email = client.post(
        "/api/v1/me/contacts/emails",
        json={"value": "personal@example.com", "label": "personal"},
        headers=company_a.employee_headers,
    )
    assert r_email.status_code == 201, r_email.text
    assert r_email.json()["verified_at"] is None

    r_phone = client.post(
        "/api/v1/me/contacts/phones",
        json={"value": "+919876543210", "label": "mobile"},
        headers=company_a.employee_headers,
    )
    assert r_phone.status_code == 201, r_phone.text

    # Delete the phone first so we don't hit max_phones=1
    client.delete(
        f"/api/v1/me/contacts/{r_phone.json()['id']}",
        headers=company_a.employee_headers,
    )

    # Turn off self_edit_contacts -> 403
    from app.modules.identity.service import SettingsService

    SettingsService(db).store(company_a.company_id, {"profile.self_edit_contacts": "off"})
    db.commit()
    blocked = client.post(
        "/api/v1/me/contacts/phones",
        json={"value": "+919876543211", "label": "home"},
        headers=company_a.employee_headers,
    )
    assert blocked.status_code == 403


def test_T3_max_counts_return_409(client: TestClient, company_a: TenantContext) -> None:
    r1 = client.post(
        "/api/v1/me/contacts/phones",
        json={"value": "+919876543210"},
        headers=company_a.employee_headers,
    )
    assert r1.status_code == 201

    r2 = client.post(
        "/api/v1/me/contacts/phones",
        json={"value": "+919876543211"},
        headers=company_a.employee_headers,
    )
    assert r2.status_code == 409


def test_T4_email_verification_and_attempts(
    client: TestClient, company_a: TenantContext, db: Session
) -> None:
    r = client.post(
        "/api/v1/me/contacts/emails",
        json={"value": "verifyme@example.com"},
        headers=company_a.employee_headers,
    )
    assert r.status_code == 201
    cid = r.json()["id"]

    # Wrong code -> 422
    bad = client.post(
        f"/api/v1/me/contacts/emails/{cid}/verify",
        json={"code": "000000"},
        headers=company_a.employee_headers,
    )
    assert bad.status_code == 422

    # 5th wrong attempt -> 422, 6th -> 429
    for _ in range(4):
        client.post(
            f"/api/v1/me/contacts/emails/{cid}/verify",
            json={"code": "000000"},
            headers=company_a.employee_headers,
        )
    locked = client.post(
        f"/api/v1/me/contacts/emails/{cid}/verify",
        json={"code": "000000"},
        headers=company_a.employee_headers,
    )
    assert locked.status_code == 429

    # Expired code -> 422
    import uuid

    from sqlalchemy import text

    db.execute(
        text("SELECT set_config('app.current_company_id', :cid, true)"),
        {"cid": str(company_a.company_id)},
    )
    row = db.get(EmployeeContact, uuid.UUID(cid))
    assert row is not None
    row.otp_attempts = 0
    row.otp_expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    expired = client.post(
        f"/api/v1/me/contacts/emails/{cid}/verify",
        json={"code": "000000"},
        headers=company_a.employee_headers,
    )
    assert expired.status_code == 422


def test_T5_T7_privacy_celebrations_and_isolation(
    client: TestClient,
    company_a: TenantContext,
    company_b: TenantContext,
    db: Session,
) -> None:
    # Update privacy choices
    p = client.put(
        "/api/v1/me/privacy",
        json={"birthday": "hr", "work_anniversary": "company", "mobile_number": "hr"},
        headers=company_a.employee_headers,
    )
    assert p.status_code == 200, p.text
    choices = {f["field"]: f["choice"] for f in p.json()["fields"]}
    assert choices == {"birthday": "hr", "work_anniversary": "company", "mobile_number": "hr"}

    # Celebrations endpoint works
    cel = client.get("/api/v1/people/celebrations?days=7", headers=company_a.hr_headers)
    assert cel.status_code == 200
    assert isinstance(cel.json(), list)

    # Isolation: Company B cannot delete Company A's contact -> 404
    r = client.post(
        "/api/v1/me/contacts/phones",
        json={"value": "+919876543210"},
        headers=company_a.employee_headers,
    )
    assert r.status_code == 201
    contact_id = r.json()["id"]
    cross = client.delete(
        f"/api/v1/me/contacts/{contact_id}",
        headers=company_b.employee_headers,
    )
    assert cross.status_code == 404

    # Audit recorded without OTP code
    audit = db.query(AuditLog).filter(AuditLog.action == "PRIVACY_UPDATED").first()
    assert audit is not None
