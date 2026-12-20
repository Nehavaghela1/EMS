"""9A G3: emoji survive the trip through chat, and previews never cut one in half.

A skin-tone emoji is two code points and a family emoji is several joined by
zero-width joiners. A preview cut at a fixed number of code points used to leave
half of one behind (a bare base, a lone modifier, or a dangling joiner).
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.identity.models import UserRole
from tests.conftest import TenantContext
from tests.rules.test_50_chat import _make_emp_user

T = "/api/v1/chat/threads"
THUMB_MEDIUM = "\U0001f44d\U0001f3fd"  # thumbs up + medium skin tone
FAMILY = "\U0001f468\u200d\U0001f469\u200d\U0001f467"  # man ZWJ woman ZWJ girl
ROCKET = "\U0001f680"  # one code point, two UTF-16 units


def _thread(client: TestClient, db: Session, ctx: TenantContext, code: str):
    _, h1 = _make_emp_user(db, ctx.company_id, f"{code}-1", role=UserRole.hr_admin)
    e2, _ = _make_emp_user(db, ctx.company_id, f"{code}-2")
    t = client.post(T, headers=h1, json={"kind": "direct", "member_employee_ids": [str(e2.id)]})
    assert t.status_code == 201, t.text
    return t.json()["id"], h1


def _preview(client: TestClient, headers, tid: str) -> str:
    rows = client.get(T, headers=headers).json()
    return next(r for r in rows if r["id"] == tid)["last_message_preview"]


def test_emoji_bodies_round_trip_unchanged(client: TestClient, db: Session, company_a):
    tid, h = _thread(client, db, company_a, "EM-R")
    body = f"Ship it {ROCKET} {THUMB_MEDIUM} {FAMILY} <b>&amp;</b>"
    res = client.post(f"{T}/{tid}/messages", headers=h, json={"body": body})
    assert res.status_code == 201, res.text
    assert res.json()["body"] == body
    listed = client.get(f"{T}/{tid}/messages", headers=h).json()
    assert listed[-1]["body"] == body


def test_preview_does_not_split_a_skin_tone_emoji(client: TestClient, db: Session, company_a):
    tid, h = _thread(client, db, company_a, "EM-S")
    body = "a" * 79 + THUMB_MEDIUM + " done"
    assert client.post(f"{T}/{tid}/messages", headers=h, json={"body": body}).status_code == 201
    preview = _preview(client, h, tid)
    # Either the whole emoji fits or none of it: never a bare thumb without its tone.
    assert preview in ("a" * 79, "a" * 79 + THUMB_MEDIUM)


def test_preview_does_not_split_a_joined_emoji(client: TestClient, db: Session, company_a):
    tid, h = _thread(client, db, company_a, "EM-F")
    body = "b" * 78 + FAMILY + " here"
    assert client.post(f"{T}/{tid}/messages", headers=h, json={"body": body}).status_code == 201
    preview = _preview(client, h, tid)
    assert preview == "b" * 78
    assert not preview.endswith("\u200d")
