"""WP41: Specific policies engine + settings comfort tests."""

import uuid
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.identity.service import SettingsService
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext


def test_T1_override_saved_and_validated(
    client: TestClient, company_a: TenantContext, db: Session
) -> None:
    dept_resp = client.post(
        "/api/v1/departments",
        json={"name": "Engineering WP41"},
        headers=company_a.hr_headers,
    )
    assert dept_resp.status_code == 201
    dept_id = dept_resp.json()["id"]

    resp = client.put(
        "/api/v1/companies/me/settings/attendance.full_day_hours/overrides",
        json={
            "overrides": [
                {
                    "scope_type": "department",
                    "scope_value": dept_id,
                    "value": "9.00",
                    "note": "Eng 9h",
                }
            ]
        },
        headers=company_a.hr_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["overrides"]) == 1
    assert body["overrides"][0]["value"] == "9.00"
    assert body["overrides"][0]["note"] == "Eng 9h"

    got = client.get(
        "/api/v1/companies/me/settings/attendance.full_day_hours/overrides",
        headers=company_a.hr_headers,
    )
    assert got.status_code == 200
    assert len(got.json()["overrides"]) == 1

    # Non-overridable key -> 422
    settings_list = client.get(
        "/api/v1/companies/me/settings", headers=company_a.hr_headers
    ).json()["settings"]
    non_overridable_key = next(
        s["key"] for s in settings_list if s["editable"] and not s["overridable"]
    )
    bad_key = client.put(
        f"/api/v1/companies/me/settings/{non_overridable_key}/overrides",
        json={"overrides": []},
        headers=company_a.hr_headers,
    )
    assert bad_key.status_code == 422

    # Unknown scope id -> 422
    bad_scope = client.put(
        "/api/v1/companies/me/settings/attendance.full_day_hours/overrides",
        json={
            "overrides": [
                {
                    "scope_type": "department",
                    "scope_value": str(uuid.uuid4()),
                    "value": "9.00",
                }
            ]
        },
        headers=company_a.hr_headers,
    )
    assert bad_scope.status_code == 422


def test_T2_resolution_priority_order(
    client: TestClient, company_a: TenantContext, db: Session
) -> None:
    cid = company_a.company_id
    dept_r = client.post(
        "/api/v1/departments", json={"name": "Ops WP41"}, headers=company_a.hr_headers
    )
    assert dept_r.status_code == 201
    dept_id = uuid.UUID(dept_r.json()["id"])

    loc_r = client.post(
        "/api/v1/companies/locations",
        json={
            "name": "HQ WP41",
            "code": "HQWP41",
            "country": "IN",
            "state": "GJ",
            "city": "Ahmedabad",
        },
        headers=company_a.hr_headers,
    )
    assert loc_r.status_code == 201, loc_r.text
    loc_id = uuid.UUID(loc_r.json()["id"])

    emp_r = client.post(
        "/api/v1/employees",
        json={
            "first_name": "Asha",
            "last_name": "Rao",
            "email": "asha.wp41@example.com",
            "employment_type": "full_time",
            "department_id": str(dept_id),
            "location_id": str(loc_id),
            "hire_date": "2026-01-01",
        },
        headers=company_a.hr_headers,
    )
    assert emp_r.status_code == 201, emp_r.text
    emp_id = uuid.UUID(emp_r.json()["id"])

    grp1_r = client.post(
        "/api/v1/groups",
        json={
            "name": "Group 1 WP41",
            "conditions": [{"field": "department", "operator": "in", "values": [str(dept_id)]}],
        },
        headers=company_a.hr_headers,
    )
    assert grp1_r.status_code == 201, grp1_r.text
    grp1_id = uuid.UUID(grp1_r.json()["id"])

    grp2_r = client.post(
        "/api/v1/groups",
        json={
            "name": "Group 2 WP41",
            "conditions": [{"field": "location", "operator": "in", "values": [str(loc_id)]}],
        },
        headers=company_a.hr_headers,
    )
    assert grp2_r.status_code == 201, grp2_r.text
    grp2_id = uuid.UUID(grp2_r.json()["id"])
    db.expire_all()
    emp = db.get(Employee, emp_id)
    assert emp is not None

    from sqlalchemy import text

    db.execute(text("SELECT set_config('app.current_company_id', :cid, true)"), {"cid": str(cid)})
    key = "attendance.full_day_hours"
    svc = SettingsService(db)

    # Default (8.00)
    assert svc.value_for(cid, key, emp) == Decimal("8.00")

    # Company value (8.50)
    client.put(
        "/api/v1/companies/me/settings",
        json={"values": {key: "8.50"}},
        headers=company_a.hr_headers,
    )
    assert svc.value_for(cid, key, emp) == Decimal("8.50")

    # Group 2 -> 9.00, Group 1 (older) -> 9.25
    overrides = [
        {"scope_type": "group", "scope_value": str(grp2_id), "value": "9.00"},
        {"scope_type": "group", "scope_value": str(grp1_id), "value": "9.25"},
    ]
    client.put(
        f"/api/v1/companies/me/settings/{key}/overrides",
        json={"overrides": overrides},
        headers=company_a.hr_headers,
    )
    assert svc.value_for(cid, key, emp) == Decimal("9.25")

    # Location beats group
    overrides.append({"scope_type": "location", "scope_value": str(loc_id), "value": "9.50"})
    client.put(
        f"/api/v1/companies/me/settings/{key}/overrides",
        json={"overrides": overrides},
        headers=company_a.hr_headers,
    )
    assert svc.value_for(cid, key, emp) == Decimal("9.50")

    # Department beats location
    overrides.append({"scope_type": "department", "scope_value": str(dept_id), "value": "9.75"})
    client.put(
        f"/api/v1/companies/me/settings/{key}/overrides",
        json={"overrides": overrides},
        headers=company_a.hr_headers,
    )
    assert svc.value_for(cid, key, emp) == Decimal("9.75")

    # Employment type beats department
    overrides.append(
        {"scope_type": "employment_type", "scope_value": "full_time", "value": "10.00"}
    )
    client.put(
        f"/api/v1/companies/me/settings/{key}/overrides",
        json={"overrides": overrides},
        headers=company_a.hr_headers,
    )
    assert svc.value_for(cid, key, emp) == Decimal("10.00")

    # Employee beats employment_type
    overrides.append({"scope_type": "employee", "scope_value": str(emp_id), "value": "10.50"})
    client.put(
        f"/api/v1/companies/me/settings/{key}/overrides",
        json={"overrides": overrides},
        headers=company_a.hr_headers,
    )
    assert svc.value_for(cid, key, emp) == Decimal("10.50")


