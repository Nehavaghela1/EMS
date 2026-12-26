"""Package 4.3 — profile change requests, the approval engine's first real consumer.

P1  By default nothing needs approval: an employee edits their contact fields directly,
    as before.
P2  Once the company sets a field to need approval, a direct edit of it is 409 and the
    employee sends a change request; other contact fields still edit directly.
P3  The request reaches the employee's approvers (any manager up the chain, or HR) in
    their inbox, and nobody else's; the employee cannot decide their own request.
P4  Approval applies the change and tells the employee; rejection applies nothing.
P5  Bad requests are refused: a field that does not need approval (422), a value that
    changes nothing (422), an invalid email (422), a second request while one waits
    (409).
P6  The employee can cancel a waiting request; it then leaves every inbox.
P7  The inbox decision route only settles forms it owns (a leave request is 409 there),
    and another company's request is 404.
P8  Every step is audited with field names only, never the values.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import UserRole
from app.modules.platform.models import AuditLog, Notification
from app.modules.platform.service import ApprovalEngine
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp

CHANGES = "/api/v1/profile-changes"
INBOX = "/api/v1/approvals/inbox"
SETTINGS = "/api/v1/companies/me/settings"


def _headers(user, tenant: TenantContext) -> dict[str, str]:
    token = create_access_token(
        sub=str(user.id), company_id=str(tenant.company_id), role=user.role.value
    )
    return {"Authorization": f"Bearer {token}"}


def _setup(client: TestClient, db: Session, tenant: TenantContext) -> dict:
    boss, boss_u = _emp(client, db, tenant, UserRole.manager, first_name="Boss")
    worker, worker_u = _emp(
        client,
        db,
        tenant,
        UserRole.employee,
        first_name="Worker",
        reporting_manager_id=str(boss.id),
    )
    outsider, outsider_u = _emp(client, db, tenant, UserRole.manager, first_name="Out")
    return {
        "boss": _headers(boss_u, tenant),
        "worker": _headers(worker_u, tenant),
        "worker_id": worker.id,
        "outsider": _headers(outsider_u, tenant),
    }


def _need_approval(client: TestClient, tenant: TenantContext, fields: list[str]) -> None:
    resp = client.put(
        SETTINGS,
        headers=tenant.hr_headers,
        json={"values": {"hr.profile_fields_needing_approval": fields}},
    )
    assert resp.status_code == 200, resp.text


def _employee(db: Session, tenant: TenantContext, emp_id: uuid.UUID) -> Employee:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    db.expire_all()
    employee = db.get(Employee, emp_id)
    assert employee is not None
    return employee


def test_P1_by_default_contact_fields_edit_directly(client, db, company_a):
    org = _setup(client, db, company_a)
    resp = client.put(
        f"/api/v1/employees/{org['worker_id']}", headers=org["worker"], json={"phone": "9876500001"}
    )
    assert resp.status_code == 200, resp.text
    assert _employee(db, company_a, org["worker_id"]).phone == "9876500001"
    refused = client.post(CHANGES, headers=org["worker"], json={"changes": {"phone": "9876500002"}})
    assert refused.status_code == 422, refused.text


def test_P2_a_field_needing_approval_cannot_be_edited_directly(client, db, company_a):
    org = _setup(client, db, company_a)
    _need_approval(client, company_a, ["phone"])
    direct = client.put(
        f"/api/v1/employees/{org['worker_id']}", headers=org["worker"], json={"phone": "9876500003"}
    )
    assert direct.status_code == 409, direct.text
    assert "phone" in direct.text
    other = client.put(
        f"/api/v1/employees/{org['worker_id']}", headers=org["worker"], json={"last_name": "Shah"}
    )
    assert other.status_code == 200, other.text
    hr = client.put(
        f"/api/v1/employees/{org['worker_id']}",
        headers=company_a.hr_headers,
        json={"phone": "9876500004"},
    )
    assert hr.status_code == 200, hr.text  # HR still edits directly


def test_P3_P4_the_request_reaches_the_approvers_and_applies(client, db, company_a):
    org = _setup(client, db, company_a)
    _need_approval(client, company_a, ["phone"])
    before = _employee(db, company_a, org["worker_id"]).phone

    created = client.post(
        CHANGES,
        headers=org["worker"],
        json={"changes": {"phone": "9876500005"}, "reason": "New SIM"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "pending"
    assert _employee(db, company_a, org["worker_id"]).phone == before  # not yet applied

    boss_inbox = client.get(INBOX, headers=org["boss"]).json()
    assert [i["summary"] for i in boss_inbox] == ["Change phone"]
    assert client.get(INBOX, headers=org["outsider"]).json() == []
    assert client.get(INBOX, headers=org["worker"]).json() == []
    hr_inbox = client.get(INBOX, headers=company_a.hr_headers).json()
    assert [i["id"] for i in hr_inbox] == [boss_inbox[0]["id"]]

    request_id = boss_inbox[0]["id"]
    assert (
        client.post(
            f"/api/v1/approvals/{request_id}/decision",
            headers=org["worker"],
            json={"approve": True},
        ).status_code
        == 403
    )
    decided = client.post(
        f"/api/v1/approvals/{request_id}/decision", headers=org["boss"], json={"approve": True}
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["outcome"] == "approved"
    assert _employee(db, company_a, org["worker_id"]).phone == "9876500005"
    mine = client.get(CHANGES, headers=org["worker"]).json()
    assert mine[0]["status"] == "approved"
    note = db.scalars(
        select(Notification).where(Notification.type == "profile_change_approved")
    ).all()
    assert len(note) == 1

    again = client.post(
        f"/api/v1/approvals/{request_id}/decision", headers=org["boss"], json={"approve": True}
    )
    assert again.status_code == 409


def test_P4_rejection_applies_nothing(client, db, company_a):
    org = _setup(client, db, company_a)
    _need_approval(client, company_a, ["first_name"])
    client.post(CHANGES, headers=org["worker"], json={"changes": {"first_name": "Wally"}})
    request_id = client.get(INBOX, headers=org["boss"]).json()[0]["id"]
    resp = client.post(
        f"/api/v1/approvals/{request_id}/decision",
        headers=org["boss"],
        json={"approve": False, "comment": "Use your legal name"},
    )
    assert resp.json()["outcome"] == "rejected"
    assert _employee(db, company_a, org["worker_id"]).first_name == "Worker"
    assert client.get(CHANGES, headers=org["worker"]).json()[0]["status"] == "rejected"


def test_P5_bad_requests(client, db, company_a):
    org = _setup(client, db, company_a)
    _need_approval(client, company_a, ["phone", "personal_email"])
    w = org["worker"]
    current = _employee(db, company_a, org["worker_id"]).phone
    assert client.post(CHANGES, headers=w, json={"changes": {"gender": "F"}}).status_code == 422
    assert (
        client.post(CHANGES, headers=w, json={"changes": {"personal_email": "nope"}}).status_code
        == 422
    )
    assert client.post(CHANGES, headers=w, json={"changes": {"phone": current}}).status_code == 422
    assert client.post(CHANGES, headers=w, json={"changes": {}}).status_code == 422
    assert (
        client.post(CHANGES, headers=w, json={"changes": {"phone": "9876500006"}}).status_code
        == 201
    )
    second = client.post(CHANGES, headers=w, json={"changes": {"phone": "9876500007"}})
    assert second.status_code == 409, second.text


def test_P6_cancel_takes_it_out_of_every_inbox(client, db, company_a):
    org = _setup(client, db, company_a)
    _need_approval(client, company_a, ["phone"])
    created = client.post(
        CHANGES, headers=org["worker"], json={"changes": {"phone": "9876500008"}}
    ).json()
    assert len(client.get(INBOX, headers=org["boss"]).json()) == 1
    resp = client.post(f"{CHANGES}/{created['id']}/cancel", headers=org["worker"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "cancelled"
    assert client.get(INBOX, headers=org["boss"]).json() == []
    assert (
        client.post(f"{CHANGES}/{created['id']}/cancel", headers=org["worker"]).status_code == 409
    )
    assert client.post(f"{CHANGES}/{created['id']}/cancel", headers=org["boss"]).status_code == 404


def test_P7_the_inbox_passes_a_module_form_to_its_module(client, db, company_a, company_b):
    # Package 25 phase 3 (finding 25): the inbox no longer refuses leave (409); it hands the
    # decision to the leave module, whose own rules answer. This request points at no real
    # leave, so the leave module answers 404, and nothing is settled by the inbox itself.
    org = _setup(client, db, company_a)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    leave = ApprovalEngine(db).start(
        company_a.company_id, "leave", uuid.uuid4(), _employee(db, company_a, org["worker_id"])
    )
    db.commit()
    resp = client.post(
        f"/api/v1/approvals/{leave.id}/decision", headers=org["boss"], json={"approve": True}
    )
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["message"] == "Leave not found."
    db.refresh(leave)
    assert leave.status.value == "pending"
    other = client.post(
        f"/api/v1/approvals/{leave.id}/decision",
        headers=company_b.hr_headers,
        json={"approve": True},
    )
    assert other.status_code == 404


def test_P8_audited_with_field_names_only(client, db, company_a):
    org = _setup(client, db, company_a)
    _need_approval(client, company_a, ["phone"])
    client.post(CHANGES, headers=org["worker"], json={"changes": {"phone": "9876500009"}})
    request_id = client.get(INBOX, headers=org["boss"]).json()[0]["id"]
    client.post(
        f"/api/v1/approvals/{request_id}/decision", headers=org["boss"], json={"approve": True}
    )
    rows = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.entity_type == "profile_change_request",
        )
        .order_by(AuditLog.created_at)
    ).all()
    # One test transaction gives both rows the same created_at: compare without order.
    assert sorted(r.action for r in rows) == ["PROFILE_CHANGE_APPROVED", "PROFILE_CHANGE_REQUESTED"]
    for r in rows:
        assert r.details["fields"] == ["phone"]
        assert "9876500009" not in str(r.details)
