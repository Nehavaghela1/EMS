import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext


def _make_emp_user(
    db: Session,
    company_id: uuid.UUID,
    code: str,
    role: UserRole = UserRole.employee,
    dept_id: uuid.UUID | None = None,
) -> tuple[Employee, dict[str, str]]:
    u = User(
        company_id=company_id,
        email=f"{code.lower()}@example.com",
        hashed_password="x",
        role=role,
        is_active=True,
    )
    db.add(u)
    db.flush()
    e = Employee(
        company_id=company_id,
        user_id=u.id,
        employee_code=code,
        first_name="Chat",
        last_name=code,
        email=u.email,
        hire_date=datetime.now(UTC).date(),
        department_id=dept_id,
    )
    db.add(e)
    db.commit()
    db.refresh(u)
    db.refresh(e)
    token = create_access_token(sub=str(u.id), company_id=str(company_id), role=role.value)
    return e, {"Authorization": f"Bearer {token}"}


def test_C1_C2_C4_C5_C6_C7_chat_flow(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    dept_id = uuid.UUID(
        client.post(
            "/api/v1/departments",
            json={"name": "Engineering"},
            headers=company_a.hr_headers,
        ).json()["id"]
    )

    e1, h1 = _make_emp_user(db, company_a.company_id, "CHAT-1", dept_id=dept_id)
    e2, h2 = _make_emp_user(db, company_a.company_id, "CHAT-2", dept_id=dept_id)
    _, h3 = _make_emp_user(db, company_a.company_id, "CHAT-3", dept_id=dept_id)
    _, hb = (None, company_b.hr_headers)

    # C5: starting a direct thread twice returns the same thread
    t1 = client.post(
        "/api/v1/chat/threads",
        json={"kind": "direct", "member_employee_ids": [str(e2.id)]},
        headers=h1,
    )
    assert t1.status_code == 201, t1.text
    t2 = client.post(
        "/api/v1/chat/threads",
        json={"kind": "direct", "member_employee_ids": [str(e1.id)]},
        headers=h2,
    )
    assert t2.status_code == 201
    assert t1.json()["id"] == t2.json()["id"]
    tid = t1.json()["id"]

    # C1: e1 sends message; non-member e3 gets 404
    m1 = client.post(
        f"/api/v1/chat/threads/{tid}/messages",
        json={"body": "Secret project note"},
        headers=h1,
    )
    assert m1.status_code == 201
    assert client.get(f"/api/v1/chat/threads/{tid}/messages", headers=h3).status_code == 404

    # C2: cross-tenant gets 404
    assert client.get(f"/api/v1/chat/threads/{tid}/messages", headers=hb).status_code == 404

    # C4: unread count is 0 for sender, 1 for receiver, 0 after reading
    assert client.get("/api/v1/chat/unread-count", headers=h1).json()["unread_count"] == 0
    assert client.get("/api/v1/chat/unread-count", headers=h2).json()["unread_count"] == 1
    msgs = client.get(f"/api/v1/chat/threads/{tid}/messages", headers=h2)
    assert msgs.status_code == 200
    assert len(msgs.json()) == 1
    assert client.get("/api/v1/chat/unread-count", headers=h2).json()["unread_count"] == 0

    # C6: e2 cannot edit e1's message (403); e1 can delete -> tombstone
    mid = m1.json()["id"]
    assert (
        client.put(
            f"/api/v1/chat/threads/{tid}/messages/{mid}",
            json={"body": "hacked"},
            headers=h2,
        ).status_code
        == 403
    )
    d = client.delete(f"/api/v1/chat/threads/{tid}/messages/{mid}", headers=h1)
    assert d.status_code == 200
    assert d.json()["is_deleted"] is True
    assert d.json()["body"] == "message deleted"

    # C7: no message body appears in any audit row
    logs = db.scalars(select(AuditLog).where(AuditLog.company_id == company_a.company_id)).all()
    for log in logs:
        assert "Secret project note" not in str(log.details or {})


def test_C3_scope_enforcement(client: TestClient, db: Session, company_a: TenantContext):
    d1_id = uuid.UUID(
        client.post(
            "/api/v1/departments",
            json={"name": "Dept One"},
            headers=company_a.hr_headers,
        ).json()["id"]
    )
    d2_id = uuid.UUID(
        client.post(
            "/api/v1/departments",
            json={"name": "Dept Two"},
            headers=company_a.hr_headers,
        ).json()["id"]
    )

    _, h1 = _make_emp_user(db, company_a.company_id, "SCOPE-1", dept_id=d1_id)
    e2, _ = _make_emp_user(db, company_a.company_id, "SCOPE-2", dept_id=d2_id)

    # B7 (Neha): chat is company-wide, so another department is reachable.
    r = client.post(
        "/api/v1/chat/threads",
        json={"kind": "direct", "member_employee_ids": [str(e2.id)]},
        headers=h1,
    )
    assert r.status_code == 201, r.text
