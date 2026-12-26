"""Package 4: appraisal template rules (PERFORMANCE_SPEC section 2).

Covers what test_58 / test_59 did not: E3 (a cycle with no template behaves as
before), totals named in the message, band overlap and gap, the rater range,
the three independent hide-score switches, the in-use lock, and a grant-only
switch between view and configure.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.security import create_access_token
from app.core.time import utcnow
from app.modules.hr.models import Employee
from app.modules.identity.models import RolePermission, User, UserRole
from app.modules.performance.models import PerformanceCycle
from tests.conftest import TenantContext

BASE = "/api/v1/performance"


def _template(client: TestClient, headers: dict[str, str], **fields: object) -> str:
    body = {"name": f"T {uuid.uuid4().hex[:8]}", **fields}
    r = client.post(f"{BASE}/templates", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _message(resp) -> str:  # type: ignore[no-untyped-def]
    return str(resp.json()["error"]["message"])


def _employee(db: Session, company_id: uuid.UUID, code: str) -> tuple[Employee, dict[str, str]]:
    user = User(
        company_id=company_id,
        email=f"{code.lower()}-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="x",
        role=UserRole.employee,
        is_active=True,
    )
    db.add(user)
    db.flush()
    emp = Employee(
        company_id=company_id,
        user_id=user.id,
        employee_code=code,
        first_name="Pkg",
        last_name=code,
        email=user.email,
        hire_date=datetime.now(UTC).date(),
    )
    db.add(emp)
    db.commit()
    token = create_access_token(
        sub=str(user.id), company_id=str(company_id), role=UserRole.employee.value
    )
    return emp, {"Authorization": f"Bearer {token}"}


def _cycle(db: Session, company_id: uuid.UUID, template_id: str | None) -> PerformanceCycle:
    cyc = PerformanceCycle(
        company_id=company_id,
        name=f"Cycle {uuid.uuid4().hex[:6]}",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        template_id=uuid.UUID(template_id) if template_id else None,
    )
    db.add(cyc)
    db.commit()
    db.refresh(cyc)
    return cyc


# --- E3 ---------------------------------------------------------------------


def test_E3_a_cycle_without_a_template_behaves_as_before(
    client: TestClient, db: Session, company_a: TenantContext
):
    """A cycle created through the existing route has template_id null, and
    /my-appraisal shows the pre-template defaults for it. The existing cycle
    suite (test_6_1_6_2_cycles_and_goals.py, e.g. test_6_1_R1) runs unchanged."""
    start = (utcnow().date() + timedelta(days=1)).isoformat()
    end = (utcnow().date() + timedelta(days=30)).isoformat()
    r = client.post(
        f"{BASE}/cycles",
        json={"name": "No template", "start_date": start, "end_date": end},
        headers=company_a.hr_headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["template_id"] is None

    _, headers = _employee(db, company_a.company_id, "E3-1")
    mine = client.get(f"{BASE}/my-appraisal", headers=headers)
    assert mine.status_code == 200
    body = mine.json()
    assert body["cycle_name"] == "No template"
    assert body["includes_self_review"] is True
    assert body["includes_multi_rater"] is False
    assert body["includes_manager_review"] is True
    assert body["sections"] == []
    assert body["multi_raters"] is None
    assert body["rating_guideline"] is None


# --- totals and ranges --------------------------------------------------------


def test_weights_totalling_95_are_rejected_with_the_total(
    client: TestClient, company_a: TenantContext
):
    tid = _template(client, company_a.hr_headers, weights_enabled=True)
    r = client.put(
        f"{BASE}/templates/{tid}/weights",
        json=[{"method": "goals", "weight": "60"}, {"method": "kra", "weight": "35"}],
        headers=company_a.hr_headers,
    )
    assert r.status_code == 422
    assert "95" in _message(r)
    assert r.json()["error"]["details"]["field"] == "weights"


def test_normalization_totalling_105_is_rejected_with_the_total(
    client: TestClient, db: Session, company_a: TenantContext
):
    # Package 25: a template includes normalization only while the company switch is on.
    from tests.settings_helpers import set_company_setting

    set_company_setting(db, company_a.company_id, performance__normalization_on=True)
    dist = {"Outstanding": 20, "Excellent": 30, "Satisfactory": 40, "Needs Improvement": 15}
    r = client.post(
        f"{BASE}/templates",
        json={"name": "Norm", "includes_normalization": True, "normalization_distribution": dist},
        headers=company_a.hr_headers,
    )
    assert r.status_code == 422
    assert "105" in _message(r)
    assert r.json()["error"]["details"]["field"] == "normalization_distribution"

    dist["Needs Improvement"] = 10
    ok = client.post(
        f"{BASE}/templates",
        json={"name": "Norm", "includes_normalization": True, "normalization_distribution": dist},
        headers=company_a.hr_headers,
    )
    assert ok.status_code == 201, ok.text


def test_overlapping_bands_are_rejected_naming_both(client: TestClient, company_a: TenantContext):
    tid = _template(client, company_a.hr_headers)
    r = client.put(
        f"{BASE}/templates/{tid}/rating-bands",
        json=[
            {"name": "Excellent", "min_score": "3.1", "max_score": "4.0"},
            {"name": "Superb", "min_score": "3.5", "max_score": "4.5"},
        ],
        headers=company_a.hr_headers,
    )
    assert r.status_code == 422
    assert "Excellent" in _message(r) and "Superb" in _message(r)
    assert "overlap" in _message(r)


def test_bands_leaving_a_gap_are_rejected_naming_both(client: TestClient, company_a: TenantContext):
    tid = _template(client, company_a.hr_headers)
    r = client.put(
        f"{BASE}/templates/{tid}/rating-bands",
        json=[
            {"name": "Needs Improvement", "min_score": "1.1", "max_score": "2.0"},
            {"name": "Excellent", "min_score": "3.1", "max_score": "4.0"},
        ],
        headers=company_a.hr_headers,
    )
    assert r.status_code == 422
    assert "Needs Improvement" in _message(r) and "Excellent" in _message(r)
    assert "gap" in _message(r)

    touching = client.put(
        f"{BASE}/templates/{tid}/rating-bands",
        json=[
            {"name": "Needs Improvement", "min_score": "1.1", "max_score": "2.0"},
            {"name": "Satisfactory", "min_score": "2.1", "max_score": "3.0"},
        ],
        headers=company_a.hr_headers,
    )
    assert touching.status_code == 200, touching.text


def test_multi_rater_min_above_max_is_rejected(client: TestClient, company_a: TenantContext):
    r = client.post(
        f"{BASE}/templates",
        json={"name": "MR range", "multi_rater_min": 5, "multi_rater_max": 3},
        headers=company_a.hr_headers,
    )
    assert r.status_code == 422
    assert r.json()["error"]["details"]["field"] == "multi_rater_min"

    tid = _template(client, company_a.hr_headers, multi_rater_min=1, multi_rater_max=3)
    upd = client.put(
        f"{BASE}/templates/{tid}", json={"multi_rater_min": 5}, headers=company_a.hr_headers
    )
    assert upd.status_code == 422


# --- hide score switches ----------------------------------------------------


def test_each_hide_score_switch_hides_only_its_own_audience(
    client: TestClient, company_a: TenantContext
):
    flags = {
        "hide_score_from_appraisee": "appraisee",
        "hide_score_from_multi_raters": "multi_rater",
        "hide_score_from_reviewers": "reviewer",
    }
    audiences = ["administrator", "appraisee", "multi_rater", "reviewer"]
    for flag, hidden_from in flags.items():
        tid = _template(client, company_a.hr_headers, **{flag: True})
        for audience in audiences:
            r = client.post(
                f"{BASE}/templates/{tid}/calculate-score",
                json={"scores_by_method": {"goals": "4.0"}, "audience": audience},
                headers=company_a.hr_headers,
            )
            assert r.status_code == 200, r.text
            hidden = audience == hidden_from
            assert r.json()["score_hidden"] is hidden, (flag, audience)
            if hidden:
                assert r.json()["final_score"] is None
            else:
                assert Decimal(r.json()["final_score"]) == Decimal("4.0")


def test_round_off_and_empty_modules(client: TestClient, company_a: TenantContext):
    tid = _template(client, company_a.hr_headers, weights_enabled=True)
    client.put(
        f"{BASE}/templates/{tid}/weights",
        json=[{"method": "goals", "weight": "50"}, {"method": "kra", "weight": "50"}],
        headers=company_a.hr_headers,
    )
    calc = lambda: client.post(  # noqa: E731
        f"{BASE}/templates/{tid}/calculate-score",
        json={"scores_by_method": {"goals": "4.6"}},
        headers=company_a.hr_headers,
    ).json()["final_score"]
    # include_empty_modules defaults on: the missing KRA counts as 0 at 50%.
    assert Decimal(calc()) == Decimal("2.3")
    client.put(
        f"{BASE}/templates/{tid}",
        json={"include_empty_modules": False},
        headers=company_a.hr_headers,
    )
    assert Decimal(calc()) == Decimal("4.6")
    client.put(
        f"{BASE}/templates/{tid}", json={"round_off_score": True}, headers=company_a.hr_headers
    )
    assert Decimal(calc()) == Decimal("5")


# --- tenant and in-use rules -------------------------------------------------


def test_another_companys_template_is_404(
    client: TestClient, company_a: TenantContext, company_b: TenantContext
):
    tid = _template(client, company_a.hr_headers)
    for method, path, body in [
        ("get", f"{BASE}/templates/{tid}", None),
        ("put", f"{BASE}/templates/{tid}", {"name": "Stolen"}),
        ("delete", f"{BASE}/templates/{tid}", None),
        ("put", f"{BASE}/templates/{tid}/weights", []),
        ("get", f"{BASE}/templates/{tid}/rating-bands", None),
    ]:
        r = client.request(method, path, json=body, headers=company_b.hr_headers)
        assert r.status_code == 404, (method, path, r.status_code)


def test_a_template_in_use_cannot_change_its_structure(
    client: TestClient, db: Session, company_a: TenantContext
):
    tid = _template(client, company_a.hr_headers)
    _cycle(db, company_a.company_id, tid)
    h = company_a.hr_headers

    listed = {t["id"]: t for t in client.get(f"{BASE}/templates", headers=h).json()}
    assert listed[tid]["cycle_count"] == 1

    assert (
        client.put(f"{BASE}/templates/{tid}", json={"includes_multi_rater": True}, headers=h)
    ).status_code == 409
    assert (
        client.put(
            f"{BASE}/templates/{tid}/weights",
            json=[{"method": "goals", "weight": "100"}],
            headers=h,
        )
    ).status_code == 409
    assert (
        client.put(
            f"{BASE}/templates/{tid}/sections",
            json=[{"review_type": "self", "method": "goals"}],
            headers=h,
        )
    ).status_code == 409
    assert (
        client.put(
            f"{BASE}/templates/{tid}/rating-bands",
            json=[{"name": "All", "min_score": "0", "max_score": "5"}],
            headers=h,
        )
    ).status_code == 409
    # Name and description stay editable.
    renamed = client.put(f"{BASE}/templates/{tid}", json={"name": "Renamed"}, headers=h)
    assert renamed.status_code == 200, renamed.text

    by_template = client.get(f"{BASE}/cycles", params={"template_id": tid}, headers=h)
    assert by_template.status_code == 200
    assert [c["template_id"] for c in by_template.json()["items"]] == [tid]


def test_view_grant_reads_configure_grant_writes_only_the_grant_changes(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    tid = _template(client, h)
    grant = RolePermission(
        company_id=company_a.company_id,
        role=UserRole.hr_admin.value,
        permission_key="performance.templates",  # 9A F: template writes have their own key
        level=PermissionLevel.view.value,
        scope=PermissionScope.company.value,
    )
    db.add(grant)
    db.commit()

    assert client.get(f"{BASE}/templates/{tid}", headers=h).status_code == 200
    assert client.post(f"{BASE}/templates", json={"name": "V"}, headers=h).status_code == 403
    assert client.put(f"{BASE}/templates/{tid}", json={"name": "V"}, headers=h).status_code == 403
    assert client.delete(f"{BASE}/templates/{tid}", headers=h).status_code == 403

    grant.level = PermissionLevel.configure.value
    db.commit()

    assert client.post(f"{BASE}/templates", json={"name": "V"}, headers=h).status_code == 201
    assert client.put(f"{BASE}/templates/{tid}", json={"name": "V2"}, headers=h).status_code == 200
    assert client.delete(f"{BASE}/templates/{tid}", headers=h).status_code == 200


def test_raters_are_managed_only_by_the_employee_chain_or_hr(
    client: TestClient, db: Session, company_a: TenantContext
):
    emp, emp_h = _employee(db, company_a.company_id, "RT-1")
    peer, peer_h = _employee(db, company_a.company_id, "RT-2")
    other, _ = _employee(db, company_a.company_id, "RT-3")
    tid = _template(client, company_a.hr_headers, includes_multi_rater=True, multi_rater_max=3)
    cyc = _cycle(db, company_a.company_id, tid)
    types = client.get(f"{BASE}/multi-rater-types", headers=company_a.hr_headers).json()
    body = {"employee_id": str(emp.id), "rater_id": str(other.id), "rater_type_id": types[0]["id"]}

    # A colleague outside the chain cannot add, list or remove raters for emp.
    assert (
        client.post(f"{BASE}/cycles/{cyc.id}/raters", json=body, headers=peer_h).status_code == 404
    )
    added = client.post(f"{BASE}/cycles/{cyc.id}/raters", json=body, headers=emp_h)
    assert added.status_code == 201, added.text
    listed = client.get(
        f"{BASE}/cycles/{cyc.id}/raters", params={"employee_id": str(emp.id)}, headers=peer_h
    )
    assert listed.status_code == 404
    assert client.delete(f"{BASE}/raters/{added.json()['id']}", headers=peer_h).status_code == 404
    assert client.delete(f"{BASE}/raters/{added.json()['id']}", headers=emp_h).status_code == 200


def test_guideline_document_link_and_rating_guideline_reach_the_employee(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    tid = _template(client, h, show_rating_guideline=True)
    bad = client.put(
        f"{BASE}/templates/{tid}/sections",
        json=[{"review_type": "self", "method": "goals", "guideline_document_url": "javascript:x"}],
        headers=h,
    )
    assert bad.status_code == 422
    ok = client.put(
        f"{BASE}/templates/{tid}/sections",
        json=[{"review_type": "self", "method": "goals", "guideline_document_url": "/files/g.pdf"}],
        headers=h,
    )
    assert ok.status_code == 200, ok.text
    client.put(
        f"{BASE}/templates/{tid}/rating-bands",
        json=[{"name": "All", "min_score": "0", "max_score": "5"}],
        headers=h,
    )
    _cycle(db, company_a.company_id, tid)
    _, emp_h = _employee(db, company_a.company_id, "GL-1")
    mine = client.get(f"{BASE}/my-appraisal", headers=emp_h).json()
    assert mine["sections"][0]["guideline_document_url"] == "/files/g.pdf"
    assert [b["name"] for b in mine["rating_guideline"]] == ["All"]

    client.put(f"{BASE}/templates/{tid}", json={"show_rating_guideline": False}, headers=h)
    assert client.get(f"{BASE}/my-appraisal", headers=emp_h).json()["rating_guideline"] is None
