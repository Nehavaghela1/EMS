"""Continuous review check-ins: who may read and write whose (CC_PROMPT_25 phase 0).

A check-in belongs to its employee. The self review is theirs alone; the reviewer
response belongs to the check-in's reviewer or HR. Reading follows the caller's
``performance.reviews`` scope: own, team (reporting line or named reviewer), or
company. A record outside the caller's reach answers 404, never 403: another
person's check-in does not exist for them.
"""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.core.time import utcnow
from app.db.rls import set_tenant_context
from app.modules.hr.models import Employee
from app.modules.identity.models import Company, User, UserRole

API = "/api/v1/performance/continuous-reviews"


def _person(
    db: Session, cid: uuid.UUID, role: UserRole, manager_id: uuid.UUID | None = None
) -> tuple[uuid.UUID, dict[str, str]]:
    uid = uuid.uuid4()
    eid = uuid.uuid4()
    db.add(
        User(
            id=uid,
            company_id=cid,
            email=f"{role.value}-{uid.hex[:8]}@example.com",
            hashed_password="x",
            role=role,
            is_active=True,
        )
    )
    db.flush()
    db.add(
        Employee(
            id=eid,
            company_id=cid,
            user_id=uid,
            employee_code=f"E{eid.hex[:6]}",
            first_name=role.value.title(),
            last_name=eid.hex[:4],
            email=f"{role.value}-{uid.hex[:8]}@example.com",
            hire_date=utcnow().date(),
            is_active=True,
            reporting_manager_id=manager_id,
        )
    )
    db.flush()
    token = create_access_token(sub=str(uid), company_id=str(cid), role=role.value)
    return eid, {"Authorization": f"Bearer {token}"}


def _world(client: TestClient, db: Session) -> dict[str, object]:
    """HR; manager M with reports A and B; a second manager N with report C; and
    a skip-level boss S above M. One open check-in each for A, B and C."""
    cid = uuid.uuid4()
    db.add(
        Company(
            id=cid,
            name=f"Co {cid.hex[:6]}",
            code=f"C{cid.hex[:6]}",
            email=f"co-{cid.hex[:6]}@example.com",
        )
    )
    db.flush()
    set_tenant_context(db, cid, is_platform_admin=False)
    _, hr = _person(db, cid, UserRole.hr_admin)
    s_id, s = _person(db, cid, UserRole.manager)
    m_id, m = _person(db, cid, UserRole.manager, manager_id=s_id)
    n_id, n = _person(db, cid, UserRole.manager)
    a_id, a = _person(db, cid, UserRole.employee, manager_id=m_id)
    b_id, b = _person(db, cid, UserRole.employee, manager_id=m_id)
    c_id, c = _person(db, cid, UserRole.employee, manager_id=n_id)
    db.commit()

    prog = client.post(
        f"{API}/programs",
        json={"name": "Monthly", "frequency": "monthly", "publish_enabled": True},
        headers=hr,
    )
    assert prog.status_code == 201, prog.text
    gen = client.post(
        f"{API}/programs/{prog.json()['id']}/generate",
        json={"employee_ids": [str(a_id), str(b_id), str(c_id)]},
        headers=hr,
    )
    assert gen.status_code == 201, gen.text
    by_emp = {row["employee_id"]: row["id"] for row in gen.json()}
    return {
        "hr": hr,
        "s": s,
        "m": m,
        "n": n,
        "a": a,
        "b": b,
        "c": c,
        "ck_a": by_emp[str(a_id)],
        "ck_b": by_emp[str(b_id)],
        "ck_c": by_emp[str(c_id)],
    }


SELF = {"entries": [], "overall_comment": "My month"}
REVIEW = {"entries": [], "overall_rating": "4.00", "overall_comment": "Solid"}


def _ids(resp) -> set[str]:  # type: ignore[no-untyped-def]
    assert resp.status_code == 200, resp.text
    return {row["id"] for row in resp.json()}


# ---- the attack -------------------------------------------------------------------


def test_employee_cannot_self_review_another_persons_checkin_404(
    client: TestClient, db: Session
) -> None:
    w = _world(client, db)
    r = client.post(f"{API}/checkins/{w['ck_b']}/self-review", json=SELF, headers=w["a"])
    assert r.status_code == 404, r.text
    # And nothing was written on B's check-in.
    got = client.get(f"{API}/checkins/{w['ck_b']}", headers=w["hr"]).json()
    assert got["status"] == "open"
    assert got["self_submitted_at"] is None


