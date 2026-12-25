"""Package 23, boxes 16 (Notifications), 17 (Documents and templates), 18 (Chat).

N1 ``in_quiet_hours``: same-day and overnight windows, start = end is empty, the days
   rule (every day / working days / weekends all day), on the person's own clock.
N2 ``GET /notifications/quiet-hours`` resolves the caller's own time zone: a person
   override of ``locale.timezone`` wins over the company's, so the same instant is quiet
   for one person and not for another (S10, Rule 13).
N3 The read-notification sweep keeps each company's ``read_retention_days``.
D1 ``numbering_period`` / ``format_reference`` / ``next_sequence``: never, yearly,
   monthly; padding; a number that outgrows its digits.
D2 An issued letter gets the next reference in its series, printed on the PDF; numbering
   off leaves it empty; a new series starts again at 1.
C1 ``chat.group_creation`` decides who may start a group; direct chats stay open.
C2 Edit and delete windows: never, a time after sending, any time.
C3 ``chat.allowed_themes``: only offered backgrounds can be chosen and are listed; a
   background taken off the list shows as plain.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.numbering import format_reference, next_sequence, numbering_period
from app.core.quiet_hours import in_quiet_hours
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session, elevate_tenant_context
from app.modules.chat.models import ChatMessage
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import Notification
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_4_3_profile_changes import _headers
from tests.rules.test_pkg07_chat import C, _dept, _person, _send, _thread
from tests.settings_helpers import set_company_setting

BASE = "/api/v1/companies/me/settings"
LETTERS = "/api/v1/letters"
WEEKEND = [6, 7]


def _ok(resp, status: int = 200) -> Any:
    assert resp.status_code == status, resp.text
    return resp.json()


# ------------------------------------------------------------------------------ N1


def _at(day: date, hh: int, mm: int, tz: str = "UTC") -> datetime:
    from zoneinfo import ZoneInfo

    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=ZoneInfo(tz))


MON, SAT, SUN = date(2027, 1, 4), date(2027, 1, 9), date(2027, 1, 10)


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (_at(MON, 20, 59), False),
        (_at(MON, 21, 0), True),
        (_at(MON, 23, 59), True),
        (_at(MON + timedelta(days=1), 0, 0), True),
        (_at(MON + timedelta(days=1), 6, 59), True),
        (_at(MON + timedelta(days=1), 7, 0), False),
        (_at(MON, 12, 0), False),
    ],
)
def test_N1_overnight_window(moment: datetime, expected: bool):
    assert in_quiet_hours(moment, "UTC", "21:00", "07:00", "every_day", WEEKEND) is expected


def test_N1_same_day_window_and_empty_window():
    assert in_quiet_hours(_at(MON, 13, 30), "UTC", "13:00", "14:00", "every_day", WEEKEND)
    assert not in_quiet_hours(_at(MON, 14, 0), "UTC", "13:00", "14:00", "every_day", WEEKEND)
    assert not in_quiet_hours(_at(MON, 12, 59), "UTC", "13:00", "14:00", "every_day", WEEKEND)
    assert not in_quiet_hours(_at(MON, 22, 0), "UTC", "21:00", "21:00", "every_day", WEEKEND)


def test_N1_days_rule():
    # Saturday night belongs to Saturday (a weekend day) and its early morning to it too.
    sat_night, sun_morning = _at(SAT, 22, 0), _at(SUN, 6, 0)
    fri_night_into_sat = _at(SAT, 6, 0)  # belongs to Friday evening, a working day
    assert in_quiet_hours(sat_night, "UTC", "21:00", "07:00", "every_day", WEEKEND)
    assert not in_quiet_hours(sat_night, "UTC", "21:00", "07:00", "working_days", WEEKEND)
    assert not in_quiet_hours(sun_morning, "UTC", "21:00", "07:00", "working_days", WEEKEND)
    assert in_quiet_hours(fri_night_into_sat, "UTC", "21:00", "07:00", "working_days", WEEKEND)
    # Weekends all day: a Sunday noon is quiet; a Monday noon is not.
    rule = "working_days_and_weekends_all_day"
    assert in_quiet_hours(_at(SUN, 12, 0), "UTC", "21:00", "07:00", rule, WEEKEND)
    assert not in_quiet_hours(_at(MON, 12, 0), "UTC", "21:00", "07:00", rule, WEEKEND)


def test_N1_judged_on_the_persons_own_clock():
    instant = datetime(2027, 1, 4, 16, 0, tzinfo=UTC)  # 21:30 in Kolkata, 16:00 in London
    assert in_quiet_hours(instant, "Asia/Kolkata", "21:00", "07:00", "every_day", WEEKEND)
    assert not in_quiet_hours(instant, "Europe/London", "21:00", "07:00", "every_day", WEEKEND)
    naive = datetime(2027, 1, 4, 16, 0)  # read as UTC
    assert in_quiet_hours(naive, "Asia/Kolkata", "21:00", "07:00", "every_day", WEEKEND)


# ------------------------------------------------------------------------------ N2


def test_N2_quiet_hours_follow_each_persons_own_timezone(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    emp, user = _emp(client, db, company_a, UserRole.employee, first_name="Tara")
    me = _headers(user, company_a)
    off = _ok(client.get("/api/v1/notifications/quiet-hours", headers=me))
    assert off == {
        "enabled": False,
        "active": False,
        "timezone": "Asia/Kolkata",
        "start": None,
        "end": None,
        "days": None,
    }
    set_company_setting(db, company_a.company_id, notifications__quiet_hours_enabled=True)
    _ok(
        client.post(
            f"{BASE}/locale.timezone/overrides",
            json={"scope_type": "employee", "scope_value": str(emp.id), "value": "Europe/London"},
            headers=h,
        )
    )
    instant = datetime(2027, 1, 4, 16, 0, tzinfo=UTC)  # 21:30 Kolkata, 16:00 London
    with patch("app.modules.platform.service.utcnow", return_value=instant):
        mine = _ok(client.get("/api/v1/notifications/quiet-hours", headers=me))
        hr = _ok(client.get("/api/v1/notifications/quiet-hours", headers=h))
    assert mine["timezone"] == "Europe/London" and mine["active"] is False
    assert hr["timezone"] == "Asia/Kolkata" and hr["active"] is True
    assert (mine["start"], mine["end"], mine["days"]) == ("21:00", "07:00", "every_day")


def test_N2_route_is_rate_limited(client: TestClient, company_a: TenantContext, limits_on):
    url = "/api/v1/notifications/quiet-hours"
    codes = [client.get(url, headers=company_a.hr_headers).status_code for _ in range(61)]
    assert codes[-1] == 429 and set(codes[:60]) == {200}


# ------------------------------------------------------------------------------ N3


def test_N3_read_notifications_kept_per_company(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    from app.workers.tasks import platform as platform_tasks

    set_company_setting(db, company_a.company_id, notifications__read_retention_days="30")
    old = utcnow() - timedelta(days=45)
    ids: dict[str, uuid.UUID] = {}
    for tag, ctx in (("a", company_a), ("b", company_b)):
        with elevate_tenant_context(db):
            user = db.scalar(select(User).where(User.company_id == ctx.company_id).limit(1))
            assert user is not None
            row = Notification(
                company_id=ctx.company_id,
                user_id=user.id,
                type="leave_approved",
                title="t",
                message="m",
                is_read=True,
                read_at=old,
            )
            db.add(row)
            db.commit()
            ids[tag] = row.id
    with patch.object(platform_tasks, "get_task_db_session", return_value=db):
        with patch.object(db, "close"):
            platform_tasks.cleanup_old_notifications_task()
    with elevate_tenant_context(db):
        left = set(db.scalars(select(Notification.id).where(Notification.id.in_(ids.values()))))
    # 45 days old: past company A's 30 days, inside company B's default 90.
    assert left == {ids["b"]}


# ------------------------------------------------------------------------------ D1


def test_D1_periods_and_references():
    day = date(2027, 3, 9)
    assert numbering_period("never", day) == ""
    assert numbering_period("yearly", day) == "2027"
    assert numbering_period("monthly", day) == "2027-03"
    with pytest.raises(ValueError):
        numbering_period("weekly", day)
    assert next_sequence(None) == 1 and next_sequence(0) == 1 and next_sequence(41) == 42
    assert format_reference("LTR", "", 7, 4) == "LTR-0007"
    assert format_reference("HR/LTR", "2027", 12, 3) == "HR/LTR-2027-012"
    assert format_reference("LTR", "2027-03", 1000, 3) == "LTR-2027-03-1000"


# ------------------------------------------------------------------------------ D2


def _issue_one(client: TestClient, db: Session, ctx: TenantContext) -> dict:
    _, user = _emp(client, db, ctx, UserRole.employee, first_name="Nia")
    h = _headers(user, ctx)
    req = _ok(
        client.post(LETTERS, headers=h, json={"letter_type": "bonafide", "purpose": "x"}), 201
    )
    return _ok(client.post(f"{LETTERS}/requests/{req['id']}/issue", headers=ctx.hr_headers))


def test_D2_issued_letters_are_numbered_in_their_series(
    client: TestClient, db: Session, company_a: TenantContext
):
    assert _issue_one(client, db, company_a)["reference_number"] is None  # numbering off
    set_company_setting(
        db,
        company_a.company_id,
        documents__letter_numbering=True,
        documents__letter_number_prefix="HR/L",
        documents__letter_number_reset="yearly",
        documents__letter_number_digits="3",
    )
    year = utcnow().year
    first = _issue_one(client, db, company_a)
    second = _issue_one(client, db, company_a)
    assert first["reference_number"] == f"HR/L-{year}-001"
    assert second["reference_number"] == f"HR/L-{year}-002"
    pdf = client.get(f"{LETTERS}/{second['id']}/pdf", headers=company_a.hr_headers)
    assert pdf.status_code == 200
    # A new prefix is a new series: it starts again at 1.
    set_company_setting(db, company_a.company_id, documents__letter_number_prefix="REF")
    assert _issue_one(client, db, company_a)["reference_number"] == f"REF-{year}-001"
    # Monthly: the month joins the period, and that series starts at 1 too.
    set_company_setting(db, company_a.company_id, documents__letter_number_reset="monthly")
    month = f"{utcnow().month:02d}"
    assert _issue_one(client, db, company_a)["reference_number"] == f"REF-{year}-{month}-001"


# ------------------------------------------------------------------------------ C1-C3


@pytest.fixture
def people(db: Session, company_a: TenantContext) -> dict:
    cid = company_a.company_id
    dept = _dept(db, cid, "Crew").id
    return {
        "cid": cid,
        "worker": _person(db, cid, UserRole.employee, dept),
        "peer": _person(db, cid, UserRole.employee, dept),
        "manager": _person(db, cid, UserRole.manager, dept),
        "hr": _person(db, cid, UserRole.hr_admin, dept),
    }


def _group(client: TestClient, by, members) -> int:
    return client.post(
        f"{C}/threads",
        json={
            "kind": "group",
            "name": "Crew",
            "member_employee_ids": [str(m.emp.id) for m in members],
        },
        headers=by.h,
    ).status_code


def test_C1_who_may_start_a_group(client: TestClient, db: Session, people: dict):
    w, p, m, hr = people["worker"], people["peer"], people["manager"], people["hr"]
    assert _group(client, w, [p]) == 201  # everyone, by default
    set_company_setting(db, people["cid"], chat__group_creation="managers_and_hr")
    assert _group(client, w, [p]) == 403
    assert _group(client, m, [p]) == 201
    set_company_setting(db, people["cid"], chat__group_creation="hr_only")
    assert _group(client, m, [p]) == 403
    assert _group(client, hr, [p]) == 201
    # A direct chat is not a group: still open to everyone.
    assert _thread(client, w, p)


def test_C2_edit_and_delete_windows(client: TestClient, db: Session, people: dict):
    w, p = people["worker"], people["peer"]
    tid = _thread(client, w, p)
    msg = _send(client, w, tid, "hello")
    url = f"{C}/threads/{tid}/messages/{msg['id']}"
    set_company_setting(db, people["cid"], chat__edit_window_minutes="never")
    assert client.put(url, json={"body": "hi"}, headers=w.h).status_code == 403
    set_company_setting(db, people["cid"], chat__edit_window_minutes="15")
    assert client.put(url, json={"body": "hi"}, headers=w.h).status_code == 200
    # Sixteen minutes later the window is closed, for editing and (at 15) deleting.
    bind_tenant_to_session(db, company_id=people["cid"], is_platform_admin=False)
    row = db.get(ChatMessage, uuid.UUID(msg["id"]))
    assert row is not None
    row.created_at = utcnow() - timedelta(minutes=16)
    db.commit()
    assert client.put(url, json={"body": "late"}, headers=w.h).status_code == 403
    set_company_setting(db, people["cid"], chat__delete_window_minutes="15")
    assert client.delete(url, headers=w.h).status_code == 403
    set_company_setting(db, people["cid"], chat__delete_window_minutes="20")
    assert client.delete(url, headers=w.h).status_code == 200


def test_C3_only_offered_backgrounds(client: TestClient, db: Session, people: dict):
    w = people["worker"]
    assert _ok(client.put(f"{C}/settings", json={"theme": "dusk"}, headers=w.h))["theme"] == "dusk"
    set_company_setting(db, people["cid"], chat__allowed_themes=["mint"])
    mine = _ok(client.get(f"{C}/settings", headers=w.h))
    assert mine == {"theme": "plain", "available_themes": ["plain", "mint"]}
    assert client.put(f"{C}/settings", json={"theme": "dusk"}, headers=w.h).status_code == 422
    assert _ok(client.put(f"{C}/settings", json={"theme": "mint"}, headers=w.h))["theme"] == "mint"
    assert (
        _ok(client.put(f"{C}/settings", json={"theme": "plain"}, headers=w.h))["theme"] == "plain"
    )


def test_D2_each_company_has_its_own_series(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    year = utcnow().year
    for ctx in (company_a, company_b):
        set_company_setting(
            db,
            ctx.company_id,
            documents__letter_numbering=True,
            documents__letter_number_reset="yearly",
        )
    assert _issue_one(client, db, company_a)["reference_number"] == f"LTR-{year}-0001"
    assert _issue_one(client, db, company_a)["reference_number"] == f"LTR-{year}-0002"
    # Company B's series is its own: A's letters never move it, and the same number in
    # two companies is no clash.
    b_first = _issue_one(client, db, company_b)
    assert b_first["reference_number"] == f"LTR-{year}-0001"
    # A's letter is not B's to read.
    assert (
        client.get(f"{LETTERS}/{b_first['id']}/pdf", headers=company_a.hr_headers).status_code
        == 404
    )


# ------------------------------------------------------------------------------ I1


def test_I1_another_companys_value_override_and_history(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Package 23 keys use the one settings engine: another tenant's value, override and
    history entry are invisible, and its override cannot be removed (404)."""
    key = "notifications.quiet_hours_enabled"
    b = company_b.hr_headers
    emp_b, _ = _emp(client, db, company_b, UserRole.employee, first_name="Bo")
    b_emp = str(emp_b.id)
    _ok(client.put(f"{BASE}/{key}", json={"value": True}, headers=b))
    made = _ok(
        client.post(
            f"{BASE}/{key}/overrides",
            json={"scope_type": "employee", "scope_value": b_emp, "value": False},
            headers=b,
        )
    )
    b_id = made["overrides"][0]["id"]

    a = company_a.hr_headers
    mine = {s["key"]: s for s in _ok(client.get(BASE, headers=a))["settings"]}
    assert mine[key]["source"] == "default" and mine[key]["value"] is False
    assert _ok(client.get(f"{BASE}/{key}/overrides", headers=a))["overrides"] == []
    assert client.delete(f"{BASE}/{key}/overrides/{b_id}", headers=a).status_code == 404
    assert _ok(client.get(f"{BASE}/{key}/history", headers=a))["entries"] == []
    effective = client.get(f"{BASE}/{key}/effective", params={"employee_id": b_emp}, headers=a)
    assert effective.status_code == 404
    pointed = client.post(
        f"{BASE}/{key}/overrides",
        json={"scope_type": "employee", "scope_value": b_emp, "value": True},
        headers=a,
    )
    assert pointed.status_code in (404, 422)
    still = _ok(client.get(f"{BASE}/{key}/overrides", headers=b))
    assert [o["id"] for o in still["overrides"]] == [b_id]
