"""Package 6.2 — configurable employee code.

C1  By default codes look as they always did: <company code>-<4 digits>.
C2  A new format (prefix, separator, digits) applies to new employees only; codes
    already issued never change, and the number keeps counting.
C3  A code already in use is skipped, never duplicated.
C4  Bad formats are refused (422); only HR level may change the format (403).
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import Company
from tests.conftest import TenantContext

SETTINGS = "/api/v1/companies/me/settings"


def _hire(client: TestClient, tenant: TenantContext) -> dict:
    resp = client.post(
        "/api/v1/employees",
        headers=tenant.hr_headers,
        json={
            "first_name": "New",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": utcnow().date().isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _company_code(db: Session, tenant: TenantContext) -> str:
    company = db.get(Company, tenant.company_id)
    assert company is not None
    return company.code


def test_C1_default_codes_are_unchanged(client, db, company_a):
    first = _hire(client, company_a)
    code = _company_code(db, company_a)
    assert first["employee_code"].startswith(f"{code}-")
    assert len(first["employee_code"].split("-")[-1]) == 4


def test_C2_a_new_format_applies_to_new_employees_only(client, db, company_a):
    first = _hire(client, company_a)
    resp = client.put(
        SETTINGS,
        headers=company_a.hr_headers,
        json={
            "values": {
                "hr.employee_code_prefix": "EMP",
                "hr.employee_code_separator": "/",
                "hr.employee_code_digits": 6,
            }
        },
    )
    assert resp.status_code == 200, resp.text
    second = _hire(client, company_a)
    assert second["employee_code"].startswith("EMP/")
    assert len(second["employee_code"].split("/")[1]) == 6
    first_number = int(first["employee_code"].split("-")[-1])
    assert int(second["employee_code"].split("/")[1]) == first_number + 1  # keeps counting
    again = client.get(f"/api/v1/employees/{first['id']}", headers=company_a.hr_headers).json()
    assert again["employee_code"] == first["employee_code"]  # never rewritten

    client.put(
        SETTINGS,
        headers=company_a.hr_headers,
        json={"values": {"hr.employee_code_separator": "none"}},
    )
    third = _hire(client, company_a)
    assert third["employee_code"].startswith("EMP0")


def test_C3_a_code_in_use_is_skipped(client, db, company_a):
    first = _hire(client, company_a)
    prefix, number = first["employee_code"].rsplit("-", 1)
    taken = f"{prefix}-{int(number) + 1:04d}"
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.get(Employee, uuid.UUID(first["id"])).employee_code = taken  # occupy the next code
    db.commit()
    nxt = _hire(client, company_a)
    assert nxt["employee_code"] == f"{prefix}-{int(number) + 2:04d}"


def test_C4_bad_formats_and_who_may_change(client, company_a):
    for values in (
        {"hr.employee_code_prefix": "a b"},
        {"hr.employee_code_prefix": "TOOLONGPREFIX"},
        {"hr.employee_code_digits": 2},
        {"hr.employee_code_digits": 9},
        {"hr.employee_code_separator": "."},
    ):
        resp = client.put(SETTINGS, headers=company_a.hr_headers, json={"values": values})
        assert resp.status_code == 422, (values, resp.text)
    refused = client.put(
        SETTINGS,
        headers=company_a.manager_headers,
        json={"values": {"hr.employee_code_prefix": "MGR"}},
    )
    assert refused.status_code == 403, refused.text