def test_employee_cannot_read_another_persons_checkin_404(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    assert client.get(f"{API}/checkins/{w['ck_b']}", headers=w["a"]).status_code == 404


def test_employee_cannot_respond_as_reviewer_on_another_persons_checkin_404(
    client: TestClient, db: Session
) -> None:
    w = _world(client, db)
    r = client.post(f"{API}/checkins/{w['ck_b']}/reviewer-response", json=REVIEW, headers=w["a"])
    assert r.status_code in (403, 404), r.text  # route guard needs team scope: 403 first
    r = client.post(f"{API}/checkins/{w['ck_c']}/reviewer-response", json=REVIEW, headers=w["m"])
    assert r.status_code == 404, r.text


def test_employee_cannot_request_extension_on_another_persons_checkin_404(
    client: TestClient, db: Session
) -> None:
    w = _world(client, db)
    deadline = (utcnow().date() + timedelta(days=60)).isoformat()
    r = client.post(
        f"{API}/checkins/{w['ck_b']}/extensions",
        json={"requested_deadline": deadline, "reason": "Need more time"},
        headers=w["a"],
    )
    assert r.status_code == 404, r.text


# ---- self review ------------------------------------------------------------------


def test_own_employee_submits_own_self_review(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    r = client.post(f"{API}/checkins/{w['ck_a']}/self-review", json=SELF, headers=w["a"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "self_submitted"


def test_manager_cannot_submit_self_review_for_report(client: TestClient, db: Session) -> None:
    """The manager can see the report's check-in, but the self review is not theirs."""
    w = _world(client, db)
    r = client.post(f"{API}/checkins/{w['ck_a']}/self-review", json=SELF, headers=w["m"])
    assert r.status_code == 403, r.text


def test_hr_cannot_submit_self_review_for_employee(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    r = client.post(f"{API}/checkins/{w['ck_a']}/self-review", json=SELF, headers=w["hr"])
    assert r.status_code == 403, r.text


# ---- reviewer response ------------------------------------------------------------


def test_reviewer_responds_on_own_reports_checkin(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    r = client.post(f"{API}/checkins/{w['ck_a']}/reviewer-response", json=REVIEW, headers=w["m"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "reviewed"


def test_hr_may_respond_as_reviewer(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    r = client.post(f"{API}/checkins/{w['ck_a']}/reviewer-response", json=REVIEW, headers=w["hr"])
    assert r.status_code == 200, r.text


def test_skip_level_manager_sees_but_cannot_respond(client: TestClient, db: Session) -> None:
    """S is above M: S may read A's check-in (team scope), but only the named reviewer
    or HR may answer it."""
    w = _world(client, db)
    assert client.get(f"{API}/checkins/{w['ck_a']}", headers=w["s"]).status_code == 200
    r = client.post(f"{API}/checkins/{w['ck_a']}/reviewer-response", json=REVIEW, headers=w["s"])
    assert r.status_code == 403, r.text


# ---- reading ----------------------------------------------------------------------


def test_list_own_scope_returns_only_own(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    assert _ids(client.get(f"{API}/checkins", headers=w["a"])) == {w["ck_a"]}
    # A filter naming someone else returns nothing, not their rows.
    b_ck = client.get(f"{API}/checkins/{w['ck_b']}", headers=w["hr"]).json()
    r = client.get(f"{API}/checkins", params={"employee_id": b_ck["employee_id"]}, headers=w["a"])
    assert _ids(r) == set()


def test_list_team_scope_returns_reporting_line(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    assert _ids(client.get(f"{API}/checkins", headers=w["m"])) == {w["ck_a"], w["ck_b"]}
    assert _ids(client.get(f"{API}/checkins", headers=w["s"])) == {w["ck_a"], w["ck_b"]}
    assert _ids(client.get(f"{API}/checkins", headers=w["n"])) == {w["ck_c"]}


def test_get_team_scope_outside_team_404(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    assert client.get(f"{API}/checkins/{w['ck_a']}", headers=w["m"]).status_code == 200
    assert client.get(f"{API}/checkins/{w['ck_c']}", headers=w["m"]).status_code == 404


def test_list_company_scope_returns_all(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    assert _ids(client.get(f"{API}/checkins", headers=w["hr"])) == {
        w["ck_a"],
        w["ck_b"],
        w["ck_c"],
    }
    assert client.get(f"{API}/checkins/{w['ck_c']}", headers=w["hr"]).status_code == 200


def test_extension_only_by_employee_reviewer_or_hr(client: TestClient, db: Session) -> None:
    w = _world(client, db)
    body = {
        "requested_deadline": (utcnow().date() + timedelta(days=60)).isoformat(),
        "reason": "Need more time",
    }
    url = f"{API}/checkins/{w['ck_a']}/extensions"
    assert client.post(url, json=body, headers=w["s"]).status_code == 403
    assert client.post(url, json=body, headers=w["a"]).status_code == 201
    assert client.post(url, json=body, headers=w["m"]).status_code == 201
    assert client.post(url, json=body, headers=w["hr"]).status_code == 201
