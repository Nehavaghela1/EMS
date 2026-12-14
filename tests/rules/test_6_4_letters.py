"""Package 6.4 — letter templates and letter requests.

L1  An employee asks for a letter for themselves; a second pending request of the same
    type is 409; bonafide and address proof need a purpose (422); experience and
    relieving letters are only for someone whose last working day has passed (422).
L2  HR sees the queue and issues the letter from the company's template, with the
    employee's details merged in. The employee is told and downloads it as a PDF.
L3  Only the employee and HR can download it; anyone else, or another company, gets 404.
L4  A company's own wording is used, and an issued letter keeps its text when the
    template is edited later.
L5  HR issues a letter directly, for example a relieving letter for someone who left.
L6  Address proof uses the current address on the profile; with none it is 422.
L7  HR rejects with a reason; the employee cancels their own pending request; a
    settled request cannot be issued again (409).
L8  Only HR level works the queue (403); every step is audited.
"""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee, EmployeeAddress
from app.modules.identity.models import UserRole
from app.modules.platform.models import AuditLog, Notification
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_4_3_profile_changes import _headers

URL = "/api/v1/letters"


def _worker(client: TestClient, db: Session, tenant: TenantContext, **fields):
    emp, user = _emp(
        client, db, tenant, UserRole.employee, first_name="Asha", position="Accountant", **fields
    )
    return emp, user, _headers(user, tenant)


def _left(db: Session, tenant: TenantContext, emp: Employee) -> None:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    row = db.get(Employee, emp.id)
    assert row is not None
    row.last_working_date = utcnow().date() - timedelta(days=1)
    db.commit()


def test_L1_asking_for_a_letter(client, db, company_a):
    _, _, h = _worker(client, db, company_a)
    resp = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "visa"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "pending"
    again = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "loan"})
    assert again.status_code == 409
    no_purpose = client.post(URL, headers=h, json={"letter_type": "address_proof"})
    assert no_purpose.status_code == 422
    too_early = client.post(URL, headers=h, json={"letter_type": "experience"})
    assert too_early.status_code == 422 and "last working day" in too_early.text
    assert [r["letter_type"] for r in client.get(URL, headers=h).json()] == ["bonafide"]


def test_L2_hr_issues_and_the_employee_downloads(client, db, company_a):
    emp, user, h = _worker(client, db, company_a)
    req = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "a visa"})
    queue = client.get(f"{URL}/requests?status=pending", headers=company_a.hr_headers).json()
    assert req.json()["id"] in [r["id"] for r in queue]
    issued = client.post(f"{URL}/requests/{req.json()['id']}/issue", headers=company_a.hr_headers)
    assert issued.status_code == 200, issued.text
    body = issued.json()["body"]
    assert "Asha" in body and emp.employee_code in body and "Accountant" in body
    assert "for the purpose of a visa" in body
    assert issued.json()["subject"] == "Bonafide Certificate"
    pdf = client.get(f"{URL}/{req.json()['id']}/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf"
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    note = db.scalar(
        select(Notification).where(
            Notification.user_id == user.id, Notification.type == "letter_issued"
        )
    )
    assert note is not None


def test_L3_who_may_download(client, db, company_a, company_b):
    _, _, h = _worker(client, db, company_a)
    _, _, other = _worker(client, db, company_a)
    req = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "rent"}).json()
    pending = client.get(f"{URL}/{req['id']}/pdf", headers=h)
    assert pending.status_code == 409
    client.post(f"{URL}/requests/{req['id']}/issue", headers=company_a.hr_headers)
    assert client.get(f"{URL}/{req['id']}/pdf", headers=other).status_code == 404
    assert client.get(f"{URL}/{req['id']}/pdf", headers=company_a.hr_headers).status_code == 200
    assert client.get(f"{URL}/{req['id']}/pdf", headers=company_b.hr_headers).status_code == 404
    assert (
        client.post(
            f"{URL}/requests/{req['id']}/reject", headers=company_b.hr_headers, json={"reason": "x"}
        ).status_code
        == 404
    )


def test_L4_company_wording_and_issued_text_is_frozen(client, db, company_a):
    _, _, h = _worker(client, db, company_a)
    saved = client.put(
        "/api/v1/templates/letter.bonafide",
        headers=company_a.hr_headers,
        json={
            "subject": "Employment confirmation",
            "body": "{{ employee.full_name }} works at {{ company.name }}. Purpose: "
            "{{ letter.purpose }}.",
        },
    )
    assert saved.status_code == 200, saved.text
    req = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "a loan"})
    issued = client.post(
        f"{URL}/requests/{req.json()['id']}/issue", headers=company_a.hr_headers
    ).json()
    assert issued["subject"] == "Employment confirmation"
    assert issued["body"].startswith("Asha") and "Purpose: a loan." in issued["body"]
    client.put(
        "/api/v1/templates/letter.bonafide",
        headers=company_a.hr_headers,
        json={"subject": "Changed", "body": "Changed {{ employee.full_name }}"},
    )
    mine = next(r for r in client.get(URL, headers=h).json() if r["id"] == issued["id"])
    assert mine["subject"] == "Employment confirmation"
    assert mine["body"] == issued["body"]


