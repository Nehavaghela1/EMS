"""Package 12 Parts E, D, B, C, F, G integration tests."""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.core.time import utcnow
from app.db.rls import set_tenant_context
from app.modules.hr.models import Department, Employee
from app.modules.identity.models import Company, User, UserRole
from app.modules.performance.models import PerformanceCycle


def _make_co(db: Session) -> dict[str, object]:
    cid = uuid.uuid4()
    uid = uuid.uuid4()
    eid = uuid.uuid4()
    co = Company(
        id=cid,
        name=f"Co {cid.hex[:6]}",
        code=f"C{cid.hex[:6]}",
        email=f"co-{cid.hex[:6]}@example.com",
    )
    db.add(co)
    db.flush()
    set_tenant_context(db, cid, is_platform_admin=False)
    user = User(
        id=uid,
        company_id=cid,
        email=f"hr-{uid.hex[:6]}@example.com",
        hashed_password="x",
        role=UserRole.hr_admin,
        is_active=True,
    )
    db.add(user)
    db.flush()
    emp = Employee(
        id=eid,
        company_id=cid,
        user_id=uid,
        employee_code=f"E{eid.hex[:6]}",
        first_name="HR",
        last_name="Admin",
        email=user.email,
        hire_date=utcnow().date(),
        is_active=True,
    )
    db.add(emp)
    db.commit()
    token = create_access_token(sub=str(uid), company_id=str(cid), role="hr_admin")
    return {
        "company_id": cid,
        "user_id": uid,
        "employee_id": eid,
        "headers": {"Authorization": f"Bearer {token}"},
    }


def test_shared_library_and_four_criteria_tagging(client: TestClient, db: Session) -> None:
    co = _make_co(db)
    hr = co["headers"]  # type: ignore[assignment]
    for kind in ("kra", "skill", "competency"):
        r = client.post(
            f"/api/v1/performance/libraries/{kind}",
            json={"name": f"Test {kind}", "description": "Desc"},
            headers=hr,
        )
        assert r.status_code == 201, r.text
        item_id = r.json()["id"]
        tag_r = client.post(
            f"/api/v1/performance/libraries/{kind}/{item_id}/tag",
            json={"role": "hr_admin"},
            headers=hr,
        )
        assert tag_r.status_code == 201, tag_r.text
        for_emp = client.get(
            f"/api/v1/performance/libraries/{kind}/for-employee/{co['employee_id']}",
            headers=hr,
        )
        assert for_emp.status_code == 200
        assert any(x["id"] == item_id for x in for_emp.json())


def test_skill_upgrade_potential_and_delete_means_downgrade(
    client: TestClient, db: Session
) -> None:
    co = _make_co(db)
    hr = co["headers"]
    emp_id = str(co["employee_id"])

    sk = client.post(
        "/api/v1/performance/libraries/skill",
        json={"name": "Python"},
        headers=hr,  # type: ignore[arg-type]
    ).json()

    assign = client.post(
        "/api/v1/performance/skills/assign",
        json={"employee_id": emp_id, "skill_id": sk["id"], "level": 2},
        headers=hr,  # type: ignore[arg-type]
    )
    assert assign.status_code == 201, assign.text
    es_id = assign.json()["id"]
    assert assign.json()["potential_pct"] == "50.00"

    up = client.post(
        f"/api/v1/performance/skills/{es_id}/upgrade",
        json={"to_level": 4, "document_url": "/files/cert.pdf", "reason": "Certified"},
        headers=hr,  # type: ignore[arg-type]
    )
    assert up.status_code == 201, up.text
    dec = client.post(
        f"/api/v1/performance/skills/upgrades/{up.json()['id']}/decide",
        json={"decision": "approved"},
        headers=hr,  # type: ignore[arg-type]
    )
    assert dec.status_code == 200, dec.text
    assert dec.json()["level"] == 4
    assert dec.json()["potential_pct"] == "100.00"

    # Delete means downgrade: 4 -> 3, history survives
    dg = client.post(
        f"/api/v1/performance/skills/{es_id}/downgrade",
        json={"reason": "Needs refresher"},
        headers=hr,  # type: ignore[arg-type]
    )
    assert dg.status_code == 200, dg.text
    assert dg.json()["level"] == 3
    hist = client.get(f"/api/v1/performance/skills/{es_id}/history", headers=hr).json()  # type: ignore[arg-type]
    assert [h["action"] for h in hist] == ["assigned", "upgraded", "downgraded"]


def test_anonymous_feedback_omits_giver_and_reach_bounds_360(
    client: TestClient, db: Session
) -> None:
    co = _make_co(db)
    hr = co["headers"]
    cid = co["company_id"]
    set_tenant_context(db, cid, is_platform_admin=False)  # type: ignore[arg-type]
    d1 = Department(company_id=cid, name="Eng")
    d2 = Department(company_id=cid, name="Sales")
    db.add_all([d1, d2])
    db.flush()
    me = db.get(Employee, co["employee_id"])
    assert me is not None
    me.department_id = d1.id
    other = Employee(
        company_id=cid,
        employee_code="E999",
        first_name="Other",
        last_name="Dept",
        email="other@example.com",
        hire_date=utcnow().date(),
        department_id=d2.id,
        is_active=True,
    )
    db.add(other)
    db.commit()

    # 360 bounded by department reach -> 409 across departments (the company setting)
    from tests.settings_helpers import set_company_setting

    set_company_setting(db, cid, performance__feedback_reach="department")
    blocked = client.post(
        "/api/v1/performance/feedback",
        json={
            "recipient_id": str(other.id),
            "feedback_type": "360",
            "category": "observation",
            "comment": "Cross-dept",
            "is_anonymous": True,
        },
        headers=hr,  # type: ignore[arg-type]
    )
    assert blocked.status_code == 409

    # Anonymous feedback in same org: giver_id and giver_name MUST be absent from JSON
    set_company_setting(db, cid, performance__feedback_reach="organization")
    ok = client.post(
        "/api/v1/performance/feedback",
        json={
            "recipient_id": str(other.id),
            "feedback_type": "360",
            "category": "positive",
            "comment": "Great help",
            "is_anonymous": True,
        },
        headers=hr,  # type: ignore[arg-type]
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert "giver_id" not in body
    assert "giver_name" not in body

    listed = client.get(
        f"/api/v1/performance/feedback/employee/{other.id}",
        headers=hr,  # type: ignore[arg-type]
    ).json()
    assert "giver_id" not in listed[0]
    assert "giver_name" not in listed[0]


def test_tenant_isolation_404_for_skills_feedback_and_extensions(
    client: TestClient, db: Session
) -> None:
    co1 = _make_co(db)
    co2 = _make_co(db)
    hr2 = co2["headers"]

    set_tenant_context(db, co1["company_id"], is_platform_admin=False)  # type: ignore[arg-type]
    cyc = PerformanceCycle(
        company_id=co1["company_id"],
        name="Co1 Cycle",
        start_date=utcnow().date() - timedelta(days=10),
        end_date=utcnow().date() + timedelta(days=10),
    )
    db.add(cyc)
    db.commit()
    cyc_id = str(cyc.id)

    assert (
        client.get(
            f"/api/v1/performance/employees/{co1['employee_id']}/overview",
            headers=hr2,  # type: ignore[arg-type]
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/performance/review-extensions/{cyc_id}",
            json={"requested_deadline": utcnow().date().isoformat(), "reason": "Need time"},
            headers=hr2,  # type: ignore[arg-type]
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/performance/skills/{uuid.uuid4()}/history",
            headers=hr2,  # type: ignore[arg-type]
        ).status_code
        == 404
    )
