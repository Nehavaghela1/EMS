"""Package 25 phase 3, platform (finding 25): approval delegation (SETTINGS_SPEC S41).

D1  A manager hands their leave approvals to a colleague for a date range. The colleague
    sees the waiting leave in their Approvals inbox, marked "on behalf of" the manager,
    and approves it there; the leave is approved by the leave module's own rule, and the
    audit entry names both people.
D2  Outside the window (not started yet, or ended early) the colleague cannot act.
D3  A hand-over of one kind (goals) does not reach another kind (leave).
D4  Bad hand-overs are refused: to yourself, starting in the past, an unknown kind, end
    before start (422); someone who cannot sign in (422); another company's person (404);
    overlapping an open hand-over of the same kind (409).
D5  The delegator ends their own hand-over; someone else gets 404; HR may end anyone's.
    "Mine" lists only what I gave or received; the company list is HR only.
D6  One hop only: what a delegate received does not pass on through their own hand-over.
D7  A delegator who can no longer approve (demoted to the employee role) hands nothing.
D8  The inbox lists leave for the approver in their own right too (no "on behalf of"),
    and its decision runs the leave module's decision.
D9  Creating hand-overs is rate limited (429).
"""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import ApprovalDelegation, AuditLog
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.integration.test_approval_hierarchy import (
    _create_pending_leave,
    _link_user_to_employee,
    _setup_hierarchy,
)
from tests.integration.test_leaves import _leave_year_starts_this_month
from tests.rules.test_4_1_shifts import _create_employee

URL = "/api/v1/approvals/delegations"
INBOX = "/api/v1/approvals/inbox"


def _colleague(client: TestClient, db: Session, tenant: TenantContext, role=UserRole.employee):
    person = _create_employee(client, tenant.hr_headers)
    headers = _link_user_to_employee(db, tenant.company_id, person["id"], role)
    db.commit()
    return person, headers


def _hand(client: TestClient, headers: dict, delegate_id: str, **over) -> object:
    today = default_company_today()
    body = {
        "delegate_id": delegate_id,
        "approval_type": "leave",
        "start_date": today.isoformat(),
        "end_date": (today + timedelta(days=3)).isoformat(),
        **over,
    }
    return client.post(URL, headers=headers, json=body)


def _item(client: TestClient, headers: dict, leave_id: str) -> dict | None:
    resp = client.get(INBOX, headers=headers)
    assert resp.status_code == 200, resp.text
    return next((i for i in resp.json() if i["entity_id"] == leave_id), None)


