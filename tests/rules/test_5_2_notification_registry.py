"""Package 5.2 — the notification registry.

N1  The registry is closed both ways: every type the code passes to notify() is
    registered, and every registered event is sent somewhere in the code.
N2  By default everything is on, exactly as before.
N3  Switching an event off in app for its recipient stops that notification and only
    that one.
N4  Switching an email off stops the email but keeps the in-app notification.
N5  Switches are per recipient: an event with two recipients can be off for one.
N6  Bad switches are refused (422): unknown event, a recipient the event does not go
    to, the same pair twice. Nothing is saved.
N7  Switching back on removes the stored row; every save is audited.
N8  HR level only, and one company's switches never affect another.
"""

import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.notification_events import EVENTS
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import User
from app.modules.platform.models import AuditLog, Notification, NotificationPreference
from app.modules.platform.service import NotificationService
from tests.conftest import TenantContext
from tests.integration.test_approval_hierarchy import _setup_hierarchy
from tests.integration.test_leaves import _create_leave_type, _next_monday_through_friday

URL = "/api/v1/notification-events"
APP = Path(__file__).resolve().parents[2] / "app"

#: f-string types in the code, and the values they take.
_EXPANSIONS = {
    "profile_change_{word}": ("profile_change_approved", "profile_change_rejected"),
    "regularization_{status_text}": ("regularization_approved", "regularization_rejected"),
    "time_entry_{status}": ("time_entry_approved", "time_entry_rejected"),
    "letter_{word}": ("letter_issued", "letter_rejected"),
}


def _types_in_code() -> set[str]:
    found: set[str] = set()
    for path in APP.rglob("*.py"):
        lines = path.read_text().splitlines()
        for i, line in enumerate(lines):
            if ".notify(" not in line or "def notify" in line:
                continue
            for follow in lines[i : i + 15]:
                m = re.search(r'\btype=f?"([^"]+)"', follow)
                if m:
                    found.update(_EXPANSIONS.get(m.group(1), (m.group(1),)))
                    break
    return found


def test_N1_the_registry_is_closed_both_ways():
    in_code = _types_in_code()
    assert in_code - set(EVENTS) == set(), "types sent but not registered"
    email_only = {k for k, e in EVENTS.items() if not e.in_app}
    assert set(EVENTS) - email_only - in_code == set(), "registered but never sent"


def test_N2_everything_is_on_by_default(client, company_a):
    events = client.get(URL, headers=company_a.hr_headers).json()
    assert {e["key"] for e in events} == set(EVENTS)
    for e in events:
        for sw in e["switches"]:
            assert sw["in_app"] is e["has_in_app"]
            assert sw["email"] is e["has_email"]


def _apply_leave(client, db, ctx, h, lt_id, weeks_later: int = 0):
    monday, friday = _next_monday_through_friday(db, ctx)
    monday, friday = monday + timedelta(weeks=weeks_later), friday + timedelta(weeks=weeks_later)
    return client.post(
        "/api/v1/leaves",
        headers=h["emp_headers"],
        json={
            "employee_id": h["emp"]["id"],
            "leave_type_id": lt_id,
            "start_date": monday.isoformat(),
            "end_date": friday.isoformat(),
            "reason": "Trip",
        },
    ).json()


def _count(db: Session, tenant: TenantContext, type_: str) -> int:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    return len(db.scalars(select(Notification).where(Notification.type == type_)).all())


def _switch(client, tenant, event, recipient, in_app=True, email=True):
    resp = client.put(
        URL,
        headers=tenant.hr_headers,
        json={
            "changes": [{"event": event, "recipient": recipient, "in_app": in_app, "email": email}]
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_N3_switching_an_event_off_stops_only_it(client, db, company_a):
    h = _setup_hierarchy(client, db, company_a)
    lt = _create_leave_type(client, company_a.hr_headers)
    _apply_leave(client, db, company_a, h, lt["id"])
    assert _count(db, company_a, "leave_requested") == 1
    _switch(client, company_a, "leave_requested", "manager", in_app=False)
    leave = _apply_leave(client, db, company_a, h, lt["id"], weeks_later=1)
    assert _count(db, company_a, "leave_requested") == 1  # no new one
    client.put(
        f"/api/v1/leaves/{leave['id']}",
        headers=h["direct_headers"],
        json={"status": "rejected", "rejection_reason": "Busy"},
    )
    assert _count(db, company_a, "leave_rejected") == 1  # other events still fire


def test_N4_email_off_keeps_in_app(client, db, company_a, email_outbox):
    h = _setup_hierarchy(client, db, company_a)
    _switch(client, company_a, "leave_rejected", "employee", email=False)
    lt = _create_leave_type(client, company_a.hr_headers)
    leave = _apply_leave(client, db, company_a, h, lt["id"])
    email_outbox.clear()
    resp = client.put(
        f"/api/v1/leaves/{leave['id']}",
        headers=h["direct_headers"],
        json={"status": "rejected", "rejection_reason": "Busy"},
    )
    assert resp.status_code == 200, resp.text
    assert email_outbox == []
    assert _count(db, company_a, "leave_rejected") == 1


def test_N5_switches_are_per_recipient(client, db, company_a):
    _switch(client, company_a, "employee_goals_updated", "manager", in_app=False)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    user_id = db.scalars(select(User.id).where(User.company_id == company_a.company_id)).first()
    svc = NotificationService(db)
    kwargs = {
        "company_id": company_a.company_id,
        "user_id": user_id,
        "type": "employee_goals_updated",
        "title": "t",
        "message": "m",
    }
    assert svc.notify(recipient="manager", **kwargs) is None
    assert svc.notify(recipient="employee", **kwargs) is not None


@pytest.mark.parametrize(
    "change",
    [
        {"event": "no_such_event", "recipient": "employee", "in_app": False, "email": False},
        {"event": "leave_requested", "recipient": "employee", "in_app": False, "email": False},
    ],
)
def test_N6_bad_switches_are_refused(client, db, company_a, change):
    resp = client.put(URL, headers=company_a.hr_headers, json={"changes": [change]})
    assert resp.status_code == 422, resp.text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.scalars(select(NotificationPreference)).all() == []


def test_N6_the_same_pair_twice_is_refused(client, company_a):
    c = {"event": "leave_requested", "recipient": "manager", "in_app": False, "email": False}
    assert (
        client.put(URL, headers=company_a.hr_headers, json={"changes": [c, c]}).status_code == 422
    )


def test_N7_back_on_removes_the_row_and_is_audited(client, db, company_a):
    _switch(client, company_a, "task_assigned", "employee", in_app=False)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert len(db.scalars(select(NotificationPreference)).all()) == 1
    _switch(client, company_a, "task_assigned", "employee", in_app=True)
    assert db.scalars(select(NotificationPreference)).all() == []
    actions = db.scalars(
        select(AuditLog.action).where(
            AuditLog.company_id == company_a.company_id, AuditLog.action == "NOTIFICATIONS_UPDATED"
        )
    ).all()
    assert len(actions) == 2


def test_N8_hr_only_and_per_company(client, db, company_a, company_b):
    assert client.get(URL, headers=company_a.manager_headers).status_code == 403
    assert client.get(URL, headers=company_a.employee_headers).status_code == 403
    _switch(client, company_b, "leave_requested", "manager", in_app=False)
    mine = {e["key"]: e for e in client.get(URL, headers=company_a.hr_headers).json()}
    assert mine["leave_requested"]["switches"][0]["in_app"] is True
