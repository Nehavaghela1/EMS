"""Phase 6 offboarding — exit reasons as a fixed list.

X1  The company offers every reason by default; the form lists them with their kind.
X2  A resignation takes a voluntary reason and a termination an involuntary one; a
    reason the company switched off, or of the wrong kind, is 422. With no reason given,
    exits work exactly as before.
X3  When the company requires a reason, an exit without one is 422.
X4  The attrition report counts approved exits in a date range by reason; withdrawing a
    resignation clears its reason. HR level only.
"""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.identity.models import UserRole
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_4_3_profile_changes import _headers

URL = "/api/v1/employees"
SETTINGS = "/api/v1/companies/me/settings"


def _resign(client: TestClient, headers: dict, emp_id, code: str | None):
    today = default_company_today()
    body = {
        "resignation_date": str(today),
        "last_working_date": str(today + timedelta(days=30)),
        "reason": "Moving on",
    }
    if code is not None:
        body["reason_code"] = code
    return client.post(f"{URL}/{emp_id}/resignation", headers=headers, json=body)


def _terminate(client: TestClient, tenant: TenantContext, emp_id, code: str | None):
    body = {"termination_date": str(default_company_today()), "reason": "Ended"}
    if code is not None:
        body["reason_code"] = code
    return client.post(f"{URL}/{emp_id}/terminate", headers=tenant.hr_headers, json=body)


def test_X1_reasons_offered(client, company_a):
    reasons = client.get(f"{URL}/exit-reasons", headers=company_a.employee_headers).json()
    kinds = {r["code"]: r["kind"] for r in reasons}
    assert kinds["better_opportunity"] == "voluntary"
    assert kinds["misconduct"] == "involuntary"
    client.put(
        SETTINGS,
        headers=company_a.hr_headers,
        json={"values": {"hr.exit_reasons": ["relocation", "performance"]}},
    )
    reasons = client.get(f"{URL}/exit-reasons", headers=company_a.hr_headers).json()
    assert [r["code"] for r in reasons] == ["relocation", "performance"]


def test_X2_kind_and_offered(client, db: Session, company_a):
    emp, user = _emp(client, db, company_a, UserRole.employee)
    h = _headers(user, company_a)
    assert _resign(client, h, emp.id, "misconduct").status_code == 422
    assert _resign(client, h, emp.id, "made_up").status_code == 422
    ok = _resign(client, h, emp.id, "relocation")
    assert ok.status_code == 200, ok.text
    assert ok.json()["exit_reason_code"] == "relocation"

    other, _ = _emp(client, db, company_a, None)
    assert _terminate(client, company_a, other.id, "relocation").status_code == 422
    client.put(
        SETTINGS,
        headers=company_a.hr_headers,
        json={"values": {"hr.exit_reasons": ["relocation"]}},
    )
    assert _terminate(client, company_a, other.id, "performance").status_code == 422
    plain, _ = _emp(client, db, company_a, None)
    assert _terminate(client, company_a, plain.id, None).status_code == 200


def test_X3_reason_required(client, db: Session, company_a):
    client.put(
        SETTINGS, headers=company_a.hr_headers, json={"values": {"hr.exit_reason_required": True}}
    )
    emp, _ = _emp(client, db, company_a, None)
    missing = _terminate(client, company_a, emp.id, None)
    assert missing.status_code == 422 and "reason" in missing.text
    assert _terminate(client, company_a, emp.id, "redundancy").status_code == 200


def test_X4_attrition_report(client, db: Session, company_a):
    today = default_company_today()
    for code in ("performance", "performance", "redundancy", None):
        emp, _ = _emp(client, db, company_a, None)
        assert _terminate(client, company_a, emp.id, code).status_code == 200
    withdrawn, w_user = _emp(client, db, company_a, UserRole.employee)
    wh = _headers(w_user, company_a)
    assert _resign(client, wh, withdrawn.id, "health").status_code == 200
    assert client.post(f"{URL}/{withdrawn.id}/resignation/withdraw", headers=wh).status_code == 200
    got = client.get(f"{URL}/{withdrawn.id}", headers=company_a.hr_headers).json()
    assert got["exit_reason_code"] is None

    resp = client.get(
        f"{URL}/reports/attrition?date_from={today - timedelta(days=1)}&date_to={today}",
        headers=company_a.hr_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    counts = {r["code"]: r["count"] for r in body["by_reason"]}
    assert counts == {"performance": 2, "redundancy": 1, None: 1}
    assert body["total"] == 4
    assert body["by_reason"][0]["label"] == "Performance"
    bad = client.get(
        f"{URL}/reports/attrition?date_from={today}&date_to={today - timedelta(days=1)}",
        headers=company_a.hr_headers,
    )
    assert bad.status_code == 422
    for headers in (company_a.manager_headers, company_a.employee_headers):
        assert (
            client.get(
                f"{URL}/reports/attrition?date_from={today}&date_to={today}", headers=headers
            ).status_code
            == 403
        )
