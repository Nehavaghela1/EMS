"""Package 9A G2 — group chats: create, add and remove members, leave.

The group's creator manages its members; any member may leave. When the creator
leaves, the longest-standing member takes over; when the last member leaves, the
group is closed. A direct chat's members never change. Another company's group,
and a group the caller is not in, are 404.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.identity.models import UserRole
from tests.conftest import TenantContext
from tests.rules.test_50_chat import _make_emp_user

T = "/api/v1/chat/threads"


def _people(db: Session, ctx: TenantContext, *codes: str):
    return [_make_emp_user(db, ctx.company_id, c, role=UserRole.hr_admin) for c in codes]


def _group(client: TestClient, headers, *member_ids, name="Launch crew") -> dict:
    res = client.post(
        T,
        headers=headers,
        json={"kind": "group", "name": name, "member_employee_ids": [str(m) for m in member_ids]},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _ids(thread: dict) -> set[str]:
    return set(thread["member_employee_ids"])


def test_the_creator_adds_and_removes_members(
    client: TestClient, db: Session, company_a: TenantContext
):
    (a, ha), (b, _), (c, hc), (d, _) = _people(db, company_a, "G-A", "G-B", "G-C", "G-D")
    group = _group(client, ha, b.id)
    assert group["created_by"] == str(a.id)
    assert group["name"] == "Launch crew"

    added = client.post(
        f"{T}/{group['id']}/members",
        headers=ha,
        json={"member_employee_ids": [str(c.id), str(d.id)]},
    )
    assert added.status_code == 200, added.text
    assert _ids(added.json()) == {str(a.id), str(b.id), str(c.id), str(d.id)}

    removed = client.delete(f"{T}/{group['id']}/members/{d.id}", headers=ha)
    assert removed.status_code == 200, removed.text
    assert _ids(removed.json()) == {str(a.id), str(b.id), str(c.id)}

    # Re-adding someone removed earlier works.
    again = client.post(
        f"{T}/{group['id']}/members", headers=ha, json={"member_employee_ids": [str(d.id)]}
    )
    assert again.status_code == 200 and str(d.id) in _ids(again.json())

    # A member who is not the creator cannot manage members.
    refused = client.delete(f"{T}/{group['id']}/members/{b.id}", headers=hc)
    assert refused.status_code == 403


def test_leaving_passes_the_group_on_and_the_last_leaver_closes_it(
    client: TestClient, db: Session, company_a: TenantContext
):
    (a, ha), (b, hb) = _people(db, company_a, "L-A", "L-B")
    group = _group(client, ha, b.id)

    assert client.post(f"{T}/{group['id']}/leave", headers=ha).status_code == 204
    # The leaver no longer sees it; the remaining member now manages it.
    assert group["id"] not in [t["id"] for t in client.get(T, headers=ha).json()]
    left = next(t for t in client.get(T, headers=hb).json() if t["id"] == group["id"])
    assert left["created_by"] == str(b.id)
    assert _ids(left) == {str(b.id)}

    assert client.post(f"{T}/{group['id']}/leave", headers=hb).status_code == 204
    assert group["id"] not in [t["id"] for t in client.get(T, headers=hb).json()]


def test_a_direct_chat_has_no_member_changes(
    client: TestClient, db: Session, company_a: TenantContext
):
    (a, ha), (b, _), (c, _) = _people(db, company_a, "D-A", "D-B", "D-C")
    direct = client.post(T, headers=ha, json={"kind": "direct", "member_employee_ids": [str(b.id)]})
    assert direct.status_code == 201
    tid = direct.json()["id"]
    assert (
        client.post(
            f"{T}/{tid}/members", headers=ha, json={"member_employee_ids": [str(c.id)]}
        ).status_code
        == 409
    )
    assert client.post(f"{T}/{tid}/leave", headers=ha).status_code == 409


def test_outsiders_and_other_companies_get_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    # company_b was built last; one company A request binds the session back to A
    # before its people are added (the same as test_50_chat).
    assert client.get("/api/v1/departments", headers=company_a.hr_headers).status_code == 200
    (a, ha), (b, _), (_, h_out) = _people(db, company_a, "O-A", "O-B", "O-C")
    h_other = company_b.hr_headers
    b_id = str(b.id)
    group = _group(client, ha, b.id)
    for headers in (h_out, h_other):
        assert client.post(f"{T}/{group['id']}/leave", headers=headers).status_code == 404
        assert (
            client.post(
                f"{T}/{group['id']}/members",
                headers=headers,
                json={"member_employee_ids": [b_id]},
            ).status_code
            == 404
        )
    # Someone the manager cannot see (RLS hides other companies' people) is unknown: 404.
    res = client.post(
        f"{T}/{group['id']}/members", headers=ha, json={"member_employee_ids": [str(uuid.uuid4())]}
    )
    assert res.status_code == 404
