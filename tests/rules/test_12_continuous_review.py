"""Package 12 Part A: Continuous Review (D9, spec §9)."""

import uuid
from datetime import timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.core.time import utcnow
from app.db.rls import set_tenant_context
from app.modules.hr.models import Employee
from app.modules.identity.models import Company, User, UserRole
from app.modules.performance.models import PerformanceCycle, PerformanceGoal

API = "/api/v1/performance/continuous-reviews"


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
        "company_id": str(cid),
        "user_id": str(uid),
        "employee_id": str(eid),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def test_continuous_review_reads_live_goals_mid_period(
    client: TestClient, db: Session
) -> None:
    co = _make_co(db)
    hr = co["headers"]
    emp_id = str(co["employee_id"])

    prog_r = client.post(
        f"{API}/programs",
        json={
            "name": "Monthly Check-In",
            "frequency": "monthly",
            "self_review_enabled": True,
            "publish_enabled": False,
            "rating_scale_max": 5,
        },
        headers=hr,  # type: ignore[arg-type]
    )
    assert prog_r.status_code == 201, prog_r.text
    prog_id = prog_r.json()["id"]

    gen_r = client.post(
        f"{API}/programs/{prog_id}/generate",
        json={"employee_ids": [emp_id]},
        headers=hr,  # type: ignore[arg-type]
    )
    assert gen_r.status_code == 201, gen_r.text
    checkin = gen_r.json()[0]
    checkin_id = checkin["id"]
    initial_goal_ids = {g["id"] for g in checkin["live_goals"]}

    # Add a new goal mid-period
    cyc = PerformanceCycle(
        company_id=uuid.UUID(str(co["company_id"])),
        name="Goal Cycle",
        start_date=utcnow().date() - timedelta(days=30),
        end_date=utcnow().date() + timedelta(days=30),
    )
    db.add(cyc)
    db.flush()
    new_goal = PerformanceGoal(
        company_id=uuid.UUID(str(co["company_id"])),
        cycle_id=cyc.id,
        employee_id=uuid.UUID(emp_id),
        title="Mid-period Live Goal",
        description="Added after check-in was generated",
        weightage=Decimal("25.00"),
    )
    db.add(new_goal)
    db.commit()
    new_goal_id = str(new_goal.id)
    assert new_goal_id not in initial_goal_ids

    # Fetch check-in again: the mid-period goal MUST appear live
    live_r = client.get(f"{API}/checkins/{checkin_id}", headers=hr)  # type: ignore[arg-type]
    assert live_r.status_code == 200, live_r.text
    live_goal_ids = {g["id"] for g in live_r.json()["live_goals"]}
    assert new_goal_id in live_goal_ids


def test_continuous_review_lifecycle_publish_and_extension(
    client: TestClient, db: Session
) -> None:
    co = _make_co(db)
    hr = co["headers"]
    emp_id = str(co["employee_id"])

    prog_r = client.post(
        f"{API}/programs",
        json={
            "name": "Quarterly Check-In",
            "frequency": "quarterly",
            "publish_enabled": True,
        },
        headers=hr,  # type: ignore[arg-type]
    )
    assert prog_r.status_code == 201, prog_r.text
    prog_id = prog_r.json()["id"]

    gen_r = client.post(
        f"{API}/programs/{prog_id}/generate",
        json={"employee_ids": [emp_id]},
        headers=hr,  # type: ignore[arg-type]
    )
    assert gen_r.status_code == 201, gen_r.text
    cid = gen_r.json()[0]["id"]

    new_deadline = (utcnow().date() + timedelta(days=45)).isoformat()
    ext_r = client.post(
        f"{API}/checkins/{cid}/extensions",
        json={"requested_deadline": new_deadline, "reason": "Waiting on Q4 metrics"},
        headers=hr,  # type: ignore[arg-type]
    )
    assert ext_r.status_code == 201, ext_r.text
    ext_id = ext_r.json()["id"]

    dec_r = client.post(
        f"{API}/extensions/{ext_id}/decide",
        json={"decision": "approved", "decision_note": "Approved"},
        headers=hr,  # type: ignore[arg-type]
    )
    assert dec_r.status_code == 200, dec_r.text
    assert dec_r.json()["status"] == "approved"
    assert (
        client.get(f"{API}/checkins/{cid}", headers=hr).json()["deadline"]  # type: ignore[arg-type]
        == new_deadline
    )

    sr = client.post(
        f"{API}/checkins/{cid}/self-review",
        json={"entries": [], "overall_comment": "Good progress"},
        headers=hr,  # type: ignore[arg-type]
    )
    assert sr.status_code == 200, sr.text
    assert sr.json()["status"] == "self_submitted"

    rr = client.post(
        f"{API}/checkins/{cid}/reviewer-response",
        json={"entries": [], "overall_rating": "4.00", "overall_comment": "Solid"},
        headers=hr,  # type: ignore[arg-type]
    )
    assert rr.status_code == 200, rr.text
    assert rr.json()["status"] == "reviewed"

    pub = client.post(f"{API}/checkins/{cid}/publish", headers=hr)  # type: ignore[arg-type]
    assert pub.status_code == 200, pub.text
    assert pub.json()["status"] == "published"


def test_continuous_review_tenant_isolation_404(
    client: TestClient, db: Session
) -> None:
    co1 = _make_co(db)
    co2 = _make_co(db)
    hr1 = co1["headers"]
    hr2 = co2["headers"]

    prog_r = client.post(
        f"{API}/programs",
        json={"name": "Co1 Program", "frequency": "weekly"},
        headers=hr1,  # type: ignore[arg-type]
    )
    assert prog_r.status_code == 201, prog_r.text
    prog_id = prog_r.json()["id"]
    cid = client.post(
        f"{API}/programs/{prog_id}/generate",
        json={"employee_ids": [str(co1["employee_id"])]},
        headers=hr1,  # type: ignore[arg-type]
    ).json()[0]["id"]

    assert client.get(f"{API}/checkins/{cid}", headers=hr2).status_code == 404  # type: ignore[arg-type]
    assert (
        client.post(
            f"{API}/programs/{prog_id}/generate",
            json={},
            headers=hr2,  # type: ignore[arg-type]
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{API}/extensions/{uuid.uuid4()}/decide",
            json={"decision": "rejected"},
            headers=hr2,  # type: ignore[arg-type]
        ).status_code
        == 404
    )
