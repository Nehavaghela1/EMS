"""Package 10: the appraisal cycle, the three forms and the manager dashboard.

PERFORMANCE_SPEC 38-57, DECISIONS D5-D7. Each test names the prompt item it proves.
"""

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.core.time import utcnow
from app.modules.hr.models import Department, Employee
from app.modules.identity.models import User, UserRole
from app.modules.payroll.models import EmployeeSalary
from app.modules.performance.models import (
    AppraisalTemplate,
    AppraisalTemplateSection,
    PerformanceCompetency,
)
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today

API = "/api/v1/performance"


# --- helpers -------------------------------------------------------------------------


def _person(
    db: Session,
    company_id: uuid.UUID,
    first: str,
    role: UserRole = UserRole.employee,
    manager: Employee | None = None,
    level: str | None = None,
    department_id: uuid.UUID | None = None,
) -> tuple[Employee, dict[str, str]]:
    tag = uuid.uuid4().hex[:8]
    u = User(
        company_id=company_id,
        email=f"p10-{tag}@example.com",
        hashed_password="x",
        role=role,
        is_active=True,
    )
    db.add(u)
    db.flush()
    e = Employee(
        company_id=company_id,
        user_id=u.id,
        employee_code=f"P{tag[:6].upper()}",
        first_name=first,
        last_name="Test",
        email=u.email,
        hire_date=utcnow().date() - timedelta(days=400),
        reporting_manager_id=manager.id if manager else None,
        level=level,
        department_id=department_id,
    )
    db.add(e)
    db.commit()
    db.refresh(e)
    token = create_access_token(sub=str(u.id), company_id=str(company_id), role=role.value)
    return e, {"Authorization": f"Bearer {token}"}


def _template(
    client: TestClient,
    hr: dict[str, str],
    *,
    normalization: bool = False,
    multi_rater: bool = True,
    approval: bool = False,
    levels: int = 1,
) -> str:
    r = client.post(
        f"{API}/templates",
        json={
            "name": f"T {uuid.uuid4().hex[:6]}",
            "includes_multi_rater": multi_rater,
            "includes_normalization": normalization,
            "weights_enabled": True,
            "rating_allow_na": True,
            "multi_rater_can_view_self_appraisal": True,
            "normalization_distribution": (
                {"Low": 20, "Good": 60, "Top": 20} if normalization else None
            ),
        },
        headers=hr,
    )
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    sections = [
        {
            "review_type": rt,
            "method": m,
            "enabled": True,
            "has_ratings": m == "competency",
            "has_comments": True,
            "ratings_mandatory": m == "competency",
            "comments_mandatory": False,
            "display_order": i,
        }
        for rt in ("self", "multi_rater", "manager")
        for i, m in enumerate(("competency", "kra"))
    ]
    assert (
        client.put(f"{API}/templates/{tid}/sections", json=sections, headers=hr).status_code == 200
    )
    lv = [
        {
            "level_order": n,
            "source": "reporting_to",
            "depth": n,
            "requires_approval": approval and n == levels,
        }
        for n in range(1, levels + 1)
    ]
    assert (
        client.put(f"{API}/templates/{tid}/reviewer-levels", json=lv, headers=hr).status_code == 200
    )
    bands = [
        {"name": "Low", "min_score": "0", "max_score": "2.49", "display_order": 0},
        {"name": "Good", "min_score": "2.5", "max_score": "3.99", "display_order": 1},
        {"name": "Top", "min_score": "4", "max_score": "5", "display_order": 2},
    ]
    assert (
        client.put(f"{API}/templates/{tid}/rating-bands", json=bands, headers=hr).status_code == 200
    )
    w = [{"method": "competency", "weight": "100"}]
    assert client.put(f"{API}/templates/{tid}/weights", json=w, headers=hr).status_code == 200
    return tid


def _periods(days_before: int = 10, days_after: int = 30) -> dict[str, Any]:
    today = utcnow().date()
    start = (today - timedelta(days=days_before)).isoformat()
    end = (today + timedelta(days=days_after)).isoformat()
    return {"process": {"start": start, "end": end}}


def _cycle(client: TestClient, hr: dict[str, str], template_id: str | None, **kw: Any) -> dict:
    today = utcnow().date()
    body = {
        "name": f"Cycle {uuid.uuid4().hex[:6]}",
        "template_id": template_id,
        "start_date": (today - timedelta(days=365)).isoformat(),
        "end_date": (today - timedelta(days=1)).isoformat(),
        **kw,
    }
    r = client.post(f"{API}/appraisal-cycles", json=body, headers=hr)
    assert r.status_code == 201, r.text
    return r.json()


def _ready(client: TestClient, hr: dict[str, str], cid: str, codes: list[str]) -> dict:
    """Periods set and the roster limited to the given employee codes."""
    r = client.patch(
        f"{API}/appraisal-cycles/{cid}",
        json={
            "periods": _periods(),
            "applicability": [{"field": "role", "op": "in", "values": ["employee", "manager"]}],
        },
        headers=hr,
    )
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/appraisal-cycles/{cid}/submit", headers=hr)
    assert r.status_code == 200, r.text
    roster = client.get(f"{API}/appraisal-cycles/{cid}/roster", headers=hr).json()
    for row in roster:
        if row["employee_code"] not in codes:
            d = client.delete(
                f"{API}/appraisal-cycles/{cid}/roster/{row['employee_id']}", headers=hr
            )
            assert d.status_code == 200, d.text
    return r.json()


def _competencies(db: Session, company_id: uuid.UUID, n: int = 2) -> list[str]:
    ids = []
    for i in range(n):
        c = PerformanceCompetency(company_id=company_id, name=f"Comp {i} {uuid.uuid4().hex[:4]}")
        db.add(c)
        db.flush()
        ids.append(str(c.id))
    db.commit()
    return ids


def _form_url(cid: str, ftype: str, emp_id: Any, level: int = 0) -> str:
    return f"{API}/appraisal-cycles/{cid}/forms/{ftype}/{emp_id}?level={level}"