def test_L5_hr_issues_directly_for_someone_who_left(client, db, company_a):
    emp, _, _ = _worker(client, db, company_a)
    early = client.post(
        f"{URL}/issue",
        headers=company_a.hr_headers,
        json={"employee_id": str(emp.id), "letter_type": "relieving"},
    )
    assert early.status_code == 422
    _left(db, company_a, emp)
    resp = client.post(
        f"{URL}/issue",
        headers=company_a.hr_headers,
        json={"employee_id": str(emp.id), "letter_type": "relieving"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "issued"
    # Dates in a letter follow locale.date_format (default DD/MM/YYYY).
    lwd = utcnow().date() - timedelta(days=1)
    assert f"close of business on {lwd:%d/%m/%Y}" in resp.json()["body"]
    # The company switches to DD MMM YYYY: the next letter is written that way.
    changed = client.put(
        "/api/v1/companies/me/settings",
        headers=company_a.hr_headers,
        json={"values": {"locale.date_format": "DD MMM YYYY"}},
    )
    assert changed.status_code == 200, changed.text
    again = client.post(
        f"{URL}/issue",
        headers=company_a.hr_headers,
        json={"employee_id": str(emp.id), "letter_type": "experience"},
    )
    assert again.status_code == 201, again.text
    assert f"{lwd:%d %b %Y}" in again.json()["body"]
    bonafide = client.post(
        f"{URL}/issue",
        headers=company_a.hr_headers,
        json={"employee_id": str(emp.id), "letter_type": "bonafide", "purpose": "x"},
    )
    assert bonafide.status_code == 422  # only for current employees
    unknown = client.post(
        f"{URL}/issue",
        headers=company_a.hr_headers,
        json={"employee_id": str(uuid.uuid4()), "letter_type": "relieving"},
    )
    assert unknown.status_code == 404


def test_L6_address_proof_uses_the_current_address(client, db, company_a):
    emp, _, h = _worker(client, db, company_a)
    req = client.post(URL, headers=h, json={"letter_type": "address_proof", "purpose": "bank"})
    missing = client.post(f"{URL}/requests/{req.json()['id']}/issue", headers=company_a.hr_headers)
    assert missing.status_code == 422 and "address" in missing.text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(
        EmployeeAddress(
            company_id=company_a.company_id,
            employee_id=emp.id,
            kind="current",
            line1="12 MG Road",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560001",
            country="India",
        )
    )
    db.commit()
    ok = client.post(f"{URL}/requests/{req.json()['id']}/issue", headers=company_a.hr_headers)
    assert ok.status_code == 200, ok.text
    assert "12 MG Road, Bengaluru, Karnataka 560001, India" in ok.json()["body"]


def test_L7_reject_and_cancel(client, db, company_a):
    _, user, h = _worker(client, db, company_a)
    _, _, other = _worker(client, db, company_a)
    first = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "a"}).json()
    no_reason = client.post(
        f"{URL}/requests/{first['id']}/reject", headers=company_a.hr_headers, json={"reason": " "}
    )
    assert no_reason.status_code == 422
    rejected = client.post(
        f"{URL}/requests/{first['id']}/reject",
        headers=company_a.hr_headers,
        json={"reason": "Use the portal"},
    )
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["rejection_reason"] == "Use the portal"
    again = client.post(f"{URL}/requests/{first['id']}/issue", headers=company_a.hr_headers)
    assert again.status_code == 409
    second = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "b"}).json()
    assert client.post(f"{URL}/{second['id']}/cancel", headers=other).status_code == 404
    cancelled = client.post(f"{URL}/{second['id']}/cancel", headers=h)
    assert cancelled.json()["status"] == "cancelled"
    assert client.post(f"{URL}/{second['id']}/cancel", headers=h).status_code == 409
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.scalar(
        select(Notification).where(
            Notification.user_id == user.id, Notification.type == "letter_rejected"
        )
    )


def test_L8_only_hr_works_the_queue_and_it_is_audited(client, db, company_a):
    _, _, h = _worker(client, db, company_a)
    for headers in (company_a.manager_headers, company_a.employee_headers, h):
        assert client.get(f"{URL}/requests", headers=headers).status_code == 403
    req = client.post(URL, headers=h, json={"letter_type": "bonafide", "purpose": "a"}).json()
    assert client.post(f"{URL}/requests/{req['id']}/issue", headers=h).status_code == 403
    client.post(f"{URL}/requests/{req['id']}/issue", headers=company_a.hr_headers)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    actions = set(
        db.scalars(select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(req["id"]))).all()
    )
    assert {"LETTER_REQUESTED", "LETTER_ISSUED"} <= actions
    types = client.get(f"{URL}/types", headers=h).json()
    assert {t["key"] for t in types} == {"experience", "relieving", "bonafide", "address_proof"}


def test_L9_asking_is_rate_limited(client, db, company_a, limits_on):
    _, _, h = _worker(client, db, company_a)
    codes = [
        client.post(URL, headers=h, json={"letter_type": "bonafide"}).status_code for _ in range(12)
    ]
    assert 429 in codes
