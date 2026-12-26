"""Package 25, Phase 1, finding 12: hike approval is checked against the hike budget.

The budget is the cycle's default hike percentage on each hike row's current salary
(rounded per person, like the step-7 calculator). Approving while the hike rows give
more than that is refused with 409 unless HR gives a reason, which is audited.
Persona: HR (performance.hike configure, company).
"""

# ruff: noqa: F811
from datetime import timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.performance.cycle_service import hike_overspend
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_10_appraisal_cycle import API, _cycle, _periods, _salary, team  # noqa: F401


def _hike_cycle(client: TestClient, team: dict[str, Any], percent: str = "10") -> str:
    from tests.rules.test_5_3_mid_month_raise import _structure

    hr = team["hr"]
    structure = _structure(client, hr)
    _salary(client, hr, team["a"][0].id, "600000.00", structure)
    _salary(client, hr, team["b"][0].id, "400000.00", structure)
    cid = _cycle(client, hr, None, kind="hike")["id"]
    body: dict[str, Any] = {
        "periods": _periods(),
        "salary_currency": "INR",
        "hike_push_at": (utcnow() + timedelta(days=30)).isoformat(),
        "applicability": [{"field": "role", "op": "in", "values": ["employee"]}],
        "default_hike_percent": percent,
    }
    r = client.patch(f"{API}/appraisal-cycles/{cid}", json=body, headers=hr)
    assert r.status_code == 200, r.text
    assert client.post(f"{API}/appraisal-cycles/{cid}/submit", headers=hr).status_code == 200
    r = client.post(f"{API}/appraisal-cycles/{cid}/start", headers=hr)
    assert r.status_code == 200, r.text
    return cid


def _propose(client: TestClient, hr: dict[str, str], cid: str, emp_id: Any, pct: str) -> None:
    r = client.put(
        f"{API}/appraisal-cycles/{cid}/hikes/{emp_id}", json={"hike_percent": pct}, headers=hr
    )
    assert r.status_code == 200, r.text


def _status(client: TestClient, hr: dict[str, str], cid: str) -> dict[str, Any]:
    r = client.get(f"{API}/appraisal-cycles/{cid}/hikes/budget-status", headers=hr)
    assert r.status_code == 200, r.text
    return r.json()


def test_H1_within_budget_approves_and_the_status_shows_the_numbers(
    client: TestClient, team: dict[str, Any]
):
    hr = team["hr"]
    cid = _hike_cycle(client, team)
    # Budget 10% of 600000 + 400000 = 100000. Asha 12% (72000) + Bilal 7% (28000) = 100000.
    _propose(client, hr, cid, team["a"][0].id, "12")
    _propose(client, hr, cid, team["b"][0].id, "7")
    s = _status(client, hr, cid)
    assert s == {
        "budget_set": True,
        "budget": "100000.00",
        "allocated": "100000.00",
        "over_by": "0.00",
        "currency": "INR",
    }
    r = client.post(f"{API}/appraisal-cycles/{cid}/hikes/approve", headers=hr)
    assert r.status_code == 200, r.text
    assert {h["status"] for h in r.json()} == {"approved"}


def test_H2_over_budget_is_refused_and_nothing_is_approved(
    client: TestClient, team: dict[str, Any]
):
    hr = team["hr"]
    cid = _hike_cycle(client, team)
    _propose(client, hr, cid, team["a"][0].id, "12")
    _propose(client, hr, cid, team["b"][0].id, "8")  # 72000 + 32000 = 104000
    assert _status(client, hr, cid)["over_by"] == "4000.00"
    r = client.post(f"{API}/appraisal-cycles/{cid}/hikes/approve", headers=hr)
    assert r.status_code == 409, r.text
    assert "4000.00 over" in r.text
    hikes = client.get(f"{API}/appraisal-cycles/{cid}/hikes", headers=hr).json()
    assert {h["status"] for h in hikes} == {"proposed"}
    # A blank reason is no reason.
    r = client.post(
        f"{API}/appraisal-cycles/{cid}/hikes/approve",
        json={"over_budget_reason": "   "},
        headers=hr,
    )
    assert r.status_code == 409


