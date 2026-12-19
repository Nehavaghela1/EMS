import uuid
from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.performance.models import PerformanceCycle
from tests.conftest import TenantContext


def _make_emp(
    db: Session, company_id: uuid.UUID, code: str, role: UserRole = UserRole.employee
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
        first_name="Perf",
        last_name=code,
        email=u.email,
        hire_date=datetime.now(UTC).date(),
    )
    db.add(e)
    db.commit()
    db.refresh(u)
    db.refresh(e)
    token = create_access_token(sub=str(u.id), company_id=str(company_id), role=role.value)
    return e, {"Authorization": f"Bearer {token}"}


def test_T1_T2_T3_T4_T5_T11_T12_T14_template_crud_and_rules(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    # T1: empty name rejected; duplicate in same company rejected; same name in other company ok
    assert (
        client.post(
            "/api/v1/performance/templates", json={"name": ""}, headers=company_a.hr_headers
        ).status_code
        == 422
    )
    t1 = client.post(
        "/api/v1/performance/templates",
        json={"name": "Annual 2026", "weights_enabled": True, "multi_rater_max": 2},
        headers=company_a.hr_headers,
    )
    assert t1.status_code == 201, t1.text
    tid = t1.json()["id"]

    assert (
        client.post(
            "/api/v1/performance/templates",
            json={"name": "Annual 2026"},
            headers=company_a.hr_headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/performance/templates",
            json={"name": "Annual 2026"},
            headers=company_b.hr_headers,
        ).status_code
        == 201
    )

    # T14: cross-tenant 404
    assert (
        client.get(f"/api/v1/performance/templates/{tid}", headers=company_b.hr_headers).status_code
        == 404
    )

    # T2: duplicate section rejected
    assert (
        client.put(
            f"/api/v1/performance/templates/{tid}/sections",
            json=[
                {"review_type": "self", "method": "goals"},
                {"review_type": "self", "method": "goals"},
            ],
            headers=company_a.hr_headers,
        ).status_code
        == 422
    )
    r_sec = client.put(
        f"/api/v1/performance/templates/{tid}/sections",
        json=[{"review_type": "self", "method": "goals", "enabled": True}],
        headers=company_a.hr_headers,
    )
    assert r_sec.status_code == 200

    # T3: reviewer levels keep order
    r_lvl = client.put(
        f"/api/v1/performance/templates/{tid}/reviewer-levels",
        json=[
            {"level_order": 2, "depth": 2, "requires_approval": True},
            {"level_order": 1, "depth": 1, "requires_approval": False},
        ],
        headers=company_a.hr_headers,
    )
    assert r_lvl.status_code == 200
    assert [x["level_order"] for x in r_lvl.json()] == [1, 2]

    # T4: overlapping rating bands rejected
    assert (
        client.put(
            f"/api/v1/performance/templates/{tid}/rating-bands",
            json=[
                {"name": "Good", "min_score": "3.0", "max_score": "4.0"},
                {"name": "Great", "min_score": "4.0", "max_score": "5.0"},
            ],
            headers=company_a.hr_headers,
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/api/v1/performance/templates/{tid}/rating-bands",
            json=[
                {"name": "Good", "min_score": "3.0", "max_score": "4.0"},
                {"name": "Great", "min_score": "4.1", "max_score": "5.0"},
            ],
            headers=company_a.hr_headers,
        ).status_code
        == 200
    )

    # T5: weights must total 100 when enabled
    assert (
        client.put(
            f"/api/v1/performance/templates/{tid}/weights",
            json=[{"method": "goals", "weight": "60"}],
            headers=company_a.hr_headers,
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/api/v1/performance/templates/{tid}/weights",
            json=[{"method": "goals", "weight": "100"}],
            headers=company_a.hr_headers,
        ).status_code
        == 200
    )

    # T12: duplicate copies sections, levels, bands, weights
    dup = client.post(
        f"/api/v1/performance/templates/{tid}/duplicate", headers=company_a.hr_headers
    )
    assert dup.status_code == 201
    dup_id = dup.json()["id"]
    assert (
        len(
            client.get(
                f"/api/v1/performance/templates/{dup_id}/sections", headers=company_a.hr_headers
            ).json()
        )
        == 1
    )
    assert (
        len(
            client.get(
                f"/api/v1/performance/templates/{dup_id}/reviewer-levels",
                headers=company_a.hr_headers,
            ).json()
        )
        == 2
    )
    assert (
        len(
            client.get(
                f"/api/v1/performance/templates/{dup_id}/rating-bands", headers=company_a.hr_headers
            ).json()
        )
        == 2
    )
    assert (
        len(
            client.get(
                f"/api/v1/performance/templates/{dup_id}/weights", headers=company_a.hr_headers
            ).json()
        )
        == 1
    )

    # T11: cannot delete template in use by a cycle
    cyc = PerformanceCycle(
        company_id=company_a.company_id,
        name="Cycle 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        template_id=uuid.UUID(tid),
    )
    db.add(cyc)
    db.commit()
    assert (
        client.delete(
            f"/api/v1/performance/templates/{tid}", headers=company_a.hr_headers
        ).status_code
        == 409
    )


def test_T6_T7_T8_T9_T10_T13_raters_and_my_appraisal(
    client: TestClient, db: Session, company_a: TenantContext
):
    e1, h1 = _make_emp(db, company_a.company_id, "MR-1")
    e2, h2 = _make_emp(db, company_a.company_id, "MR-2")
    e3, _ = _make_emp(db, company_a.company_id, "MR-3")

    types = client.get("/api/v1/performance/multi-rater-types", headers=company_a.hr_headers).json()
    assert len(types) == 4
    no_decline_type = client.post(
        "/api/v1/performance/multi-rater-types",
        json={"name": "Mandatory", "disable_decline_rating": True},
        headers=company_a.hr_headers,
    ).json()

    t = client.post(
        "/api/v1/performance/templates",
        json={
            "name": "MR Template",
            "includes_multi_rater": True,
            "multi_rater_selected_by": "employee_or_manager",
            "multi_rater_max": 1,
            "multi_rater_can_view_self_appraisal": False,
        },
        headers=company_a.hr_headers,
    ).json()

    cyc = PerformanceCycle(
        company_id=company_a.company_id,
        name="MR Cycle",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        template_id=uuid.UUID(t["id"]),
    )
    db.add(cyc)
    db.commit()
    db.refresh(cyc)

    # T7: self-rating rejected
    assert (
        client.post(
            f"/api/v1/performance/cycles/{cyc.id}/raters",
            json={
                "employee_id": str(e1.id),
                "rater_id": str(e1.id),
                "rater_type_id": types[0]["id"],
            },
            headers=h1,
        ).status_code
        == 422
    )

    # T6 & T8: add 1 rater ok, duplicate or > max rejected
    r_add = client.post(
        f"/api/v1/performance/cycles/{cyc.id}/raters",
        json={
            "employee_id": str(e1.id),
            "rater_id": str(e2.id),
            "rater_type_id": no_decline_type["id"],
        },
        headers=h1,
    )
    assert r_add.status_code == 201
    rid = r_add.json()["id"]

    assert (
        client.post(
            f"/api/v1/performance/cycles/{cyc.id}/raters",
            json={
                "employee_id": str(e1.id),
                "rater_id": str(e3.id),
                "rater_type_id": types[0]["id"],
            },
            headers=h1,
        ).status_code
        == 422
    )

    # T9: decline refused when disable_decline_rating=True (asked by the rater,
    # the only person who may decline; anyone else gets 404).
    assert (
        client.post(
            f"/api/v1/performance/raters/{rid}/decline",
            json={"reason": "busy"},
            headers=h2,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/performance/raters/{rid}/decline",
            json={"reason": "busy"},
            headers=h1,
        ).status_code
        == 404
    )

    # T13: /my-appraisal hides multi_raters when multi_rater_can_view_self_appraisal=False
    my_app = client.get("/api/v1/performance/my-appraisal", headers=h1)
    assert my_app.status_code == 200
    assert my_app.json()["cycle_name"] == "MR Cycle"
    assert my_app.json()["multi_raters"] is None
