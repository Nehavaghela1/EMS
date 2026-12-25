"""Package 4.4 — leave and attendance corrections decided by the approval engine.

Every existing leave, correction and approval-hierarchy test passes unchanged (the
behaviour for the shipped default flow is the same). These tests cover what the engine
adds:

L1  A new leave starts an engine request; cancelling the leave cancels it.
L2  A configured two-level flow for leave: the direct manager's approval keeps the
    leave pending and passes it on; HR's approval at level 2 approves it; the manager
    can no longer act at level 2.
L3  A named person who holds the employee role can decide when the flow names them.
L4  A pending leave from before the engine (no request) is decided normally: a request
    is started on the spot under the day's flows.
L5  A configured two-level flow for attendance corrections works the same way.
L6  A leave put back to pending by hand reopens its settled request.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import UserRole
from app.modules.platform.models import ApprovalRequest, ApprovalStatus, AuditLog
from app.modules.time_leave.models import Leave, LeaveStatus
from tests.conftest import TenantContext
from tests.integration.test_approval_hierarchy import (
    _create_pending_regularization,
    _link_user_to_employee,
    _setup_hierarchy,
)
from tests.integration.test_leaves import _create_leave_type, _next_monday_through_friday

FLOWS = "/api/v1/approval-flows"


def _flow(client, tenant: TenantContext, form: str, levels: list[dict], **extra) -> None:
    resp = client.post(
        FLOWS,
        headers=tenant.hr_headers,
        json={"form": form, "name": f"{form} flow", "levels": levels, **extra},
    )
    assert resp.status_code == 201, resp.text


def _apply(client, db, tenant: TenantContext, h: dict, leave_type_id: str) -> dict:
    monday, friday = _next_monday_through_friday(db, tenant)
    resp = client.post(
        "/api/v1/leaves",
        headers=h["emp_headers"],
        json={
            "employee_id": h["emp"]["id"],
            "leave_type_id": leave_type_id,
            "start_date": monday.isoformat(),
            "end_date": friday.isoformat(),
            "reason": "Trip",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _request(
    db: Session, tenant: TenantContext, form: str, entity_id: str
) -> ApprovalRequest | None:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    db.expire_all()
    return db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.form == form, ApprovalRequest.entity_id == uuid.UUID(entity_id)
        )
    )


def _decide(client, headers: dict, leave_id: str, status: str = "approved"):
    body = {"status": status, "rejection_reason": None if status == "approved" else "No"}
    return client.put(f"/api/v1/leaves/{leave_id}", headers=headers, json=body)


def test_L1_a_new_leave_starts_a_request_and_cancel_cancels_it(client, db, company_a):
    h = _setup_hierarchy(client, db, company_a)
    lt = _create_leave_type(client, company_a.hr_headers)
    leave = _apply(client, db, company_a, h, lt["id"])
    request = _request(db, company_a, "leave", leave["id"])
    assert request is not None and request.status == ApprovalStatus.pending
    resp = client.delete(f"/api/v1/leaves/{leave['id']}", headers=h["emp_headers"])
    assert resp.status_code == 200, resp.text
    assert _request(db, company_a, "leave", leave["id"]).status == ApprovalStatus.cancelled


def test_L2_two_level_flow_for_leave(client, db, company_a):
    h = _setup_hierarchy(client, db, company_a)
    _flow(
        client,
        company_a,
        "leave",
        [{"kind": "reporting_manager"}, {"kind": "role", "role": "hr_admin"}],
        hr_can_always_decide=False,
    )
    lt = _create_leave_type(client, company_a.hr_headers)
    leave = _apply(client, db, company_a, h, lt["id"])

    assert _decide(client, h["senior_headers"], leave["id"]).status_code == 403  # not level 1
    first = _decide(client, h["direct_headers"], leave["id"])
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "pending"
    assert _decide(client, h["direct_headers"], leave["id"]).status_code == 403  # level 2 now
    final = _decide(client, company_a.hr_headers, leave["id"])
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "approved"
    actions = db.scalars(
        select(AuditLog.action).where(
            AuditLog.entity_id == uuid.UUID(leave["id"]), AuditLog.action.like("LEAVE_%")
        )
    ).all()
    assert "LEAVE_APPROVAL_ADVANCED" in actions and "LEAVE_APPROVED" in actions


def test_L3_a_named_employee_can_decide(client, db, company_a):
    h = _setup_hierarchy(client, db, company_a)
    deputy = client.post(
        "/api/v1/employees",
        headers=company_a.hr_headers,
        json={
            "first_name": "Deputy",
            "email": f"{uuid.uuid4().hex[:8]}@example.com",
            "hire_date": utcnow().date().isoformat(),
        },
    ).json()
    deputy_headers = _link_user_to_employee(
        db, company_a.company_id, deputy["id"], UserRole.employee
    )
    _flow(
        client,
        company_a,
        "leave",
        [{"kind": "employee", "employee_id": deputy["id"]}],
        hr_can_always_decide=False,
    )
    lt = _create_leave_type(client, company_a.hr_headers)
    leave = _apply(client, db, company_a, h, lt["id"])
    assert _decide(client, h["direct_headers"], leave["id"]).status_code == 403
    resp = _decide(client, deputy_headers, leave["id"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"


def test_L4_a_leave_from_before_the_engine_is_decided_normally(client, db, company_a):
    h = _setup_hierarchy(client, db, company_a)
    lt = _create_leave_type(client, company_a.hr_headers)
    monday, friday = _next_monday_through_friday(db, company_a)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    legacy = Leave(
        company_id=company_a.company_id,
        employee_id=uuid.UUID(h["emp"]["id"]),
        leave_type_id=uuid.UUID(lt["id"]),
        start_date=monday,
        end_date=friday,
        total_days=5,
        is_half_day=False,
        reason="Old",
        status=LeaveStatus.pending,
    )
    db.add(legacy)
    db.commit()
    assert _request(db, company_a, "leave", str(legacy.id)) is None
    resp = _decide(client, h["direct_headers"], str(legacy.id))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
    assert _request(db, company_a, "leave", str(legacy.id)).status == ApprovalStatus.approved


def test_L5_two_level_flow_for_corrections(client, db, company_a):
    h = _setup_hierarchy(client, db, company_a)
    _flow(
        client,
        company_a,
        "regularization",
        [{"kind": "reporting_manager"}, {"kind": "employee", "employee_id": h["senior"]["id"]}],
        hr_can_always_decide=False,
    )
    reg_id = _create_pending_regularization(client, h["emp_headers"])
    url = f"/api/v1/attendance/regularizations/{reg_id}/approve"
    first = client.put(url, headers=h["direct_headers"], json={"status": "approved"})
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "pending"
    assert (
        client.put(url, headers=company_a.hr_headers, json={"status": "approved"}).status_code
        == 403
    )
    final = client.put(url, headers=h["senior_headers"], json={"status": "approved"})
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "approved"


def test_L6_a_leave_put_back_to_pending_reopens_its_request(client, db, company_a):
    h = _setup_hierarchy(client, db, company_a)
    lt = _create_leave_type(client, company_a.hr_headers)
    leave = _apply(client, db, company_a, h, lt["id"])
    assert _decide(client, h["direct_headers"], leave["id"], "rejected").status_code == 200
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.get(Leave, uuid.UUID(leave["id"])).status = LeaveStatus.pending
    db.commit()
    resp = _decide(client, h["direct_headers"], leave["id"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