def _rate_all(form: dict, rating: str) -> list[dict]:
    out = []
    for s in form["sections"]:
        for i in s["items"]:
            out.append(
                {
                    "method": s["method"],
                    "item_key": i["item_key"],
                    "rating": rating if s["has_ratings"] else None,
                    "comment": "Solid work this year.",
                }
            )
    return out


@pytest.fixture
def team(client: TestClient, db: Session, company_a: TenantContext) -> dict[str, Any]:
    """A manager with two reportees and a second-level manager above them."""
    cid = company_a.company_id
    for e in db.scalars(select(Employee).where(Employee.company_id == cid)):
        e.is_active = False  # only the people made here are in the population
    db.commit()
    boss, boss_h = _person(db, cid, "Boss", UserRole.manager, level="L3")
    mgr, mgr_h = _person(db, cid, "Mona", UserRole.manager, manager=boss, level="L2")
    a, a_h = _person(db, cid, "Asha", manager=mgr, level="L1")
    b, b_h = _person(db, cid, "Bilal", manager=mgr, level="L1")
    other_mgr, other_h = _person(db, cid, "Omar", UserRole.manager, manager=boss, level="L2")
    comps = _competencies(db, cid)
    return {
        "hr": company_a.hr_headers,
        "boss": (boss, boss_h),
        "mgr": (mgr, mgr_h),
        "a": (a, a_h),
        "b": (b, b_h),
        "other_mgr": (other_mgr, other_h),
        "comps": comps,
        "codes": [a.employee_code, b.employee_code],
    }


def _started(client: TestClient, team: dict[str, Any], **tmpl: Any) -> tuple[str, str]:
    hr = team["hr"]
    tid = _template(client, hr, **tmpl)
    c = _cycle(client, hr, tid)
    _ready(client, hr, c["id"], team["codes"])
    r = client.post(f"{API}/appraisal-cycles/{c['id']}/start", headers=hr)
    assert r.status_code == 200, r.text
    return c["id"], tid


# --- A: the wizard -------------------------------------------------------------------------


def test_A0_A1_template_scratch_and_hike_only_and_the_step_count(
    client: TestClient, team: dict[str, Any], db: Session, company_a: TenantContext
):
    hr = team["hr"]
    plain = _cycle(client, hr, _template(client, hr))
    assert plain["source"] == "template"
    # Steps 7 and 8 appear only when chosen: with both off the count is eight.
    assert [s["key"] for s in plain["steps"]] == [
        "basic",
        "applicability",
        "self",
        "multi_rater",
        "manager",
        "ratings",
        "publish",
        "periods",
    ]
    # Package 25: a normalization template needs the company switch on.
    from tests.settings_helpers import set_company_setting

    set_company_setting(db, company_a.company_id, performance__normalization_on=True)
    norm = _cycle(client, hr, _template(client, hr, normalization=True))
    r = client.patch(
        f"{API}/appraisal-cycles/{norm['id']}",
        json={"config": {"modules": {"hike": True}}},
        headers=hr,
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["steps"]) == 10
    assert [s["number"] for s in r.json()["steps"]] == list(range(1, 11))

    scratch = _cycle(client, hr, None)
    assert scratch["source"] == "scratch"
    assert scratch["config"]["modules"]["self"] is True

    hike = _cycle(client, hr, None, kind="hike")
    assert [s["key"] for s in hike["steps"]] == ["basic", "applicability", "hike", "periods"]
    bad = client.post(
        f"{API}/appraisal-cycles",
        json={
            "name": "x",
            "kind": "hike",
            "template_id": _template(client, hr),
            "start_date": "2026-01-01",
            "end_date": "2026-03-31",
        },
        headers=hr,
    )
    assert bad.status_code == 422
    # Launch stays disabled until every step is complete, with the reason.
    assert plain["can_submit"] is False
    assert "Period configuration" in plain["submit_blocked_reason"]


