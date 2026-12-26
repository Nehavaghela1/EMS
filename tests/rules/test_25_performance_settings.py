"""Package 25 phase 2 (finding 16): the performance settings that had no effect now decide.

Cycle and template settings are proven in test_10_appraisal_cycle.py (test_P25_*), goal
approval in test_6_1_6_2_cycles_and_goals.py (test_p25_*). This file covers 360 feedback
anonymity, continuous-review program defaults and skill-upgrade approval.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.core.time import utcnow
from app.db.rls import set_tenant_context
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from tests.rules.test_12_performance_methods import _make_co
from tests.settings_helpers import set_company_setting

API = "/api/v1/performance"
PROGRAMS = f"{API}/continuous-reviews"


def _colleague(db: Session, cid: uuid.UUID) -> tuple[Employee, dict[str, str]]:
    set_tenant_context(db, cid, is_platform_admin=False)
    uid = uuid.uuid4()
    user = User(
        id=uid,
        company_id=cid,
        email=f"emp-{uid.hex[:6]}@example.com",
        hashed_password="x",
        role=UserRole.employee,
        is_active=True,
    )
    db.add(user)
    db.flush()
    emp = Employee(
        company_id=cid,
        user_id=uid,
        employee_code=f"E{uid.hex[:6]}",
        first_name="Colleague",
        last_name="One",
        email=user.email,
        hire_date=utcnow().date(),
        is_active=True,
    )
    db.add(emp)
    db.commit()
    token = create_access_token(sub=str(uid), company_id=str(cid), role="employee")
    return emp, {"Authorization": f"Bearer {token}"}


def test_P1_company_anonymity_off_refuses_anonymous_feedback(
    client: TestClient, db: Session
) -> None:
    co = _make_co(db)
    cid = co["company_id"]
    other, _ = _colleague(db, cid)  # type: ignore[arg-type]
    body = {
        "recipient_id": str(other.id),
        "feedback_type": "360",
        "category": "positive",
        "comment": "Great help",
        "is_anonymous": True,
    }
    hr = co["headers"]
    assert client.post(f"{API}/feedback", json=body, headers=hr).status_code == 201  # type: ignore[arg-type]
    set_company_setting(db, cid, performance__anonymity_allowed=False)  # type: ignore[arg-type]
    r = client.post(f"{API}/feedback", json=body, headers=hr)  # type: ignore[arg-type]
    assert r.status_code == 409, r.text
    # The caller can no longer widen it through the query string.
    r = client.post(f"{API}/feedback?anonymity_allowed=true", json=body, headers=hr)  # type: ignore[arg-type]
    assert r.status_code == 409, r.text
    named = client.post(f"{API}/feedback", json={**body, "is_anonymous": False}, headers=hr)  # type: ignore[arg-type]
    assert named.status_code == 201, named.text


def test_P2_department_reach_cannot_be_widened_by_the_caller(
    client: TestClient, db: Session
) -> None:
    from app.modules.hr.models import Department

    co = _make_co(db)
    cid = co["company_id"]
    set_tenant_context(db, cid, is_platform_admin=False)  # type: ignore[arg-type]
    d1, d2 = Department(company_id=cid, name="Eng"), Department(company_id=cid, name="Ops")
    db.add_all([d1, d2])
    db.flush()
    me = db.get(Employee, co["employee_id"])
    assert me is not None
    me.department_id = d1.id
    db.commit()
    other, _ = _colleague(db, cid)  # type: ignore[arg-type]
    set_tenant_context(db, cid, is_platform_admin=False)  # type: ignore[arg-type]
    row = db.get(Employee, other.id)
    assert row is not None
    row.department_id = d2.id
    db.commit()
    set_company_setting(db, cid, performance__feedback_reach="department")  # type: ignore[arg-type]
    body = {
        "recipient_id": str(other.id),
        "feedback_type": "360",
        "category": "observation",
        "comment": "Cross-dept",
        "is_anonymous": False,
    }
    r = client.post(
        f"{API}/feedback?reach_setting=organization",
        json=body,
        headers=co["headers"],  # type: ignore[arg-type]
    )
    assert r.status_code == 409, r.text


def test_P3_program_defaults_come_from_the_settings(client: TestClient, db: Session) -> None:
    co = _make_co(db)
    cid = co["company_id"]
    hr = co["headers"]
    first = client.post(f"{PROGRAMS}/programs", json={"name": "Default"}, headers=hr)  # type: ignore[arg-type]
    assert first.status_code == 201, first.text
    set_company_setting(
        db,
        cid,  # type: ignore[arg-type]
        performance__continuous_review_period="weekly",
        performance__continuous_review_publish=False,
        performance__rating_scale_max=10,
    )
    r = client.post(f"{PROGRAMS}/programs", json={"name": "From settings"}, headers=hr)  # type: ignore[arg-type]
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["frequency"] == "weekly"
    assert body["publish_enabled"] is False
    assert int(body["rating_scale_max"]) == 10
    assert first.json()["frequency"] == "monthly"  # the catalogue default
    # A value sent by the caller still wins over the default.
    r = client.post(
        f"{PROGRAMS}/programs",
        json={"name": "Explicit", "frequency": "quarterly", "publish_enabled": True},
        headers=hr,  # type: ignore[arg-type]
    )
    assert r.status_code == 201, r.text
    assert r.json()["frequency"] == "quarterly" and r.json()["publish_enabled"] is True


def _skill(client: TestClient, hr: dict[str, str], emp_id: uuid.UUID) -> str:
    sk = client.post(f"{API}/libraries/skill", json={"name": "Python"}, headers=hr).json()
    a = client.post(
        f"{API}/skills/assign",
        json={"employee_id": str(emp_id), "skill_id": sk["id"], "level": 2},
        headers=hr,
    )
    assert a.status_code == 201, a.text
    return str(a.json()["id"])


def test_P4_skill_upgrade_without_approval_takes_effect_at_once(
    client: TestClient, db: Session
) -> None:
    co = _make_co(db)
    cid = co["company_id"]
    hr = co["headers"]
    emp, emp_h = _colleague(db, cid)  # type: ignore[arg-type]
    es_id = _skill(client, hr, emp.id)  # type: ignore[arg-type]
    up = {"to_level": 3, "document_url": "/files/c.pdf", "reason": "Course"}
    pending = client.post(f"{API}/skills/{es_id}/upgrade", json=up, headers=emp_h)
    assert pending.status_code == 201, pending.text
    assert pending.json()["status"] == "pending"

    set_company_setting(db, cid, performance__skill_upgrade_approval=False)  # type: ignore[arg-type]
    es2 = _skill(client, hr, emp.id)  # type: ignore[arg-type]
    done = client.post(f"{API}/skills/{es2}/upgrade", json={**up, "to_level": 4}, headers=emp_h)
    assert done.status_code == 201, done.text
    assert done.json()["status"] == "approved"
    hist = client.get(f"{API}/skills/{es2}/history", headers=hr).json()  # type: ignore[arg-type]
    assert [h["action"] for h in hist] == ["assigned", "upgraded"]
    assert hist[-1]["to_level"] == 4


def test_P5_an_employee_cannot_ask_to_upgrade_someone_elses_skill(
    client: TestClient, db: Session
) -> None:
    co = _make_co(db)
    cid = co["company_id"]
    hr = co["headers"]
    owner, _ = _colleague(db, cid)  # type: ignore[arg-type]
    _, other_h = _colleague(db, cid)  # type: ignore[arg-type]
    es_id = _skill(client, hr, owner.id)  # type: ignore[arg-type]
    up = {"to_level": 3, "document_url": "/files/c.pdf", "reason": "Course"}
    r = client.post(f"{API}/skills/{es_id}/upgrade", json=up, headers=other_h)
    assert r.status_code == 404, r.text
