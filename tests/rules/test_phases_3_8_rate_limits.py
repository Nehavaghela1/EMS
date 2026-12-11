"""Every rate-limited write route added in phases 3 to 8 returns 429 once its limit is
passed (the standing rule: every limited route has a 429 test). Each route is called with
a body or id that is refused anyway; the limiter counts the calls all the same."""

import uuid

import pytest
from fastapi.testclient import TestClient

from tests.conftest import TenantContext

X = str(uuid.uuid4())

# (method, path, body, limit per minute)
# Bodies that pass the schema (a body refused by the schema never reaches the limited
# function, so it is not counted) and then fail or repeat harmlessly.
FLOW = {"form": "leave", "name": "Rate limited", "levels": [{"kind": "reporting_manager"}]}
SWITCH = {"changes": [{"event": "unknown", "recipient": "employee", "in_app": True, "email": True}]}
ADJUSTMENT = {
    "employee_id": X,
    "month": 1,
    "year": 2030,
    "kind": "earning",
    "category": "bonus",
    "label": "Bonus",
    "amount": "1.00",
}
OT = {"name": "Rate limited", "multiplier": "2.0", "wage_base": "basic"}
HOLD = {"employee_id": X, "month": 1, "year": 2030, "reason": "Held"}

ROUTES = [
    ("POST", "/api/v1/groups", {"name": "Rate limited"}, 30),
    ("PUT", f"/api/v1/groups/{X}", {"name": "Rate limited"}, 30),
    ("DELETE", f"/api/v1/groups/{X}", None, 30),
    ("POST", "/api/v1/approval-flows", FLOW, 30),
    ("PUT", f"/api/v1/approval-flows/{X}", FLOW, 30),
    ("DELETE", f"/api/v1/approval-flows/{X}", None, 30),
    ("POST", f"/api/v1/approvals/{X}/decision", {"approve": True}, 30),
    ("PUT", "/api/v1/templates/unknown.key", {"subject": "S", "body": "B"}, 30),
    ("DELETE", "/api/v1/templates/unknown.key", None, 30),
    ("PUT", "/api/v1/notification-events", SWITCH, 30),
    ("POST", "/api/v1/profile-changes", {"changes": {"phone": "9876500001"}}, 10),
    ("POST", f"/api/v1/profile-changes/{X}/cancel", None, 30),
    ("POST", f"/api/v1/letters/{X}/cancel", None, 30),
    ("POST", f"/api/v1/letters/requests/{X}/issue", None, 30),
    ("POST", f"/api/v1/letters/requests/{X}/reject", {"reason": "No"}, 30),
    ("POST", "/api/v1/letters/issue", {"employee_id": X, "letter_type": "relieving"}, 30),
    ("POST", "/api/v1/clearance-checklist", {"function": "it", "label": "Laptop"}, 30),
    ("DELETE", f"/api/v1/clearance-checklist/{X}", None, 30),
    ("POST", "/api/v1/attendance-policies", {"name": "Rate limited"}, 30),
    ("PUT", f"/api/v1/attendance-policies/{X}", {"name": "Rate limited"}, 30),
    ("DELETE", f"/api/v1/attendance-policies/{X}", None, 30),
    ("POST", "/api/v1/work-calendars", {"name": "W", "location_id": X}, 30),
    ("PUT", f"/api/v1/work-calendars/{X}", {"name": "W", "location_id": X}, 30),
    ("DELETE", f"/api/v1/work-calendars/{X}", None, 30),
    ("POST", "/api/v1/leave-year/change", {"start_month": 1}, 5),
    ("POST", "/api/v1/payroll/adjustments", ADJUSTMENT, 30),
    ("DELETE", f"/api/v1/payroll/adjustments/{X}", None, 30),
    ("POST", "/api/v1/payroll/adjustments/work-out", {"month": 1, "year": 2030}, 10),
    ("PUT", f"/api/v1/payroll/adjustments/{X}", {"amount": "1.00"}, 30),
    ("POST", "/api/v1/payroll/holds", HOLD, 30),
    ("POST", f"/api/v1/payroll/holds/{X}/release", None, 30),
    ("PUT", f"/api/v1/payroll/statutory-overrides/{X}", {"pf_enabled": False}, 30),
    ("DELETE", f"/api/v1/payroll/statutory-overrides/{X}", None, 30),
    ("POST", "/api/v1/payroll/overtime-policies", OT, 30),
    ("PUT", f"/api/v1/payroll/overtime-policies/{X}", OT, 30),
    ("DELETE", f"/api/v1/payroll/overtime-policies/{X}", None, 30),
]


@pytest.mark.parametrize(("method", "path", "body", "limit"), ROUTES, ids=lambda v: str(v))
def test_limited_route_returns_429(
    client: TestClient,
    limits_on,
    company_a: TenantContext,
    method: str,
    path: str,
    body: dict | None,
    limit: int,
):
    codes = [
        client.request(method, path, headers=company_a.hr_headers, json=body).status_code
        for _ in range(limit + 2)
    ]
    assert 429 in codes, (method, path, sorted(set(codes)))
    assert codes.index(429) == limit, (method, path, codes.index(429))