def test_A3_currency_mandatory_with_hike_and_custom_date_fields_offered(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    from app.modules.hr.models import EmployeeCustomField

    hr = team["hr"]
    db.add(
        EmployeeCustomField(
            company_id=company_a.company_id,
            label="Confirmation date",
            key="confirmation_date",
            field_type="date",
            section="job",
        )
    )
    db.commit()
    fields = client.get(f"{API}/appraisal-cycles/criteria-fields", headers=hr).json()
    assert {
        "field": "custom:confirmation_date",
        "label": "Confirmation date",
        "kind": "date",
    } in fields

    c = _cycle(client, hr, None, kind="hike")
    r = client.patch(
        f"{API}/appraisal-cycles/{c['id']}",
        json={
            "periods": _periods(),
            "default_hike_percent": "10",
            "hike_push_at": utcnow().isoformat(),
        },
        headers=hr,
    )
    assert r.status_code == 200, r.text
    step = next(s for s in r.json()["steps"] if s["key"] == "applicability")
    assert step["completed"] is False and "currency" in step["reason"]
    assert client.post(f"{API}/appraisal-cycles/{c['id']}/submit", headers=hr).status_code == 409
    r = client.patch(
        f"{API}/appraisal-cycles/{c['id']}", json={"salary_currency": "inr"}, headers=hr
    )
    assert r.json()["salary_currency"] == "INR"
    assert r.json()["can_submit"] is True

    # A criterion on an unknown field is refused; a custom date field is accepted.
    bad = client.patch(
        f"{API}/appraisal-cycles/{c['id']}",
        json={"applicability": [{"field": "salary", "op": "in", "values": ["1"]}]},
        headers=hr,
    )
    assert bad.status_code == 422
    ok = client.patch(
        f"{API}/appraisal-cycles/{c['id']}",
        json={
            "applicability": [
                {
                    "field": "custom:confirmation_date",
                    "op": "on_or_before",
                    "values": ["2026-01-01"],
                }
            ]
        },
        headers=hr,
    )
    assert ok.status_code == 200, ok.text


def test_A6_a_sub_period_outside_the_process_period_is_refused_by_name(
    client: TestClient, team: dict[str, Any]
):
    hr = team["hr"]
    c = _cycle(client, hr, _template(client, hr))
    url = f"{API}/appraisal-cycles/{c['id']}"
    p = _periods()
    outside = {
        **p,
        "manager": {"start": p["process"]["start"], "end": "2099-01-01"},
    }
    r = client.patch(url, json={"periods": outside}, headers=hr)
    assert r.status_code == 422
    assert "manager review period" in r.json()["error"]["message"]
    r = client.patch(url, json={"periods": {"self": p["process"]}}, headers=hr)
    assert r.status_code == 422
    assert "process period is required" in r.json()["error"]["message"]
    # Only the process period is mandatory: a blank sub-period is fine.
    r = client.patch(url, json={"periods": {**p, "self": None}}, headers=hr)
    assert r.status_code == 200, r.text
    assert next(s for s in r.json()["steps"] if s["key"] == "periods")["completed"] is True


def test_A8_after_submit_the_roster_and_dates_change_but_weights_do_not(
    client: TestClient, team: dict[str, Any]
):
    hr = team["hr"]
    c = _cycle(client, hr, _template(client, hr))
    _ready(client, hr, c["id"], team["codes"])
    url = f"{API}/appraisal-cycles/{c['id']}"
    r = client.patch(
        url, json={"config": {"weights": {"competency": "50", "kra": "50"}}}, headers=hr
    )
    assert r.status_code == 409
    assert "weights" in r.json()["error"]["message"]
    r = client.patch(
        url,
        json={"applicability": [{"field": "role", "op": "in", "values": ["owner"]}]},
        headers=hr,
    )
    assert r.status_code == 409
    # Still editable: dates, publish configuration, rating lock, name.
    r = client.patch(
        url,
        json={
            "periods": _periods(20, 40),
            "config": {"publish": {"mode": "automatic"}},
            "rating_lock": False,
            "name": "Renamed",
        },
        headers=hr,
    )
    assert r.status_code == 200, r.text
    assert r.json()["config"]["publish"]["mode"] == "automatic"
    # Manage User: remove and add back, overriding applicability.
    a = team["a"][0]
    roster = client.delete(f"{url}/roster/{a.id}", headers=hr).json()
    assert next(x for x in roster if x["employee_id"] == str(a.id))["excluded"] is True
    boss = team["boss"][0]
    roster = client.post(f"{url}/roster", json={"employee_id": str(boss.id)}, headers=hr).json()
    assert next(x for x in roster if x["employee_id"] == str(boss.id))["source"] == "manual"
    # Submit saves; it does not start.
    assert client.get(url, headers=hr).json()["state"] == "submitted"


# --- B: the snapshot rule --------------------------------------------------------------------


def test_B2_changing_the_template_does_not_change_the_cycle(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    hr = team["hr"]
    tid = _template(client, hr)
    c = _cycle(client, hr, tid)
    before = client.get(f"{API}/appraisal-cycles/{c['id']}", headers=hr).json()["config"]
    # Change the template in every way at once, behind the API's own lock.
    t = db.get(AppraisalTemplate, uuid.UUID(tid))
    assert t is not None
    t.weights_enabled = False
    t.include_empty_modules = False
    t.hide_score_from_appraisee = True
    t.publish_mode = "automatic"
    for s in db.scalars(
        select(AppraisalTemplateSection).where(AppraisalTemplateSection.template_id == t.id)
    ):
        s.enabled = False
    db.commit()
    after = client.get(f"{API}/appraisal-cycles/{c['id']}", headers=hr).json()["config"]
    assert after == before
    # And the API's own editable fields too.
    r = client.put(
        f"{API}/templates/{tid}", json={"publish_mode": "manual", "name": "Renamed T"}, headers=hr
    )
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/appraisal-cycles/{c['id']}", headers=hr).json()["config"] == before


def test_B3_a_manager_change_mid_cycle_does_not_move_an_assigned_review(
    client: TestClient, db: Session, team: dict[str, Any]
):
    hr = team["hr"]
    cid, _ = _started(client, team, levels=2)
    a = team["a"][0]
    mgr, mgr_h = team["mgr"]
    boss = team["boss"][0]
    other, other_h = team["other_mgr"]
    reviewers = client.get(f"{API}/appraisal-cycles/{cid}/reviewers", headers=hr).json()
    mine = {(r["employee_id"], r["level_order"]): r["reviewer_employee_id"] for r in reviewers}
    # Two levels, resolved per employee: level 1 = Mona, level 2 = Boss.
    assert mine[(str(a.id), 1)] == str(mgr.id)
    assert mine[(str(a.id), 2)] == str(boss.id)
    # Mona starts the review; then Asha moves to Omar.
    first = client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h)
    assert first.status_code == 200, first.text
    save = client.put(
        _form_url(cid, "manager", a.id, 1),
        json={"entries": _rate_all(first.json(), "4")},
        headers=mgr_h,
    )
    assert save.status_code == 200, save.text
    a_row = db.get(Employee, a.id)
    assert a_row is not None
    a_row.reporting_manager_id = other.id
    db.commit()
    reviewers = client.get(f"{API}/appraisal-cycles/{cid}/reviewers", headers=hr).json()
    assert {
        (r["employee_id"], r["level_order"]): r["reviewer_employee_id"] for r in reviewers
    } == mine
    assert client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()["status"] == "draft"
    assert client.get(_form_url(cid, "manager", a.id, 1), headers=other_h).status_code == 404
    # Only an admin, deliberately, moves it.
    r = client.put(
        f"{API}/appraisal-cycles/{cid}/reviewers/{a.id}",
        json={"level_order": 1, "reviewer_employee_id": str(other.id)},
        headers=hr,
    )
    assert r.status_code == 200, r.text
    row = next(x for x in r.json() if x["employee_id"] == str(a.id) and x["level_order"] == 1)
    assert row["reviewer_employee_id"] == str(other.id) and row["assigned_by"] == "admin"
    assert client.get(_form_url(cid, "manager", a.id, 1), headers=other_h).status_code == 200


# --- C and D: the three forms, raters and anonymity ------------------------------------------


def test_C1_self_appraisal_honours_mandatory_na_comment_only_and_lock(
    client: TestClient, team: dict[str, Any]
):
    team["hr"]
    cid, _ = _started(client, team)
    a, a_h = team["a"]
    r = client.get(_form_url(cid, "self", a.id), headers=a_h)
    assert r.status_code == 200, r.text
    form = r.json()
    assert [s["method"] for s in form["sections"]] == ["competency", "kra"]
    comp, kra = form["sections"]
    assert comp["ratings_mandatory"] is True and comp["allow_na"] is True
    assert kra["has_ratings"] is False  # rating removed entirely: comment only
    # Somebody else's self appraisal is not reachable.
    assert client.get(_form_url(cid, "self", a.id), headers=team["b"][1]).status_code == 404
    # A rating on a comment-only section is refused.
    bad = client.put(
        _form_url(cid, "self", a.id),
        json={"entries": [{"method": "kra", "item_key": "x", "rating": "3"}]},
        headers=a_h,
    )
    assert bad.status_code == 422
    # Draft saves with gaps; submit refuses a missing mandatory rating.
    first = comp["items"][0]["item_key"]
    draft = client.put(
        _form_url(cid, "self", a.id),
        json={"entries": [{"method": "competency", "item_key": first, "rating": "4"}]},
        headers=a_h,
    )
    assert draft.status_code == 200, draft.text
    assert draft.json()["status"] == "draft"
    sub = client.post(
        _form_url(cid, "self", a.id).replace("?", "/submit?"),
        json={"entries": [{"method": "competency", "item_key": first, "rating": "4"}]},
        headers=a_h,
    )
    assert sub.status_code == 422
    assert "has no rating" in sub.json()["error"]["message"]
    # N/A counts as answered, and is left out of the score.
    entries = [
        {"method": "competency", "item_key": first, "rating": "4"},
        {"method": "competency", "item_key": comp["items"][1]["item_key"], "is_na": True},
    ]
    sub = client.post(
        _form_url(cid, "self", a.id).replace("?", "/submit?"),
        json={"entries": entries},
        headers=a_h,
    )
    assert sub.status_code == 200, sub.text
    assert sub.json()["status"] == "submitted"
    assert Decimal(sub.json()["score"]) == Decimal("4")
    again = client.put(_form_url(cid, "self", a.id), json={"entries": entries}, headers=a_h)
    assert again.status_code == 409


def test_C2_D1_D3_rater_sees_only_their_employee_and_anonymity_hides_the_author(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    hr = team["hr"]
    cid, _ = _started(client, team)
    a, a_h = team["a"]
    b, b_h = team["b"]
    mgr, mgr_h = team["mgr"]
    rtype = client.get(f"{API}/multi-rater-types", headers=hr).json()[0]["id"]
    # Bilal rates Asha. Asha picks him.
    r = client.post(
        f"{API}/cycles/{cid}/raters",
        json={"employee_id": str(a.id), "rater_id": str(b.id), "rater_type_id": rtype},
        headers=a_h,
    )
    assert r.status_code == 201, r.text
    queue = client.get(f"{API}/my-reviews", headers=b_h).json()
    owed = [(q["form_type"], q["employee_id"]) for q in queue]
    assert ("multi_rater", str(a.id)) in owed
    assert all(not (t == "multi_rater" and e != str(a.id)) for t, e in owed)
    # Asha cannot rate Bilal: she was not picked.
    assert client.get(_form_url(cid, "multi_rater", b.id), headers=a_h).status_code == 404
    form = client.get(_form_url(cid, "multi_rater", a.id), headers=b_h).json()
    assert form["anonymity_allowed"] is True and form["is_anonymous"] is False
    sub = client.post(
        _form_url(cid, "multi_rater", a.id).replace("?", "/submit?"),
        json={"entries": _rate_all(form, "3"), "is_anonymous": True},
        headers=b_h,
    )
    assert sub.status_code == 200, sub.text
    # The manager sees the input, and not who wrote it: the field is absent.
    view = client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()
    assert len(view["multi_rater_inputs"]) == 1
    assert "author_employee_id" not in view["multi_rater_inputs"][0]
    assert "author_name" not in view["multi_rater_inputs"][0]
    assert str(b.id) not in str(view)
    # Not the admin either: the audit row names no actor.
    log = db.scalar(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.action == "APPRAISAL_FORM_SUBMITTED",
            AuditLog.entity_id == uuid.UUID(sub.json()["id"]),
        )
    )
    assert log is not None and log.actor_user_id is None
    # Turning anonymity off later does not reveal it.
    assert (
        client.patch(
            f"{API}/appraisal-cycles/{cid}", json={"anonymity_allowed": False}, headers=hr
        ).status_code
        == 200
    )
    view = client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()
    assert "author_employee_id" not in view["multi_rater_inputs"][0]


def test_D3_anonymity_refused_when_the_admin_turned_it_off(
    client: TestClient, team: dict[str, Any]
):
    hr = team["hr"]
    cid, _ = _started(client, team)
    a, a_h = team["a"]
    b, b_h = team["b"]
    client.patch(f"{API}/appraisal-cycles/{cid}", json={"anonymity_allowed": False}, headers=hr)
    rtype = client.get(f"{API}/multi-rater-types", headers=hr).json()[0]["id"]
    client.post(
        f"{API}/cycles/{cid}/raters",
        json={"employee_id": str(a.id), "rater_id": str(b.id), "rater_type_id": rtype},
        headers=a_h,
    )
    form = client.get(_form_url(cid, "multi_rater", a.id), headers=b_h).json()
    assert form["anonymity_allowed"] is False
    r = client.post(
        _form_url(cid, "multi_rater", a.id).replace("?", "/submit?"),
        json={"entries": _rate_all(form, "3"), "is_anonymous": True},
        headers=b_h,
    )
    assert r.status_code == 422


def test_D2_reach_and_peer_rules_are_enforced_in_the_backend(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    hr = team["hr"]
    tid = _template(client, hr)
    c = _cycle(client, hr, tid)
    cid = c["id"]
    r = client.patch(
        f"{API}/appraisal-cycles/{cid}",
        json={"config": {"multi_rater": {"mode": "peer", "reach": "department"}}},
        headers=hr,
    )
    assert r.status_code == 200, r.text
    a, a_h = team["a"]
    b = team["b"][0]
    mgr = team["mgr"][0]
    rtype = client.get(f"{API}/multi-rater-types", headers=hr).json()[0]["id"]
    # Mona is L2, Asha L1: not a peer.
    r = client.post(
        f"{API}/cycles/{cid}/raters",
        json={"employee_id": str(a.id), "rater_id": str(mgr.id), "rater_type_id": rtype},
        headers=hr,
    )
    assert r.status_code == 422 and "same level" in r.json()["error"]["message"]
    # Bilal is a peer, but in another department.
    dept = Department(company_id=company_a.company_id, name=f"D {uuid.uuid4().hex[:4]}")
    db.add(dept)
    db.flush()
    db.get(Employee, b.id).department_id = dept.id  # type: ignore[union-attr]
    db.commit()
    r = client.post(
        f"{API}/cycles/{cid}/raters",
        json={"employee_id": str(a.id), "rater_id": str(b.id), "rater_type_id": rtype},
        headers=hr,
    )
    assert r.status_code == 422 and "department" in r.json()["error"]["message"]


def test_C3_manager_sees_self_raters_summary_level_two_sees_level_one_and_the_approval_loop(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    hr = team["hr"]
    cid, _ = _started(client, team, levels=2, approval=True)
    a, a_h = team["a"]
    mgr, mgr_h = team["mgr"]
    boss, boss_h = team["boss"]
    self_form = client.get(_form_url(cid, "self", a.id), headers=a_h).json()
    client.post(
        _form_url(cid, "self", a.id).replace("?", "/submit?"),
        json={"entries": _rate_all(self_form, "4")},
        headers=a_h,
    )
    # Level two waits for level one.
    early = client.get(_form_url(cid, "manager", a.id, 2), headers=boss_h).json()
    assert early["locked"] is True and "Level 1" in early["locked_reason"]
    l1 = client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()
    assert l1["self_appraisal"]["status"] == "submitted"
    assert l1["self_appraisal"]["author_name"] == "Asha Test"
    assert l1["summary"]["modules"][0]["form_type"] == "self"
    assert l1["is_final_level"] is False
    s1 = client.post(
        _form_url(cid, "manager", a.id, 1).replace("?", "/submit?"),
        json={"entries": _rate_all(l1, "3")},
        headers=mgr_h,
    )
    assert s1.status_code == 200, s1.text
    l2 = client.get(_form_url(cid, "manager", a.id, 2), headers=boss_h).json()
    assert l2["locked"] is False and l2["is_final_level"] is True and l2["approval_required"]
    assert [v["level_order"] for v in l2["earlier_levels"]] == [1]
    s2 = client.post(
        _form_url(cid, "manager", a.id, 2).replace("?", "/submit?"),
        json={"entries": _rate_all(l2, "5")},
        headers=boss_h,
    )
    assert s2.json()["status"] == "pending_approval"
    # Rejected: back to the reviewer to redo; the loop runs until approved.
    queue = client.get(f"{API}/appraisal-cycles/{cid}/approvals", headers=hr).json()
    fid = queue[0]["id"]
    r = client.post(
        f"{API}/appraisal-forms/{fid}/return", json={"reason": "Too generous"}, headers=hr
    )
    assert r.json() == {"status": "returned"}
    redo = client.get(_form_url(cid, "manager", a.id, 2), headers=boss_h).json()
    assert redo["status"] == "returned" and redo["return_reason"] == "Too generous"
    s2 = client.post(
        _form_url(cid, "manager", a.id, 2).replace("?", "/submit?"),
        json={"entries": _rate_all(redo, "4")},
        headers=boss_h,
    )
    assert s2.json()["status"] == "pending_approval"
    assert client.post(f"{API}/appraisal-forms/{fid}/approve", headers=hr).json() == {
        "status": "approved"
    }
    roster_member = client.get(f"{API}/appraisal-cycles/{cid}/monitor", headers=hr).json()
    assert next(s for s in roster_member["stages"] if s["key"] == "reviews_complete")["done"] == 1


def test_C4_hidden_scores_are_not_sent(client: TestClient, db: Session, team: dict[str, Any]):
    hr = team["hr"]
    tid = _template(client, hr)
    t = db.get(AppraisalTemplate, uuid.UUID(tid))
    t.hide_score_from_appraisee = True  # type: ignore[union-attr]
    db.commit()
    c = _cycle(client, hr, tid)
    _ready(client, hr, c["id"], team["codes"])
    client.post(f"{API}/appraisal-cycles/{c['id']}/start", headers=hr)
    a, a_h = team["a"]
    form = client.get(_form_url(c["id"], "self", a.id), headers=a_h).json()
    sub = client.post(
        _form_url(c["id"], "self", a.id).replace("?", "/submit?"),
        json={"entries": _rate_all(form, "4")},
        headers=a_h,
    ).json()
    assert sub["score"] is None and sub["score_hidden"] is True
    mgr_view = client.get(_form_url(c["id"], "manager", a.id, 1), headers=team["mgr"][1]).json()
    assert Decimal(mgr_view["self_appraisal"]["score"]) == Decimal("4")


# --- A5, A7: hikes ----------------------------------------------------------------------------


def _salary(client: TestClient, hr: dict[str, str], emp_id: Any, ctc: str, structure: str) -> None:
    r = client.post(
        f"/api/v1/payroll/employees/{emp_id}/assign",
        json={
            "structure_id": structure,
            "ctc": ctc,
            "effective_from": (utcnow().date() - timedelta(days=200)).isoformat(),
        },
        headers=hr,
    )
    assert r.status_code in (200, 201), r.text


def test_A5_A7_A10_hike_budget_then_the_scheduled_push_writes_one_revision(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext, monkeypatch
):
    from app.workers.tasks import performance as perf_tasks
    from tests.rules.test_5_3_mid_month_raise import _structure

    hr = team["hr"]
    a, b = team["a"][0], team["b"][0]
    structure = _structure(client, hr)
    _salary(client, hr, a.id, "600000.00", structure)
    _salary(client, hr, b.id, "333333.33", structure)
    c = _cycle(client, hr, None, kind="hike")
    cid = c["id"]
    client.patch(
        f"{API}/appraisal-cycles/{cid}",
        json={
            "periods": _periods(),
            "salary_currency": "INR",
            "default_hike_percent": "7.5",
            "hike_push_at": (utcnow() - timedelta(minutes=5)).isoformat(),
            "applicability": [{"field": "role", "op": "in", "values": ["employee"]}],
        },
        headers=hr,
    )
    budget = client.post(
        f"{API}/appraisal-cycles/{cid}/hike-budget", json={"percent": "7.5"}, headers=hr
    )
    assert budget.status_code == 200, budget.text
    # 600000 * 7.5% = 45000.00; 333333.33 * 7.5% = 24999.99975 -> 25000.00 (half-up)
    assert budget.json()["total_salary"] == "933333.33"
    assert budget.json()["total_hike"] == "70000.00"
    assert budget.json()["total_after"] == "1003333.33"
    assert client.post(f"{API}/appraisal-cycles/{cid}/submit", headers=hr).status_code == 200
    start = client.post(f"{API}/appraisal-cycles/{cid}/start", headers=hr)
    assert start.status_code == 200, start.text
    hikes = client.get(f"{API}/appraisal-cycles/{cid}/hikes", headers=hr).json()
    assert {h["new_ctc"] for h in hikes} == {"645000.00", "358333.33"}
    client.post(f"{API}/appraisal-cycles/{cid}/hikes/approve", headers=hr)

    monkeypatch.setattr(perf_tasks, "get_task_db_session", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    assert perf_tasks.push_due_hikes_task() == 2
    # A retried worker writes nothing twice.
    assert perf_tasks.push_due_hikes_task() == 0
    rows = list(
        db.scalars(
            select(EmployeeSalary).where(
                EmployeeSalary.employee_id == a.id, EmployeeSalary.deleted_at.is_(None)
            )
        )
    )
    assert len(rows) == 2
    newest = max(rows, key=lambda s: s.effective_from)
    assert newest.ctc == Decimal("645000.00") and newest.effective_to is None
    assert newest.effective_from == default_company_today()
    hikes = client.get(f"{API}/appraisal-cycles/{cid}/hikes", headers=hr).json()
    assert {h["status"] for h in hikes} == {"pushed"}
    assert client.get(f"{API}/appraisal-cycles/{cid}", headers=hr).json()["hike_pushed_at"]


# --- E: the manager dashboard -----------------------------------------------------------------


def test_E_manager_dashboard_counts_owed_spread_and_zero_as_zero(
    client: TestClient, team: dict[str, Any]
):
    cid, _ = _started(client, team)
    a, a_h = team["a"]
    mgr, mgr_h = team["mgr"]
    d = client.get(f"{API}/team-dashboard", headers=mgr_h)
    assert d.status_code == 200, d.text
    body = d.json()
    assert body["cycle_id"] == cid and body["team_size"] == 2
    assert body["waiting_on_me"] == {
        "reviews": 2,
        "multi_rater_selections": 0,
        "hikes": 0,
        "approvals": 0,
    }
    assert body["progress"]["self_submitted"] == 0
    assert [s["count"] for s in body["spread"]] == [0, 0, 0]
    l1 = client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()
    client.post(
        _form_url(cid, "manager", a.id, 1).replace("?", "/submit?"),
        json={"entries": _rate_all(l1, "5")},
        headers=mgr_h,
    )
    body = client.get(f"{API}/team-dashboard", headers=mgr_h).json()
    assert body["waiting_on_me"]["reviews"] == 1
    assert {s["band"]: s["count"] for s in body["spread"]} == {"Low": 0, "Good": 0, "Top": 1}
    strip = {s["name"]: s for s in body["strip"]}
    assert strip["Asha Test"]["my_review_status"] == "submitted"
    assert strip["Asha Test"]["final_score"] is None  # not published yet
    # Another manager's span is theirs alone.
    other = client.get(f"{API}/team-dashboard", headers=team["other_mgr"][1]).json()
    assert other["team_size"] == 0 and other["cycle_id"] is None
    # An employee has no team scope.
    assert client.get(f"{API}/team-dashboard", headers=a_h).status_code == 403


# --- isolation ---------------------------------------------------------------------------------


def test_another_tenants_cycle_form_reviewers_and_dashboard_are_404(
    client: TestClient, team: dict[str, Any], company_b: TenantContext
):
    cid, _ = _started(client, team)
    a_id = team["a"][0].id
    hr_b = company_b.hr_headers
    assert client.get(f"{API}/appraisal-cycles/{cid}", headers=hr_b).status_code == 404
    assert client.get(f"{API}/appraisal-cycles/{cid}/reviewers", headers=hr_b).status_code == 404
    assert client.get(f"{API}/appraisal-cycles/{cid}/roster", headers=hr_b).status_code == 404
    assert client.post(f"{API}/appraisal-cycles/{cid}/start", headers=hr_b).status_code == 404
    assert (
        client.get(_form_url(cid, "self", a_id), headers=company_b.employee_headers).status_code
        == 404
    )
    r = client.get(f"{API}/team-dashboard?cycle_id={cid}", headers=company_b.manager_headers)
    assert r.status_code == 200 and r.json()["cycle_id"] is None
    assert client.get(f"{API}/appraisal-cycles", headers=hr_b).json() == [] or all(
        c["id"] != cid for c in client.get(f"{API}/appraisal-cycles", headers=hr_b).json()
    )


def test_submit_form_is_rate_limited(client: TestClient, team: dict[str, Any], limits_on: None):
    cid, _ = _started(client, team)
    a, a_h = team["a"]
    codes = [
        client.post(
            _form_url(cid, "self", a.id).replace("?", "/submit?"), json={"entries": []}, headers=a_h
        ).status_code
        for _ in range(31)
    ]
    assert codes[-1] == 429


# --- Package 25 phase 2 (finding 16): the performance settings decide ---------------------


def test_P25_self_review_mandatory_holds_the_first_reviewer(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    from tests.settings_helpers import set_company_setting

    cid, _ = _started(client, team)
    a, a_h = team["a"]
    mgr, mgr_h = team["mgr"]
    # Off (the default): the reviewer may start before the self-appraisal.
    assert client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()["locked"] is False
    set_company_setting(db, company_a.company_id, performance__self_review_mandatory=True)
    held = client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()
    assert held["locked"] is True
    assert "self-appraisal" in held["locked_reason"]
    put = client.put(_form_url(cid, "manager", a.id, 1), json={"entries": []}, headers=mgr_h)
    assert put.status_code == 409, put.text
    self_form = client.get(_form_url(cid, "self", a.id), headers=a_h).json()
    sub = client.post(
        _form_url(cid, "self", a.id).replace("?", "/submit?"),
        json={"entries": _rate_all(self_form, "4")},
        headers=a_h,
    )
    assert sub.status_code == 200, sub.text
    assert client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()["locked"] is False


def test_P25_company_anonymity_off_caps_the_cycle(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    from tests.settings_helpers import set_company_setting

    hr = team["hr"]
    cid, _ = _started(client, team)
    a, a_h = team["a"]
    b, b_h = team["b"]
    rtype = client.get(f"{API}/multi-rater-types", headers=hr).json()[0]["id"]
    client.post(
        f"{API}/cycles/{cid}/raters",
        json={"employee_id": str(a.id), "rater_id": str(b.id), "rater_type_id": rtype},
        headers=a_h,
    )
    assert client.get(_form_url(cid, "multi_rater", a.id), headers=b_h).json()["anonymity_allowed"]
    set_company_setting(db, company_a.company_id, performance__anonymity_allowed=False)
    form = client.get(_form_url(cid, "multi_rater", a.id), headers=b_h).json()
    assert form["anonymity_allowed"] is False
    r = client.post(
        _form_url(cid, "multi_rater", a.id).replace("?", "/submit?"),
        json={"entries": _rate_all(form, "3"), "is_anonymous": True},
        headers=b_h,
    )
    assert r.status_code == 422, r.text
    turn_on = client.patch(
        f"{API}/appraisal-cycles/{cid}", json={"anonymity_allowed": True}, headers=hr
    )
    assert turn_on.status_code == 422, turn_on.text


def test_P25_template_levels_weights_and_normalization_follow_the_settings(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    from tests.settings_helpers import set_company_setting

    hr = team["hr"]
    co = company_a.company_id
    tid = _template(client, hr)
    two = [
        {"level_order": n, "source": "reporting_to", "depth": n, "requires_approval": False}
        for n in (1, 2)
    ]
    assert (
        client.put(f"{API}/templates/{tid}/reviewer-levels", json=two, headers=hr).status_code
        == 200
    )
    set_company_setting(db, co, performance__reviewer_levels_max=1)
    r = client.put(f"{API}/templates/{tid}/reviewer-levels", json=two, headers=hr)
    assert r.status_code == 422, r.text

    sixty = [{"method": "competency", "weight": "60"}]
    assert client.put(f"{API}/templates/{tid}/weights", json=sixty, headers=hr).status_code == 422
    set_company_setting(db, co, performance__weights_must_total_100=False)
    r = client.put(f"{API}/templates/{tid}/weights", json=sixty, headers=hr)
    assert r.status_code == 200, r.text

    # Normalization off (the default): a template cannot include it.
    body = {"name": f"N {uuid.uuid4().hex[:6]}", "includes_normalization": True}
    assert client.post(f"{API}/templates", json=body, headers=hr).status_code == 422


def test_P25_normalize_refused_when_the_company_switch_is_off(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    from tests.settings_helpers import set_company_setting

    set_company_setting(db, company_a.company_id, performance__normalization_on=True)
    cid, _ = _started(client, team, normalization=True)
    a, _ = team["a"]
    url = f"{API}/appraisal-cycles/{cid}/normalization/{a.id}"
    body = {"band_name": "Good", "reason": "Calibrated"}
    # On: the request reaches the rating rules (no final rating yet: 404).
    assert client.put(url, json=body, headers=team["hr"]).status_code == 404
    set_company_setting(db, company_a.company_id, performance__normalization_on=False)
    r = client.put(url, json=body, headers=team["hr"])
    assert r.status_code == 409, r.text
    assert "turned off" in r.text


# --- Package 25 phase 2 (finding 21): the five template and cycle options decide ----------


def _trim(client: TestClient, hr: dict[str, str], cid: str, codes: list[str]) -> None:
    for row in client.get(f"{API}/appraisal-cycles/{cid}/roster", headers=hr).json():
        if row["employee_code"] not in codes:
            client.delete(f"{API}/appraisal-cycles/{cid}/roster/{row['employee_id']}", headers=hr)


def _ok(r: Any) -> Any:
    assert r.status_code == 200, r.text
    return r


def _final_review(client: TestClient, team: dict[str, Any], cid: str, band: str | None) -> Any:
    a, _ = team["a"]
    _, mgr_h = team["mgr"]
    form = client.get(_form_url(cid, "manager", a.id, 1), headers=mgr_h).json()
    return client.post(
        _form_url(cid, "manager", a.id, 1).replace("?", "/submit?"),
        json={"entries": _rate_all(form, "2"), "final_band": band},
        headers=mgr_h,
    )


def test_P25_unlocked_cycle_lets_the_final_reviewer_choose_the_band(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    from app.modules.performance.models import CycleMember

    hr = team["hr"]
    tid = _template(client, hr)
    r = client.put(
        f"{API}/templates/{tid}", json={"restrict_editing_final_rating": False}, headers=hr
    )
    assert r.status_code == 200, r.text
    c = _cycle(client, hr, tid)
    assert c["rating_lock"] is False  # the template's switch is copied
    _ready(client, hr, c["id"], team["codes"])
    _ok(client.post(f"{API}/appraisal-cycles/{c['id']}/start", headers=hr))
    a, _ = team["a"]
    _, mgr_h = team["mgr"]
    form = client.get(_form_url(c["id"], "manager", a.id, 1), headers=mgr_h).json()
    assert form["may_override_band"] is True
    assert form["band_names"] == ["Low", "Good", "Top"]
    bad = _final_review(client, team, c["id"], "Nope")
    assert bad.status_code == 422, bad.text
    ok = _final_review(client, team, c["id"], "Top")
    assert ok.status_code == 200, ok.text
    member = db.scalar(
        select(CycleMember).where(
            CycleMember.cycle_id == uuid.UUID(c["id"]), CycleMember.employee_id == a.id
        )
    )
    assert member is not None
    db.refresh(member)
    assert member.band_name == "Top"  # the score 2 alone would give "Low"


def test_P25_rating_lock_refuses_a_chosen_band(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    hr = team["hr"]
    tid = _template(client, hr)
    client.put(f"{API}/templates/{tid}", json={"restrict_editing_final_rating": True}, headers=hr)
    c = _cycle(client, hr, tid)
    assert c["rating_lock"] is True
    _ready(client, hr, c["id"], team["codes"])
    _ok(client.post(f"{API}/appraisal-cycles/{c['id']}/start", headers=hr))
    a, _ = team["a"]
    _, mgr_h = team["mgr"]
    form = client.get(_form_url(c["id"], "manager", a.id, 1), headers=mgr_h).json()
    assert form["may_override_band"] is False and form["band_names"] == []
    r = _final_review(client, team, c["id"], "Top")
    assert r.status_code == 422, r.text
    assert "locked" in r.text


def test_P25_automatic_publish_needs_a_period_and_publishes_once(
    client: TestClient,
    db: Session,
    team: dict[str, Any],
    company_a: TenantContext,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.workers.tasks import performance as perf_tasks

    hr = team["hr"]
    tid = _template(client, hr)
    client.put(f"{API}/templates/{tid}", json={"publish_mode": "automatic"}, headers=hr)
    c = _cycle(client, hr, tid)
    r = client.patch(
        f"{API}/appraisal-cycles/{c['id']}",
        json={
            "periods": _periods(),
            "applicability": [{"field": "role", "op": "in", "values": ["employee", "manager"]}],
        },
        headers=hr,
    )
    publish_step = next(s for s in r.json()["steps"] if s["key"] == "publish")
    assert publish_step["reason"] == "Automatic publishing needs a publish period."
    today = utcnow().date()
    periods = _periods()
    periods["publish"] = {"start": today.isoformat(), "end": today.isoformat()}
    r = client.patch(f"{API}/appraisal-cycles/{c['id']}", json={"periods": periods}, headers=hr)
    assert r.status_code == 200, r.text
    _ok(client.post(f"{API}/appraisal-cycles/{c['id']}/submit", headers=hr))
    _trim(client, hr, c["id"], team["codes"])
    _ok(client.post(f"{API}/appraisal-cycles/{c['id']}/start", headers=hr))
    # A manual cycle started the same way stays unpublished.
    manual = _cycle(client, hr, _template(client, hr))
    _ready(client, hr, manual["id"], team["codes"])
    # _ready sets the process period only; the publish period stays as set above
    _ok(
        client.patch(
            f"{API}/appraisal-cycles/{manual['id']}", json={"periods": periods}, headers=hr
        )
    )
    client.post(f"{API}/appraisal-cycles/{manual['id']}/start", headers=hr)

    monkeypatch.setattr(perf_tasks, "get_task_db_session", lambda: db)
    assert perf_tasks.publish_due_cycles_task() == 1
    assert perf_tasks.publish_due_cycles_task() == 0
    got = client.get(f"{API}/appraisal-cycles/{c['id']}", headers=hr).json()
    assert got["published_at"] is not None
    still = client.get(f"{API}/appraisal-cycles/{manual['id']}", headers=hr).json()
    assert still["published_at"] is None


def test_P25_automatic_publish_waits_for_the_publish_period(
    client: TestClient,
    db: Session,
    team: dict[str, Any],
    company_a: TenantContext,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.workers.tasks import performance as perf_tasks

    hr = team["hr"]
    tid = _template(client, hr)
    client.put(f"{API}/templates/{tid}", json={"publish_mode": "automatic"}, headers=hr)
    c = _cycle(client, hr, tid)
    later = utcnow().date() + timedelta(days=5)
    periods = _periods(days_after=30)
    periods["publish"] = {"start": later.isoformat(), "end": later.isoformat()}
    r = client.patch(
        f"{API}/appraisal-cycles/{c['id']}",
        json={
            "periods": periods,
            "applicability": [{"field": "role", "op": "in", "values": ["employee", "manager"]}],
        },
        headers=hr,
    )
    assert r.status_code == 200, r.text
    _ok(client.post(f"{API}/appraisal-cycles/{c['id']}/submit", headers=hr))
    _trim(client, hr, c["id"], team["codes"])
    _ok(client.post(f"{API}/appraisal-cycles/{c['id']}/start", headers=hr))
    monkeypatch.setattr(perf_tasks, "get_task_db_session", lambda: db)
    assert perf_tasks.publish_due_cycles_task() == 0
    got = client.get(f"{API}/appraisal-cycles/{c['id']}", headers=hr).json()
    assert got["published_at"] is None


def test_P25_reportees_are_added_as_raters_when_the_template_says_so(
    client: TestClient, db: Session, team: dict[str, Any], company_a: TenantContext
):
    hr = team["hr"]
    mgr, mgr_h = team["mgr"]
    a, _ = team["a"]
    b, _ = team["b"]
    codes = [mgr.employee_code, a.employee_code]

    off = _cycle(client, hr, _template(client, hr))
    _ready(client, hr, off["id"], codes)
    _ok(client.post(f"{API}/appraisal-cycles/{off['id']}/start", headers=hr))
    none = client.get(f"{API}/cycles/{off['id']}/raters?employee_id={mgr.id}", headers=hr).json()
    assert none == []

    tid = _template(client, hr)
    r = client.put(
        f"{API}/templates/{tid}", json={"multi_rater_add_reportees_default": True}, headers=hr
    )
    assert r.status_code == 200, r.text
    on = _cycle(client, hr, tid)
    _ready(client, hr, on["id"], codes)
    _ok(client.post(f"{API}/appraisal-cycles/{on['id']}/start", headers=hr))
    rows = client.get(f"{API}/cycles/{on['id']}/raters?employee_id={mgr.id}", headers=hr).json()
    assert sorted(x["rater_id"] for x in rows) == sorted([str(a.id), str(b.id)])
    assert {x["selected_by"] for x in rows} == {"rule"}
    # Asha has no reportees: nobody is added for her.
    assert client.get(f"{API}/cycles/{on['id']}/raters?employee_id={a.id}", headers=hr).json() == []
