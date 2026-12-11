"""Package 1.10 — the small read routes behind the screens batch.

S1  Sessions: you see your own signed-in devices (live refresh tokens only), the one
    the request came from is marked current, and never the token itself.
S2  Signing one out revokes it and is audited; someone else's or an unknown id is 404,
    and a signed-out session cannot refresh.
O1  Org chart: every active person with who they report to; no email, code or personal
    data; a manager who has left is dropped so the person shows at the top; another
    company's people never show. Any company role may see it; super admin may not.
P1  Probation history: HR sees anyone's, newest first; a manager only their reports'
    (others 404); an employee is refused; another company's employee is 404.
R1  The new routes are rate limited with a clean 429.
"""

import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee, EmploymentType, ProbationDecision
from app.modules.identity.models import RefreshToken, User, UserRole
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext

PASSWORD = "CorrectPassword123!"


def _user(db: Session, company_id: uuid.UUID, role: UserRole = UserRole.employee) -> User:
    user = User(
        company_id=company_id,
        email=f"s-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password(PASSWORD),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    return user


def _headers(user: User) -> dict[str, str]:
    token = create_access_token(
        sub=str(user.id), company_id=str(user.company_id), role=user.role.value
    )
    return {"Authorization": f"Bearer {token}"}


def _employee(
    db: Session,
    company_id: uuid.UUID,
    first: str,
    *,
    manager: Employee | None = None,
    user: User | None = None,
    active: bool = True,
) -> Employee:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    emp = Employee(
        company_id=company_id,
        user_id=user.id if user else None,
        employee_code=f"OC-{uuid.uuid4().hex[:6]}",
        first_name=first,
        last_name="Test",
        email=f"oc-{uuid.uuid4().hex[:6]}@example.com",
        employment_type=EmploymentType.full_time,
        hire_date=date(2025, 1, 1),
        position=f"{first} role",
        reporting_manager_id=manager.id if manager else None,
        is_active=active,
    )
    db.add(emp)
    db.commit()
    # Load it now, under its own company, and detach it: a later read under another
    # company's tenant binding would not see the row.
    db.refresh(emp)
    db.expunge(emp)
    return emp


# --- sessions ----------------------------------------------------------------


def _sign_in(client: TestClient, user: User, agent: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": PASSWORD},
        headers={"user-agent": agent},
    )
    assert resp.status_code == 200, resp.text
    return resp.cookies["refresh_token"]


def test_S1_own_sessions_only(client: TestClient, db: Session, company_a: TenantContext):
    me = _user(db, company_a.company_id)
    other = _user(db, company_a.company_id)
    _sign_in(client, other, "OtherBrowser")
    _sign_in(client, me, "Laptop")
    phone = _sign_in(client, me, "Phone")
    client.cookies.clear()
    client.cookies.set("refresh_token", phone, path="/api/v1/auth")

    resp = client.get("/api/v1/auth/sessions", headers=_headers(me))
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    # (Both sign-ins share one test transaction, so their times are equal: no order check.)
    assert {r["device_info"]: r["current"] for r in rows} == {"Phone": True, "Laptop": False}
    assert set(rows[0]) == {
        "id",
        "device_info",
        "ip_address",
        "signed_in_at",
        "expires_at",
        "current",
    }
    assert phone not in resp.text

    # An expired or revoked token is not a session.
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    laptop_id = next(r["id"] for r in rows if r["device_info"] == "Laptop")
    laptop = db.get(RefreshToken, uuid.UUID(laptop_id))
    laptop.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    rows = client.get("/api/v1/auth/sessions", headers=_headers(me)).json()
    assert [r["device_info"] for r in rows] == ["Phone"]


def test_S2_sign_out_one(client: TestClient, db: Session, company_a: TenantContext):
    me = _user(db, company_a.company_id)
    other = _user(db, company_a.company_id)
    laptop = _sign_in(client, me, "Laptop")
    _sign_in(client, other, "OtherBrowser")
    client.cookies.clear()
    rows = client.get("/api/v1/auth/sessions", headers=_headers(me)).json()
    theirs = client.get("/api/v1/auth/sessions", headers=_headers(other)).json()

    url = "/api/v1/auth/sessions/{}"
    assert client.delete(url.format(theirs[0]["id"]), headers=_headers(me)).status_code == 404
    assert client.delete(url.format(uuid.uuid4()), headers=_headers(me)).status_code == 404
    assert client.delete(url.format(rows[0]["id"]), headers=_headers(me)).status_code == 204
    assert client.delete(url.format(rows[0]["id"]), headers=_headers(me)).status_code == 404
    assert client.get("/api/v1/auth/sessions", headers=_headers(me)).json() == []
    assert len(client.get("/api/v1/auth/sessions", headers=_headers(other)).json()) == 1

    client.cookies.set("refresh_token", laptop, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    audits = db.scalars(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id, AuditLog.action == "SESSION_SIGNED_OUT"
        )
    ).all()
    assert len(audits) == 1 and audits[0].details == {"session_id": rows[0]["id"]}


# --- org chart -----------------------------------------------------------------


def test_O1_org_chart(
    client: TestClient,
    db: Session,
    company_a: TenantContext,
    company_b: TenantContext,
    super_admin_headers,
):
    boss = _employee(db, company_a.company_id, "Boss")
    lead = _employee(db, company_a.company_id, "Lead", manager=boss)
    dev = _employee(db, company_a.company_id, "Dev", manager=lead)
    gone = _employee(db, company_a.company_id, "Gone", active=False)
    orphan = _employee(db, company_a.company_id, "Orphan", manager=gone)
    _employee(db, company_b.company_id, "Stranger")

    for headers in (
        company_a.hr_headers,
        company_a.manager_headers,
        company_a.employee_headers,
    ):
        resp = client.get("/api/v1/employees/org-chart", headers=headers)
        assert resp.status_code == 200, resp.text
    people = {p["name"]: p for p in resp.json()}
    assert "Gone Test" not in people and "Stranger Test" not in people
    assert people["Dev Test"]["reporting_manager_id"] == str(lead.id)
    assert people["Lead Test"]["reporting_manager_id"] == str(boss.id)
    assert people["Boss Test"]["reporting_manager_id"] is None
    assert people["Orphan Test"]["reporting_manager_id"] is None
    assert people["Dev Test"] == {
        "id": str(dev.id),
        "name": "Dev Test",
        "position": "Dev role",
        "department": None,
        "reporting_manager_id": str(lead.id),
    }
    assert str(orphan.id) == people["Orphan Test"]["id"]
    assert client.get("/api/v1/employees/org-chart", headers=super_admin_headers).status_code == 403


# --- probation history ---------------------------------------------------------


def _decision(db: Session, emp: Employee, outcome: str, days_ago: int, by: uuid.UUID) -> None:
    bind_tenant_to_session(db, company_id=emp.company_id, is_platform_admin=False)
    db.add(
        ProbationDecision(
            company_id=emp.company_id,
            employee_id=emp.id,
            outcome=outcome,
            previous_end_date=date(2025, 6, 30),
            new_end_date=date(2025, 9, 30) if outcome == "extended" else None,
            reason="More time" if outcome == "extended" else None,
            decided_by=by,
            decided_at=utcnow() - timedelta(days=days_ago),
        )
    )
    db.commit()


def test_P1_probation_history(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    hr = _user(db, company_a.company_id, UserRole.hr_admin)
    mgr_user = _user(db, company_a.company_id, UserRole.manager)
    mgr = _employee(db, company_a.company_id, "Mgr", user=mgr_user)
    report = _employee(db, company_a.company_id, "Report", manager=mgr)
    stranger = _employee(db, company_a.company_id, "NotMine")
    _decision(db, report, "extended", 60, hr.id)
    _decision(db, report, "confirmed", 5, hr.id)
    _decision(db, stranger, "confirmed", 5, hr.id)
    other = _employee(db, company_b.company_id, "Other")
    _decision(db, other, "confirmed", 5, hr.id)

    url = "/api/v1/employees/{}/probation-decisions"
    resp = client.get(url.format(report.id), headers=_headers(hr))
    assert resp.status_code == 200, resp.text
    assert [d["outcome"] for d in resp.json()] == ["confirmed", "extended"]
    assert resp.json()[1]["reason"] == "More time"

    assert client.get(url.format(report.id), headers=_headers(mgr_user)).status_code == 200
    assert client.get(url.format(stranger.id), headers=_headers(mgr_user)).status_code == 404
    assert client.get(url.format(other.id), headers=_headers(hr)).status_code == 404
    assert client.get(url.format(uuid.uuid4()), headers=_headers(hr)).status_code == 404
    assert client.get(url.format(report.id), headers=company_a.employee_headers).status_code == 403


ROUTES = [
    ("GET", "/api/v1/auth/sessions", 60),
    ("DELETE", f"/api/v1/auth/sessions/{uuid.uuid4()}", 30),
    ("GET", "/api/v1/employees/org-chart", 30),
    ("GET", f"/api/v1/employees/{uuid.uuid4()}/probation-decisions", 60),
]


@pytest.mark.parametrize(("method", "path", "limit"), ROUTES)
def test_R1_rate_limited(
    client: TestClient, limits_on, company_a: TenantContext, method: str, path: str, limit: int
):
    codes = [
        client.request(method, path, headers=company_a.hr_headers).status_code
        for _ in range(limit + 2)
    ]
    assert 429 in codes, (path, sorted(set(codes)))
    assert codes.index(429) == limit, (path, codes)