def test_H3_over_budget_with_a_reason_approves_and_is_audited(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    hr = team["hr"]
    cid = _hike_cycle(client, team)
    _propose(client, hr, cid, team["a"][0].id, "12")
    _propose(client, hr, cid, team["b"][0].id, "8")
    r = client.post(
        f"{API}/appraisal-cycles/{cid}/hikes/approve",
        json={"over_budget_reason": "Retention for two key people"},
        headers=hr,
    )
    assert r.status_code == 200, r.text
    row = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.action == "APPRAISAL_HIKES_APPROVED",
        )
        .order_by(AuditLog.created_at.desc())
    ).first()
    assert row is not None
    assert row.details["over_by"] == "4000.00"
    assert row.details["budget"] == "100000.00"
    assert row.details["over_budget_reason"] == "Retention for two key people"


def test_H4_batches_cannot_step_past_the_budget(client: TestClient, team: dict[str, Any]):
    """Approved rows still count: approving one within budget, then raising the other,
    is checked against the whole cycle."""
    hr = team["hr"]
    cid = _hike_cycle(client, team)
    _propose(client, hr, cid, team["a"][0].id, "12")  # 72000
    _propose(client, hr, cid, team["b"][0].id, "7")  # 28000: exactly the 100000 budget
    assert client.post(f"{API}/appraisal-cycles/{cid}/hikes/approve", headers=hr).status_code == 200
    # Bilal back to proposed at 8% (32000). On its own that is under Bilal's 40000 share,
    # but with Asha's approved 72000 the cycle gives 104000.
    _propose(client, hr, cid, team["b"][0].id, "8")
    r = client.post(f"{API}/appraisal-cycles/{cid}/hikes/approve", headers=hr)
    assert r.status_code == 409, r.text


def test_H5_a_hike_cycle_cannot_start_without_its_budget(client: TestClient, team: dict[str, Any]):
    """So every started hike cycle is checked: the default percentage is required."""
    hr = team["hr"]
    cid = _cycle(client, hr, None, kind="hike")["id"]
    client.patch(
        f"{API}/appraisal-cycles/{cid}",
        json={
            "periods": _periods(),
            "salary_currency": "INR",
            "hike_push_at": (utcnow() + timedelta(days=30)).isoformat(),
            "applicability": [{"field": "role", "op": "in", "values": ["employee"]}],
        },
        headers=hr,
    )
    assert client.post(f"{API}/appraisal-cycles/{cid}/submit", headers=hr).status_code == 409


def test_H6_roles_and_another_company(
    client: TestClient, team: dict[str, Any], company_b: TenantContext
):
    cid = _hike_cycle(client, team)
    url = f"{API}/appraisal-cycles/{cid}/hikes/budget-status"
    assert client.get(url, headers=team["mgr"][1]).status_code == 403
    assert client.get(url, headers=company_b.hr_headers).status_code == 404


def test_H7_overspend_is_rounded_per_person_half_up():
    # 333333.33 * 7.5% = 24999.99975 -> 25000.00 per person (half-up), so the budget is
    # 25000.00, and a new salary of 358333.33 gives exactly that: nothing over.
    budget, allocated, over = hike_overspend(
        [(Decimal("333333.33"), Decimal("358333.33"))], Decimal("7.5")
    )
    assert (budget, allocated, over) == (Decimal("25000.00"), Decimal("25000.00"), Decimal("0"))
    budget, allocated, over = hike_overspend(
        [(Decimal("333333.33"), Decimal("358333.34"))], Decimal("7.5")
    )
    assert over == Decimal("0.01")
    assert hike_overspend([(Decimal("100"), Decimal("120"))], None) == (
        None,
        Decimal("20.00"),
        Decimal("0"),
    )