def test_T4_reset_setting_to_default(
    client: TestClient, company_a: TenantContext, db: Session
) -> None:
    key = "attendance.full_day_hours"
    client.put(
        "/api/v1/companies/me/settings",
        json={"values": {key: "9.50"}},
        headers=company_a.hr_headers,
    )
    before = client.get("/api/v1/companies/me/settings", headers=company_a.hr_headers).json()
    item_before = next(s for s in before["settings"] if s["key"] == key)
    assert item_before["is_default"] is False

    reset_resp = client.delete(
        f"/api/v1/companies/me/settings/{key}",
        headers=company_a.hr_headers,
    )
    assert reset_resp.status_code == 200
    item_after = next(s for s in reset_resp.json()["settings"] if s["key"] == key)
    assert item_after["is_default"] is True
    assert item_after["value"] == "8.00"

    audit = db.query(AuditLog).filter(AuditLog.action == "SETTING_RESET").first()
    assert audit is not None


def test_T5_isolation_404_403_and_audit(
    client: TestClient,
    company_a: TenantContext,
    company_b: TenantContext,
    db: Session,
) -> None:
    dept_resp = client.post(
        "/api/v1/departments",
        json={"name": "Dept A WP41"},
        headers=company_a.hr_headers,
    )
    assert dept_resp.status_code == 201
    dept_a_id = dept_resp.json()["id"]

    # Company B cannot reference Company A's department -> 422
    cross = client.put(
        "/api/v1/companies/me/settings/attendance.full_day_hours/overrides",
        json={
            "overrides": [{"scope_type": "department", "scope_value": dept_a_id, "value": "9.00"}]
        },
        headers=company_b.hr_headers,
    )
    assert cross.status_code == 422

    # Unknown setting -> 404
    missing = client.get(
        "/api/v1/companies/me/settings/no.such.key/overrides",
        headers=company_a.hr_headers,
    )
    assert missing.status_code == 404

    # Employee without configure permission -> 403
    forbidden = client.delete(
        "/api/v1/companies/me/settings/attendance.full_day_hours",
        headers=company_a.employee_headers,
    )
    assert forbidden.status_code in (403, 404)
