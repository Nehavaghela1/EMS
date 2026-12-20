"""9A H6: email fallback for reminders.

E1  A reminder set more than an hour ahead has email on by default; one set closer
    has it off. The person may choose either way, and the choice is kept.
E2  When the sweep fires a reminder with email on, one email goes to its owner, after
    the commit; a second sweep sends nothing. With email off, none is sent.
"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.workers.tasks import platform as platform_tasks
from tests.conftest import TenantContext
from tests.rules.test_ui03_calendar_and_layouts import EVENTS, _event, _person


class _Outbox:
    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def delay(self, **kwargs: str) -> None:
        self.sent.append(kwargs)


def test_E1_default_is_on_only_for_reminders_over_an_hour_away(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _person(db, company_a.company_id)
    far = _event(client, h, kind="reminder", remind_at=(utcnow() + timedelta(hours=3)).isoformat())
    near = _event(
        client, h, kind="reminder", remind_at=(utcnow() + timedelta(minutes=20)).isoformat()
    )
    none = _event(client, h, kind="note")
    assert far["email_fallback"] is True
    assert near["email_fallback"] is False
    assert none["email_fallback"] is False

    chosen = _event(
        client,
        h,
        kind="reminder",
        remind_at=(utcnow() + timedelta(minutes=20)).isoformat(),
        email_fallback=True,
    )
    assert chosen["email_fallback"] is True
    off = client.patch(f"{EVENTS}/{far['id']}", json={"email_fallback": False}, headers=h)
    assert off.status_code == 200, off.text
    assert off.json()["email_fallback"] is False


def test_E2_the_sweep_emails_once_and_only_when_on(
    client: TestClient, db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    user, h = _person(db, company_a.company_id)
    email = user.email
    past = (utcnow() - timedelta(minutes=2)).isoformat()
    _event(client, h, kind="reminder", title="Board pack", remind_at=past, email_fallback=True)
    _event(client, h, kind="reminder", title="Quiet one", remind_at=past, email_fallback=False)
    outbox = _Outbox()
    monkeypatch.setattr(platform_tasks, "send_email_task", outbox)
    monkeypatch.setattr(platform_tasks, "get_task_db_session", lambda: db)

    assert platform_tasks.sweep_calendar_reminders_task() == {"fired": 2}
    assert len(outbox.sent) == 1
    assert outbox.sent[0]["to"] == email
    assert "Board pack" in outbox.sent[0]["subject"]
    assert "Quiet one" not in str(outbox.sent)

    assert platform_tasks.sweep_calendar_reminders_task() == {"fired": 0}
    assert len(outbox.sent) == 1
