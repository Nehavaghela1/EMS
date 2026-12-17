import uuid
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.performance.models import PerformanceCycle
from tests.conftest import TenantContext


def test_weighted_score_band_and_publish(client: TestClient, db: Session, company_a: TenantContext):
    t = client.post(
        "/api/v1/performance/templates",
        json={
            "name": "Weighted 2026",
            "weights_enabled": True,
            "rating_decimal_places": 2,
            "publish_mode": "automatic",
            "allow_employee_feedback": True,
        },
        headers=company_a.hr_headers,
    )
    assert t.status_code == 201, t.text
    tid = t.json()["id"]

    client.put(
        f"/api/v1/performance/templates/{tid}/weights",
        json=[
            {"method": "goals", "weight": "60.00"},
            {"method": "review_questions", "weight": "40.00"},
        ],
        headers=company_a.hr_headers,
    )
    client.put(
        f"/api/v1/performance/templates/{tid}/rating-bands",
        json=[
            {"name": "Meets", "min_score": "3.00", "max_score": "4.00"},
            {"name": "Exceeds", "min_score": "4.01", "max_score": "5.00"},
        ],
        headers=company_a.hr_headers,
    )

    calc = client.post(
        f"/api/v1/performance/templates/{tid}/calculate-score",
        json={"scores_by_method": {"goals": "4.50", "review_questions": "4.00"}},
        headers=company_a.hr_headers,
    )
    assert calc.status_code == 200
    assert Decimal(calc.json()["final_score"]) == Decimal("4.30")
    assert calc.json()["band_name"] == "Exceeds"

    cyc = PerformanceCycle(
        company_id=company_a.company_id,
        name="Publish Cycle",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        template_id=uuid.UUID(tid),
    )
    db.add(cyc)
    db.commit()
    db.refresh(cyc)

    pub = client.post(
        f"/api/v1/performance/cycles/{cyc.id}/publish",
        headers=company_a.hr_headers,
    )
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    assert pub.json()["publish_mode"] == "automatic"