def _leave_status(client: TestClient, tenant: TenantContext, leave_id: str) -> str:
    resp = client.get(f"/api/v1/leaves/{leave_id}", headers=tenant.hr_headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["status"]


def test_D1_a_delegate_approves_from_the_inbox_and_the_audit_names_both(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    _leave_year_starts_this_month(db, company_a)
    h = _setup_hierarchy(client, db, company_a)
    deputy, deputy_h = _colleague(client, db, company_a)
    made = _hand(client, h["direct_headers"], deputy["id"])
    assert made.status_code == 201, made.text
    assert made.json()["state"] == "active"
    assert made.json()["delegate_name"]

    leave_id = _create_pending_leave(client, company_a, h["emp_headers"])
    item = _item(client, deputy_h, leave_id)
    assert item is not None, "the hand-over puts the leave in the deputy's inbox"
    assert item["form"] == "leave"
    assert item["on_behalf_of"] == " ".join(
        p for p in (h["direct"]["first_name"], h["direct"]["last_name"]) if p
    )

    decided = client.post(
        f"/api/v1/approvals/{item['id']}/decision", headers=deputy_h, json={"approve": True}
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["outcome"] == "approved"
    assert _leave_status(client, company_a, leave_id) == "approved"

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "APPROVAL_DECIDED_BY_DELEGATE",
            AuditLog.entity_id == uuid.UUID(item["id"]),
        )
    )
    assert row is not None
    assert row.details["delegator_employee_id"] == h["direct"]["id"]
    assert row.details["delegate_employee_id"] == deputy["id"]
    assert row.details["decision"] == "approved"


def test_D2_outside_the_window_the_delegate_cannot_act(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    _leave_year_starts_this_month(db, company_a)
    h = _setup_hierarchy(client, db, company_a)
    deputy, deputy_h = _colleague(client, db, company_a)
    tomorrow = default_company_today() + timedelta(days=1)
    later = _hand(
        client,
        h["direct_headers"],
        deputy["id"],
        start_date=tomorrow.isoformat(),
        end_date=(tomorrow + timedelta(days=2)).isoformat(),
    )
    assert later.status_code == 201 and later.json()["state"] == "upcoming"
    leave_id = _create_pending_leave(client, company_a, h["emp_headers"])
    assert _item(client, deputy_h, leave_id) is None

    # Now one that runs today, then ended early.
    client.post(f"{URL}/{later.json()['id']}/end", headers=h["direct_headers"])
    now = _hand(client, h["direct_headers"], deputy["id"])
    assert now.status_code == 201, now.text
    item = _item(client, deputy_h, leave_id)
    assert item is not None
    ended = client.post(f"{URL}/{now.json()['id']}/end", headers=h["direct_headers"])
    assert ended.status_code == 200 and ended.json()["state"] == "ended"
    assert _item(client, deputy_h, leave_id) is None

    # One whose last day has passed (moved back in the database: the route refuses a start
    # in the past) no longer reaches the deputy either.
    past = _hand(client, h["direct_headers"], deputy["id"])
    assert past.status_code == 201, past.text
    assert _item(client, deputy_h, leave_id) is not None
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = db.get(ApprovalDelegation, uuid.UUID(past.json()["id"]))
    row.start_date = default_company_today() - timedelta(days=5)
    row.end_date = default_company_today() - timedelta(days=1)
    db.commit()
    assert _item(client, deputy_h, leave_id) is None
    refused = client.post(
        f"/api/v1/approvals/{item['id']}/decision", headers=deputy_h, json={"approve": True}
    )
    assert refused.status_code == 403, refused.text
    assert _leave_status(client, company_a, leave_id) == "pending"


def test_D3_a_hand_over_of_goals_does_not_reach_leave(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    _leave_year_starts_this_month(db, company_a)
    h = _setup_hierarchy(client, db, company_a)
    deputy, deputy_h = _colleague(client, db, company_a)
    assert _hand(client, h["direct_headers"], deputy["id"], approval_type="goal").status_code == 201
    leave_id = _create_pending_leave(client, company_a, h["emp_headers"])
    assert _item(client, deputy_h, leave_id) is None
    # A hand-over of everything does reach it.
    assert _hand(client, h["senior_headers"], deputy["id"], approval_type="all").status_code == 201
    assert _item(client, deputy_h, leave_id) is not None


def test_D4_bad_hand_overs_are_refused(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
) -> None:
    h = _setup_hierarchy(client, db, company_a)
    deputy, _ = _colleague(client, db, company_a)
    today = default_company_today()
    assert _hand(client, h["direct_headers"], h["direct"]["id"]).status_code == 422
    past = (today - timedelta(days=1)).isoformat()
    assert _hand(client, h["direct_headers"], deputy["id"], start_date=past).status_code == 422
    assert _hand(client, h["direct_headers"], deputy["id"], approval_type="pay").status_code == 422
    backwards = _hand(
        client,
        h["direct_headers"],
        deputy["id"],
        start_date=(today + timedelta(days=3)).isoformat(),
        end_date=today.isoformat(),
    )
    assert backwards.status_code == 422
    no_login = _create_employee(client, company_a.hr_headers)
    assert _hand(client, h["direct_headers"], no_login["id"]).status_code == 422
    elsewhere = _create_employee(client, company_b.hr_headers)
    assert _hand(client, h["direct_headers"], elsewhere["id"]).status_code == 404

    assert _hand(client, h["direct_headers"], deputy["id"]).status_code == 201
    clash = _hand(client, h["direct_headers"], deputy["id"], approval_type="all")
    assert clash.status_code == 409, clash.text
    # Another kind on the same days is fine.
    assert _hand(client, h["direct_headers"], deputy["id"], approval_type="goal").status_code == 201


def test_D5_who_ends_and_who_sees(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    h = _setup_hierarchy(client, db, company_a)
    deputy, deputy_h = _colleague(client, db, company_a)
    made = _hand(client, h["direct_headers"], deputy["id"]).json()

    mine = client.get(f"{URL}/mine", headers=h["direct_headers"]).json()
    assert [d["id"] for d in mine] == [made["id"]]
    received = client.get(f"{URL}/mine", headers=deputy_h).json()
    assert [d["id"] for d in received] == [made["id"]]
    assert client.get(f"{URL}/mine", headers=h["other_mgr_headers"]).json() == []

    assert client.get(URL, headers=h["direct_headers"]).status_code == 403
    listed = client.get(URL, headers=company_a.hr_headers)
    assert listed.status_code == 200 and made["id"] in {d["id"] for d in listed.json()}

    assert client.post(f"{URL}/{made['id']}/end", headers=h["other_mgr_headers"]).status_code == 404
    assert client.post(f"{URL}/{made['id']}/end", headers=deputy_h).status_code == 404
    by_hr = client.post(f"{URL}/{made['id']}/end", headers=company_a.hr_headers)
    assert by_hr.status_code == 200 and by_hr.json()["state"] == "ended"
    assert client.post(f"{URL}/{uuid.uuid4()}/end", headers=company_a.hr_headers).status_code == 404


def test_D6_one_hop_only(client: TestClient, db: Session, company_a: TenantContext) -> None:
    _leave_year_starts_this_month(db, company_a)
    h = _setup_hierarchy(client, db, company_a)
    deputy, _ = _colleague(client, db, company_a, UserRole.manager)
    second, second_h = _colleague(client, db, company_a)
    assert _hand(client, h["direct_headers"], deputy["id"]).status_code == 201
    # The deputy has a manager login; make a session for them to hand on.
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    from app.core.security import create_access_token
    from app.modules.hr.models import Employee

    deputy_user = db.get(User, db.get(Employee, uuid.UUID(deputy["id"])).user_id)
    token = create_access_token(
        sub=str(deputy_user.id), company_id=str(company_a.company_id), role="manager"
    )
    on = _hand(client, {"Authorization": f"Bearer {token}"}, second["id"], approval_type="all")
    assert on.status_code == 201, on.text
    leave_id = _create_pending_leave(client, company_a, h["emp_headers"])
    assert _item(client, second_h, leave_id) is None


def test_D7_a_demoted_delegator_hands_nothing(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    _leave_year_starts_this_month(db, company_a)
    h = _setup_hierarchy(client, db, company_a)
    deputy, deputy_h = _colleague(client, db, company_a)
    assert _hand(client, h["direct_headers"], deputy["id"]).status_code == 201
    leave_id = _create_pending_leave(client, company_a, h["emp_headers"])
    assert _item(client, deputy_h, leave_id) is not None

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    from app.modules.hr.models import Employee

    direct_user = db.get(User, db.get(Employee, uuid.UUID(h["direct"]["id"])).user_id)
    direct_user.role = UserRole.employee
    db.commit()
    assert _item(client, deputy_h, leave_id) is None


def test_D8_the_inbox_decides_leave_for_the_approver_in_their_own_right(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    _leave_year_starts_this_month(db, company_a)
    h = _setup_hierarchy(client, db, company_a)
    leave_id = _create_pending_leave(client, company_a, h["emp_headers"])
    item = _item(client, h["direct_headers"], leave_id)
    assert item is not None and item["on_behalf_of"] is None
    assert item["summary"].startswith("Leave ")
    assert _item(client, h["other_mgr_headers"], leave_id) is None
    rejected = client.post(
        f"/api/v1/approvals/{item['id']}/decision",
        headers=h["direct_headers"],
        json={"approve": False, "comment": "Busy week"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["outcome"] == "rejected"
    assert _leave_status(client, company_a, leave_id) == "rejected"


def test_D9_creating_hand_overs_is_rate_limited(
    client: TestClient, db: Session, company_a: TenantContext, limits_on
) -> None:
    h = _setup_hierarchy(client, db, company_a)
    codes = [_hand(client, h["direct_headers"], str(uuid.uuid4())).status_code for _ in range(21)]
    assert codes[-1] == 429
