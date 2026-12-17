from fastapi.testclient import TestClient

from tests.conftest import TenantContext


def test_kra_skill_competency_potential_nine_box(
    client: TestClient, company_a: TenantContext, company_b: TenantContext
):
    kra = client.post(
        "/api/v1/performance/kras",
        json={"title": "Deliver Q4 Roadmap", "weightage": "40.00"},
        headers=company_a.hr_headers,
    )
    assert kra.status_code == 201
    assert len(client.get("/api/v1/performance/kras", headers=company_a.hr_headers).json()) == 1
    assert (
        client.delete(
            f"/api/v1/performance/kras/{kra.json()['id']}", headers=company_b.hr_headers
        ).status_code
        == 404
    )

    skill = client.post(
        "/api/v1/performance/skills",
        json={"name": "TypeScript", "skill_level": "expert", "weightage": "30.00"},
        headers=company_a.hr_headers,
    )
    assert skill.status_code == 201

    comp = client.post(
        "/api/v1/performance/competencies",
        json={"name": "Ownership", "category": "leadership"},
        headers=company_a.hr_headers,
    )
    assert comp.status_code == 201

    bands = client.put(
        "/api/v1/performance/potential-bands",
        json=[
            {"name": "Low", "min_score": "1.0", "max_score": "2.5", "display_order": 1},
            {"name": "High", "min_score": "2.6", "max_score": "5.0", "display_order": 2},
        ],
        headers=company_a.hr_headers,
    )
    assert bands.status_code == 200
    assert len(bands.json()) == 2

    nb = client.get("/api/v1/performance/nine-box", headers=company_a.hr_headers)
    assert nb.status_code == 200
    assert len(nb.json()["boxes"]) == 9
