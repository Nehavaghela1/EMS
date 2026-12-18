"""Package UI-03: the dashboard arrangement a user saves, and the calendar's notes, tasks
and reminders.

L1  A saved arrangement comes back for the same user on a fresh client (a new device).
L2  It is the user's own: a colleague reads the default, not someone else's layout.
L3  Bad input is refused: an unknown dashboard type, a card twice, a bad card id.
C1  A user creates, lists, edits and deletes their own calendar entries.
C2  Another user's entry, in this company or another, is 404, never 403.
C3  The sweep fires a due reminder once: it sets reminded_at and sends one notification;
    a second sweep sends nothing.
C4  A reminder set in the future does not fire; a new remind_at arms it again.
C5  Only the owner's not-yet-fired reminders come back from /reminders.
C6  Bad input is refused: naive remind_at, a reversed or too long range, an unknown kind.
A1  An approval rejected from the inbox needs a reason.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.main import app
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import CalendarEvent, Notification
from app.modules.platform.schemas import ApprovalDecisionIn
from app.workers.tasks import platform as platform_tasks
from tests.conftest import TenantContext

LAYOUTS = "/api/v1/dashboard-layouts"
EVENTS = "/api/v1/calendar-events"


def _person(
    db: Session, company_id: uuid.UUID, role: UserRole = UserRole.employee
) -> tuple[User, dict[str, str]]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    code = f"UI3{uuid.uuid4().hex[:8].upper()}"
    user = User(
        company_id=company_id,
        email=f"{code.lower()}@example.test",
        hashed_password="x",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(
        Employee(
            company_id=company_id,
            user_id=user.id,
            employee_code=code,
            first_name="Cal",
            last_name=code,
            email=user.email,
            hire_date=utcnow().date(),
        )
    )
    db.commit()
    token = create_access_token(sub=str(user.id), company_id=str(company_id), role=role.value)
    return user, {"Authorization": f"Bearer {token}"}


def _event(client: TestClient, headers: dict[str, str], **overrides) -> dict:
    today = utcnow().date()
    body = {"title": "Call the bank", "event_date": today.isoformat(), "kind": "task"}
    body.update(overrides)
    resp = client.post(EVENTS, json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _range(client: TestClient, headers: dict[str, str]) -> list[dict]:
    today = utcnow().date()
    resp = client.get(
        EVENTS,
        params={
            "from": (today - timedelta(days=7)).isoformat(),
            "to": (today + timedelta(days=7)).isoformat(),
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- Layouts ---------------------------------------------------------------


def test_L1_a_saved_layout_returns_on_a_fresh_client(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, headers = _person(db, company_a.company_id)
    cards = [
        {"id": "payslip", "visible": True},
        {"id": "leave_balance", "visible": False},
        {"id": "goals", "visible": True},
    ]
    saved = client.put(f"{LAYOUTS}/employee", json={"cards": cards}, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["cards"] == cards

    # A new device: a brand-new client with nothing cached, the same sign-in.
    with TestClient(app) as fresh:
        back = fresh.get(f"{LAYOUTS}/employee", headers=headers)
    assert back.status_code == 200
    assert back.json()["cards"] == cards
    assert back.json()["updated_at"] is not None

    # Saving again replaces the arrangement rather than adding a second one.
    again = client.put(f"{LAYOUTS}/employee", json={"cards": cards[::-1]}, headers=headers)
    assert again.json()["cards"] == cards[::-1]
    assert client.get(f"{LAYOUTS}/employee", headers=headers).json()["cards"] == cards[::-1]


def test_L2_a_layout_is_the_users_own(client: TestClient, db: Session, company_a: TenantContext):
    _, mine = _person(db, company_a.company_id)
    _, theirs = _person(db, company_a.company_id)
    client.put(
        f"{LAYOUTS}/employee", json={"cards": [{"id": "goals", "visible": False}]}, headers=mine
    )
    other = client.get(f"{LAYOUTS}/employee", headers=theirs).json()
    assert other == {"dashboard_type": "employee", "cards": [], "updated_at": None}
    # The manager arrangement is a separate row from the employee one.
    assert client.get(f"{LAYOUTS}/manager", headers=mine).json()["cards"] == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/payroll", {"cards": []}),
        ("/employee", {"cards": [{"id": "goals"}, {"id": "goals"}]}),
        ("/employee", {"cards": [{"id": "Bad Card"}]}),
        ("/employee", {"cards": [{"id": "goals", "extra": 1}]}),
        ("/employee", {"cards": [{"id": f"c{'x' * i}"} for i in range(41)]}),
    ],
)
def test_L3_bad_layouts_are_refused(
    client: TestClient, db: Session, company_a: TenantContext, path: str, body: dict
):
    _, headers = _person(db, company_a.company_id)
    assert client.put(f"{LAYOUTS}{path}", json=body, headers=headers).status_code == 422


# --- Calendar --------------------------------------------------------------


def test_C1_owner_creates_lists_edits_and_deletes(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, headers = _person(db, company_a.company_id)
    remind = (utcnow() + timedelta(hours=3)).replace(microsecond=0)
    created = _event(
        client,
        headers,
        title="  Team lunch  ",
        notes="Book a table",
        event_time="13:00:00",
        kind="meeting",
        remind_at=remind.isoformat(),
    )
    assert created["title"] == "Team lunch"
    assert created["event_time"] == "13:00:00"
    assert created["reminded_at"] is None
    assert [e["id"] for e in _range(client, headers)] == [created["id"]]

    patched = client.patch(
        f"{EVENTS}/{created['id']}", json={"title": "Lunch", "notes": None}, headers=headers
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "Lunch"
    assert patched.json()["notes"] is None
    assert patched.json()["kind"] == "meeting"

    assert client.delete(f"{EVENTS}/{created['id']}", headers=headers).status_code == 204
    assert _range(client, headers) == []
    assert client.delete(f"{EVENTS}/{created['id']}", headers=headers).status_code == 404


def test_C2_someone_elses_entry_is_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, owner = _person(db, company_a.company_id)
    _, colleague = _person(db, company_a.company_id)
    _, outsider = _person(db, company_b.company_id, UserRole.owner)
    entry = _event(client, owner)

    for headers in (colleague, outsider):
        assert _range(client, headers) == []
        url = f"{EVENTS}/{entry['id']}"
        assert client.patch(url, json={"title": "x"}, headers=headers).status_code == 404
        assert client.delete(url, headers=headers).status_code == 404
    assert [e["id"] for e in _range(client, owner)] == [entry["id"]]


def _notifications(db: Session, ctx: TenantContext, user_id: uuid.UUID) -> list[Notification]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    return list(
        db.scalars(
            select(Notification).where(
                Notification.user_id == user_id, Notification.type == "calendar_reminder"
            )
        )
    )


def test_C3_the_sweep_fires_a_due_reminder_once(
    client: TestClient, db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    user, headers = _person(db, company_a.company_id)
    user_id = user.id
    past = (utcnow() - timedelta(minutes=5)).isoformat()
    entry = _event(client, headers, kind="reminder", title="Pay rent", remind_at=past)
    monkeypatch.setattr(platform_tasks, "get_task_db_session", lambda: db)

    assert platform_tasks.sweep_calendar_reminders_task() == {"fired": 1}
    sent = _notifications(db, company_a, user_id)
    assert len(sent) == 1
    assert sent[0].title == "Reminder: Pay rent"
    assert sent[0].entity_id == uuid.UUID(entry["id"])
    assert sent[0].action_url == "/dashboard?space=my&tab=calendar"
    row = db.get(CalendarEvent, uuid.UUID(entry["id"]))
    assert row is not None and row.reminded_at is not None

    assert platform_tasks.sweep_calendar_reminders_task() == {"fired": 0}
    assert len(_notifications(db, company_a, user_id)) == 1


def test_C4_future_reminders_wait_and_a_new_time_rearms(
    client: TestClient, db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    user, headers = _person(db, company_a.company_id)
    user_id = user.id
    future = (utcnow() + timedelta(hours=1)).isoformat()
    entry = _event(client, headers, kind="reminder", remind_at=future)
    monkeypatch.setattr(platform_tasks, "get_task_db_session", lambda: db)
    assert platform_tasks.sweep_calendar_reminders_task() == {"fired": 0}

    past = (utcnow() - timedelta(minutes=1)).isoformat()
    client.patch(f"{EVENTS}/{entry['id']}", json={"remind_at": past}, headers=headers)
    assert platform_tasks.sweep_calendar_reminders_task() == {"fired": 1}

    # A fired reminder given a new time fires again at that time.
    again = client.patch(f"{EVENTS}/{entry['id']}", json={"remind_at": past}, headers=headers)
    assert again.json()["reminded_at"] is None
    assert platform_tasks.sweep_calendar_reminders_task() == {"fired": 1}
    assert len(_notifications(db, company_a, user_id)) == 2


def test_C5_reminders_lists_only_my_unfired_ones(
    client: TestClient, db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    _, mine = _person(db, company_a.company_id)
    _, theirs = _person(db, company_a.company_id)
    soon = _event(
        client, mine, kind="reminder", remind_at=(utcnow() + timedelta(hours=2)).isoformat()
    )
    _event(client, mine, kind="note")  # no reminder
    _event(client, mine, kind="reminder", remind_at=(utcnow() + timedelta(days=3)).isoformat())
    _event(client, theirs, kind="reminder", remind_at=(utcnow() + timedelta(hours=1)).isoformat())

    got = client.get(f"{EVENTS}/reminders", headers=mine)
    assert got.status_code == 200
    assert [e["id"] for e in got.json()] == [soon["id"]]


@pytest.mark.parametrize(
    "body",
    [
        {"title": "x", "event_date": "2026-01-01", "kind": "party"},
        {"title": " ", "event_date": "2026-01-01", "kind": "note"},
        {"title": "x", "event_date": "2026-01-01", "kind": "note", "remind_at": "2026-01-01T09:00"},
        {
            "title": "x",
            "event_date": "2026-01-01",
            "kind": "note",
            "owner_user_id": str(uuid.uuid4()),
        },
    ],
)
def test_C6_bad_entries_are_refused(
    client: TestClient, db: Session, company_a: TenantContext, body: dict
):
    _, headers = _person(db, company_a.company_id)
    assert client.post(EVENTS, json=body, headers=headers).status_code == 422


def test_C6_bad_ranges_are_refused(client: TestClient, db: Session, company_a: TenantContext):
    _, headers = _person(db, company_a.company_id)
    today = utcnow().date()
    reversed_range = {"from": today.isoformat(), "to": (today - timedelta(days=1)).isoformat()}
    too_long = {"from": today.isoformat(), "to": (today + timedelta(days=63)).isoformat()}
    assert client.get(EVENTS, params=reversed_range, headers=headers).status_code == 422
    assert client.get(EVENTS, params=too_long, headers=headers).status_code == 422


def test_C6_remind_at_is_stored_in_utc(client: TestClient, db: Session, company_a: TenantContext):
    _, headers = _person(db, company_a.company_id)
    entry = _event(client, headers, remind_at="2026-01-01T15:30:00+05:30")
    assert datetime.fromisoformat(entry["remind_at"]) == datetime(2026, 1, 1, 10, 0, tzinfo=UTC)


def test_A1_a_rejection_needs_a_reason():
    with pytest.raises(ValueError):
        ApprovalDecisionIn(approve=False)
    with pytest.raises(ValueError):
        ApprovalDecisionIn(approve=False, comment="   ")
    assert ApprovalDecisionIn(approve=False, comment="Wrong dates").comment == "Wrong dates"
    assert ApprovalDecisionIn(approve=True).comment is None
