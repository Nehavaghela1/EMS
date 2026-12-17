import uuid
from decimal import Decimal

from fastapi.testclient import TestClient

from tests.conftest import TenantContext


def test_pkg_61_to_64_salary_hike_feedback_continuous_and_summary(
    client: TestClient, company_a: TenantContext
):
    hike = client.post(
        "/api/v1/performance/review-rules/salary-hike",
        json={"current_salary": "100000.00", "hike_percentage": "10.00", "hike_amount": "5000.00"},
        headers=company_a.hr_headers,
    )
    assert hike.status_code == 200
    assert Decimal(hike.json()["new_salary"]) == Decimal("115000.00")

    fb = client.post(
        f"/api/v1/performance/appraisals/{uuid.uuid4()}/feedback",
        json={"feedback": "Requesting calibration review", "reopen_on_disagreement": True},
        headers=company_a.hr_headers,
    )
    assert fb.status_code == 200
    assert fb.json()["status"] == "reopened"

    cr = client.post(
        "/api/v1/performance/continuous-reviews",
        json={"employee_id": str(uuid.uuid4()), "notes": "Great Q4 progress", "rating": "4.5"},
        headers=company_a.hr_headers,
    )
    assert cr.status_code == 201

    sm = client.get("/api/v1/performance/summary-metrics", headers=company_a.hr_headers)
    assert sm.status_code == 200
    assert sm.json()["e_signature_enabled"] is True
