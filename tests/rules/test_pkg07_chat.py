"""Package 7 — chat rebuild. Numbers follow the prompt's section 6. Test 11 (RLS) is in
tests/isolation/test_chat_lifecycle.py."""

import asyncio
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import event_stream
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.permissions import effective_permission
from app.core.security import create_access_token, hash_password
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session, elevate_tenant_context
from app.modules.chat.models import ChatAttachment, ChatMention, ChatMessage
from app.modules.chat.service import ChatService
from app.modules.hr.models import Department, Employee, EmploymentType, InvitationStatus
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import Notification
from tests.conftest import TenantContext

C = "/api/v1/chat"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class Person:
    def __init__(self, user: User, emp: Employee) -> None:
        self.user, self.emp = user, emp
        token = create_access_token(
            sub=str(user.id), company_id=str(user.company_id), role=user.role.value
        )
        self.h = {"Authorization": f"Bearer {token}"}


def _person(
    db: Session,
    cid: uuid.UUID,
    role: UserRole,
    dept_id: uuid.UUID | None = None,
    manager_id: uuid.UUID | None = None,
    avatar: str | None = None,
) -> Person:
    tag = uuid.uuid4().hex[:6]
    with elevate_tenant_context(db):
        user = User(
            company_id=cid,
            email=f"{role.value}-{tag}@chat.test",
            hashed_password=hash_password("Pass1234!"),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()
        emp = Employee(
            company_id=cid,
            user_id=user.id,
            employee_code=f"C{tag.upper()}",
            first_name="Chat",
            last_name=tag,
            email=user.email,
            hire_date=date(2024, 1, 1),
            employment_type=EmploymentType.full_time,
            invitation_status=InvitationStatus.activated,
            is_active=True,
            department_id=dept_id,
            reporting_manager_id=manager_id,
            avatar_url=avatar,
        )
        db.add(emp)
        db.commit()
        return Person(user, emp)


def _dept(db: Session, cid: uuid.UUID, name: str) -> Department:
    d = Department(company_id=cid, name=f"{name} {uuid.uuid4().hex[:4]}")
    db.add(d)
    db.commit()
    return d


@pytest.fixture
def pair(db: Session, company_a: TenantContext) -> dict:
    cid = company_a.company_id
    dept = _dept(db, cid, "Team")
    a = _person(db, cid, UserRole.employee, dept.id, avatar="/avatars/a.png")
    b = _person(db, cid, UserRole.employee, dept.id, avatar="/avatars/b.png")
    return {"cid": cid, "dept": dept, "a": a, "b": b}


def _thread(client: TestClient, frm: Person, to: Person) -> str:
    r = client.post(
        f"{C}/threads",
        json={"kind": "direct", "member_employee_ids": [str(to.emp.id)]},
        headers=frm.h,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _send(client: TestClient, p: Person, tid: str, body: str, **extra) -> dict:
    r = client.post(f"{C}/threads/{tid}/messages", json={"body": body, **extra}, headers=p.h)
    assert r.status_code == 201, r.text
    return r.json()


def _unread(client: TestClient, p: Person, tid: str) -> int:
    threads = client.get(f"{C}/threads", headers=p.h).json()
    return next(t["unread_count"] for t in threads if t["id"] == tid)


def test_1_message_with_attachment_is_stored_and_returned(client: TestClient, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    r = client.post(
        f"{C}/threads/{tid}/messages/upload",
        data={"body": "Here is the plan"},
        files=[("files", ("plan.png", PNG, "image/png"))],
        headers=pair["a"].h,
    )
    assert r.status_code == 201, r.text
    att = r.json()["attachments"]
    assert len(att) == 1 and att[0]["file_name"] == "plan.png"
    assert att[0]["mime_type"] == "image/png" and att[0]["size_bytes"] == len(PNG)

    msgs = client.get(f"{C}/threads/{tid}/messages", headers=pair["b"].h).json()
    assert msgs[-1]["body"] == "Here is the plan"
    assert msgs[-1]["attachments"][0]["id"] == att[0]["id"]

    link = client.get(f"/api/v1{att[0]['file_url']}", headers=pair["b"].h)
    assert link.status_code == 200, link.text
    url = link.json()["url"]
    assert "signature=" in url and att[0]["id"] not in url
    assert client.get(url).content == PNG


def test_1b_attachment_link_is_for_thread_members_only(client: TestClient, db: Session, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    r = client.post(
        f"{C}/threads/{tid}/messages/upload",
        data={"body": "x"},
        files=[("files", ("p.png", PNG, "image/png"))],
        headers=pair["a"].h,
    ).json()
    outsider = _person(db, pair["cid"], UserRole.hr_admin)
    att = r["attachments"][0]
    assert client.get(f"/api/v1{att['file_url']}", headers=outsider.h).status_code == 404
    # The generic file link does not open a chat file either, even for HR.
    fid = db.scalar(select(ChatAttachment.file_object_id).where(ChatAttachment.id == att["id"]))
    assert client.get(f"/api/v1/files/{fid}/url", headers=outsider.h).status_code == 404


def test_2_oversized_attachment_is_refused_naming_the_limit(client: TestClient, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    big = PNG + b"\x00" * (10 * 1024 * 1024)
    r = client.post(
        f"{C}/threads/{tid}/messages/upload",
        data={"body": "big"},
        files=[("files", ("big.png", big, "image/png"))],
        headers=pair["a"].h,
    )
    assert r.status_code == 422, r.text
    assert "10 MB" in r.text


@pytest.mark.parametrize(
    ("name", "data", "claimed"),
    [
        ("tool.exe", b"MZ\x90\x00" + b"\x00" * 32, "image/png"),
        ("fake.png", b"MZ\x90\x00" + b"\x00" * 32, "image/png"),
        ("notes.txt", b"plain text", "application/pdf"),
    ],
)
def test_3_disallowed_type_is_refused_even_when_the_client_lies(
    client: TestClient, pair: dict, name: str, data: bytes, claimed: str
):
    tid = _thread(client, pair["a"], pair["b"])
    r = client.post(
        f"{C}/threads/{tid}/messages/upload",
        data={"body": "x"},
        files=[("files", (name, data, claimed))],
        headers=pair["a"].h,
    )
    assert r.status_code == 422, r.text


def test_4_mention_creates_a_row_and_a_notification(client: TestClient, db: Session, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    msg = _send(client, pair["a"], tid, "@b look", mention_employee_ids=[str(pair["b"].emp.id)])
    assert msg["mention_employee_ids"] == [str(pair["b"].emp.id)]
    row = db.scalar(select(ChatMention).where(ChatMention.message_id == msg["id"]))
    assert row is not None and row.mentioned_employee_id == pair["b"].emp.id
    note = db.scalar(
        select(Notification).where(
            Notification.user_id == pair["b"].user.id, Notification.type == "chat_mention"
        )
    )
    assert note is not None
    assert "look" not in note.message  # the body never leaves the chat


def test_4b_mentioning_someone_outside_the_thread_is_refused(
    client: TestClient, db: Session, pair: dict
):
    tid = _thread(client, pair["a"], pair["b"])
    other = _person(db, pair["cid"], UserRole.employee, pair["dept"].id)
    r = client.post(
        f"{C}/threads/{tid}/messages",
        json={"body": "hi", "mention_employee_ids": [str(other.emp.id)]},
        headers=pair["a"].h,
    )
    assert r.status_code == 422


def test_5_an_own_scoped_employee_reaches_every_active_colleague_and_nobody_else(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    """B7 (Neha): chat is company-wide. Directory scope does not narrow it; another
    company's people are never reachable; a deactivated colleague is not offered."""
    stranger = _person(db, company_b.company_id, UserRole.employee)
    stranger_key = (str(stranger.emp.id), stranger.emp.last_name)
    # Setting up company B moved the shared test session to B; work as A from here.
    cid = company_a.company_id
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    home, far = _dept(db, cid, "Home"), _dept(db, cid, "Far")
    me = _person(db, cid, UserRole.employee, home.id)
    grant = effective_permission(db, company_id=cid, role=UserRole.employee, key="hr.employees")
    assert (grant.level, grant.scope) == (PermissionLevel.view, PermissionScope.own)

    boss_elsewhere = _person(db, cid, UserRole.manager, far.id)
    no_department = _person(db, cid, UserRole.employee)
    gone = _person(db, cid, UserRole.employee, far.id)
    with elevate_tenant_context(db):
        gone.emp.is_active = False
        db.commit()

    # Large companies: ask by name so the picker's page size cannot hide anyone.
    def found(key: tuple[str, str]) -> bool:
        emp_id, last_name = key
        r = client.get(f"{C}/people", params={"q": last_name}, headers=me.h)
        assert r.status_code == 200, r.text
        return emp_id in {x["employee_id"] for x in r.json()}

    def key_of(p: Person) -> tuple[str, str]:
        return (str(p.emp.id), p.emp.last_name)

    assert found(key_of(boss_elsewhere)) and found(key_of(no_department))
    assert not found(key_of(gone))
    assert not found(stranger_key)

    for colleague in (boss_elsewhere, no_department):
        r = client.post(
            f"{C}/threads",
            json={"kind": "direct", "member_employee_ids": [str(colleague.emp.id)]},
            headers=me.h,
        )
        assert r.status_code == 201, r.text
    r = client.post(
        f"{C}/threads",
        json={"kind": "direct", "member_employee_ids": [str(gone.emp.id)]},
        headers=me.h,
    )
    assert r.status_code == 403
    r = client.post(
        f"{C}/threads",
        json={"kind": "direct", "member_employee_ids": [stranger_key[0]]},
        headers=me.h,
    )
    assert r.status_code == 404


def test_6_unread_after_reading_part_and_all(client: TestClient, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    m1 = _send(client, pair["a"], tid, "one")
    _send(client, pair["a"], tid, "two")
    m3 = _send(client, pair["a"], tid, "three")
    assert _unread(client, pair["b"], tid) == 3
    r = client.post(f"{C}/threads/{tid}/read", json={"message_id": m1["id"]}, headers=pair["b"].h)
    assert r.json()["unread_count"] == 2
    assert _unread(client, pair["b"], tid) == 2
    client.post(f"{C}/threads/{tid}/read", json={"message_id": m3["id"]}, headers=pair["b"].h)
    assert _unread(client, pair["b"], tid) == 0
    assert _unread(client, pair["a"], tid) == 0  # your own messages are never unread


def test_7_reading_twice_changes_nothing(client: TestClient, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    m1 = _send(client, pair["a"], tid, "one")
    m2 = _send(client, pair["a"], tid, "two")
    _send(client, pair["a"], tid, "three")
    url = f"{C}/threads/{tid}/read"
    client.post(url, json={"message_id": m2["id"]}, headers=pair["b"].h)
    assert _unread(client, pair["b"], tid) == 1
    client.post(url, json={"message_id": m2["id"]}, headers=pair["b"].h)
    assert _unread(client, pair["b"], tid) == 1
    # Reading an older message again does not move the read point back.
    client.post(url, json={"message_id": m1["id"]}, headers=pair["b"].h)
    assert _unread(client, pair["b"], tid) == 1
    client.get(f"{C}/threads/{tid}/messages", headers=pair["b"].h)
    client.get(f"{C}/threads/{tid}/messages", headers=pair["b"].h)
    assert _unread(client, pair["b"], tid) == 0


def test_8_retention_keeps_one_day_inside_and_deletes_one_day_outside(
    client: TestClient, db: Session, pair: dict
):
    tid = _thread(client, pair["a"], pair["b"])
    old = client.post(
        f"{C}/threads/{tid}/messages/upload",
        data={"body": "old", "mention_employee_ids": [str(pair["b"].emp.id)]},
        files=[("files", ("old.png", PNG, "image/png"))],
        headers=pair["a"].h,
    ).json()
    young = _send(client, pair["a"], tid, "young")
    now = utcnow()
    db.get(ChatMessage, uuid.UUID(old["id"])).created_at = now - timedelta(days=366)
    db.get(ChatMessage, uuid.UUID(young["id"])).created_at = now - timedelta(days=364)
    db.commit()

    removed = ChatService(db).sweep_retention(pair["cid"])
    assert removed == {
        "retention_days": 365,
        "messages": 1,
        "attachments": 1,
        "mentions": 1,
        "files": 1,
    }
    db.expire_all()
    assert db.get(ChatMessage, uuid.UUID(old["id"])) is None
    assert db.get(ChatMessage, uuid.UUID(young["id"])) is not None
    assert db.scalar(select(ChatAttachment).where(ChatAttachment.message_id == old["id"])) is None
    assert db.scalar(select(ChatMention).where(ChatMention.message_id == old["id"])) is None


def test_8b_the_sweep_task_logs_what_it_removed(
    client: TestClient, db: Session, pair: dict, monkeypatch, caplog
):
    from app.workers.tasks import platform as tasks

    tid = _thread(client, pair["a"], pair["b"])
    old = _send(client, pair["a"], tid, "very old secret")
    db.get(ChatMessage, uuid.UUID(old["id"])).created_at = utcnow() - timedelta(days=400)
    db.commit()
    monkeypatch.setattr(tasks, "get_task_db_session", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    with caplog.at_level("INFO", logger="app"):
        totals = tasks.sweep_chat_retention_task()
    assert totals["messages"] >= 1
    swept = [r for r in caplog.records if r.message == "chat_retention_swept"]
    assert any(getattr(r, "company_id", None) == str(pair["cid"]) for r in swept)
    assert all("secret" not in r.getMessage() for r in caplog.records)


def test_9_edit_own_sets_edited_at_and_others_are_refused(client: TestClient, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    m = _send(client, pair["a"], tid, "frist")
    url = f"{C}/threads/{tid}/messages/{m['id']}"
    r = client.put(url, json={"body": "first"}, headers=pair["a"].h)
    assert r.status_code == 200 and r.json()["edited_at"] is not None
    assert r.json()["body"] == "first"
    assert client.put(url, json={"body": "hacked"}, headers=pair["b"].h).status_code == 403
    assert client.delete(url, headers=pair["b"].h).status_code == 403


def test_10_another_company_gets_404(
    client: TestClient, db: Session, pair: dict, company_b: TenantContext
):
    # Setting up company B moved the shared test session to B; read A's people as A.
    bind_tenant_to_session(db, company_id=pair["cid"], is_platform_admin=False)
    tid = _thread(client, pair["a"], pair["b"])
    m = client.post(
        f"{C}/threads/{tid}/messages/upload",
        data={"body": "x"},
        files=[("files", ("p.png", PNG, "image/png"))],
        headers=pair["a"].h,
    ).json()
    stranger = _person(db, company_b.company_id, UserRole.owner)
    assert client.get(f"{C}/threads/{tid}/messages", headers=stranger.h).status_code == 404
    assert client.post(f"{C}/threads/{tid}/read", json={}, headers=stranger.h).status_code == 404
    assert (
        client.post(
            f"{C}/threads/{tid}/messages", json={"body": "hi"}, headers=stranger.h
        ).status_code
        == 404
    )
    att = m["attachments"][0]
    assert client.get(f"/api/v1{att['file_url']}", headers=stranger.h).status_code == 404


def test_12_avatar_is_the_employee_profile_photo(client: TestClient, db: Session, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])
    _send(client, pair["a"], tid, "hello")
    msgs = client.get(f"{C}/threads/{tid}/messages", headers=pair["b"].h).json()
    assert msgs[-1]["sender_avatar_url"] == pair["a"].emp.avatar_url == "/avatars/a.png"
    members = client.get(f"{C}/threads", headers=pair["b"].h).json()[0]["members"]
    assert {m["avatar_url"] for m in members} == {"/avatars/a.png", "/avatars/b.png"}

    pair["a"].emp.avatar_visibility = "only_me"
    db.commit()
    msgs = client.get(f"{C}/threads/{tid}/messages", headers=pair["b"].h).json()
    assert msgs[-1]["sender_avatar_url"] is None


def test_13_a_new_message_is_pushed_to_the_recipients_stream(client: TestClient, pair: dict):
    tid = _thread(client, pair["a"], pair["b"])

    async def scenario() -> str:
        stream = event_stream.event_source(pair["cid"], pair["b"].emp.id, seconds=10, heartbeat=5)
        first = await stream.__anext__()
        assert first.startswith("retry:")
        await asyncio.to_thread(_send, client, pair["a"], tid, "ping")
        try:
            while True:
                frame = await asyncio.wait_for(stream.__anext__(), timeout=10)
                if frame.startswith("event: chat.message"):
                    return frame
        finally:
            await stream.aclose()

    frame = asyncio.run(scenario())
    assert f'"thread_id": "{tid}"' in frame
    assert f'"sender_name": "Chat {pair["a"].emp.last_name}"' in frame


def test_13b_the_stream_route_answers_with_event_stream(
    client: TestClient, pair: dict, monkeypatch
):
    original = event_stream.event_source

    async def short(company_id, employee_id, **_):
        async for frame in original(company_id, employee_id, seconds=0.2, heartbeat=0.1):
            yield frame

    monkeypatch.setattr(event_stream, "event_source", short)
    with client.stream("GET", f"{C}/stream", headers=pair["b"].h) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        assert "retry:" in r.read().decode()


@pytest.mark.parametrize(
    ("path", "kind", "limit"),
    [("messages/upload", "upload", 30), ("typing", "typing", 30)],
)
def test_limited_chat_route_returns_429(
    client: TestClient, limits_on, pair: dict, path: str, kind: str, limit: int
):
    tid = str(uuid.uuid4())  # not a thread: refused after the limiter counts it
    url = f"{C}/threads/{tid}/{path}"
    kwargs: dict = {"headers": pair["a"].h}
    if kind == "upload":
        kwargs["data"] = {"body": "x"}
        kwargs["files"] = [("files", ("p.png", PNG, "image/png"))]
    codes = [client.post(url, **kwargs).status_code for _ in range(limit + 2)]
    assert 429 in codes, sorted(set(codes))
    assert codes.index(429) == limit
