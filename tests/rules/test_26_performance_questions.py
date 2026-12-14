"""Work prompt 26 — performance cycles and a question bank.

Q1  Every company starts with a pre-ticked bank grouped by competency; a question the
    owner writes goes to the bottom; the owner reorders and unticks.
Q2  A cycle opens with its chosen questions and its rating scale; answers are checked
    against that scale; its settings are frozen once it opens.
Q3  Editing a question a closed cycle asked writes a new version: the closed cycle's
    answers still read as they were answered, the bank shows the new wording, and a
    question a cycle asked is never deleted.
Q4  A cycle cannot open while its section weightages do not total 100 (service, 400).
Q5  Someone below the cycle's minimum months of service is not included.
Q6  Self review off means no self review is created, by either route, and the
    manager review no longer waits for one.
Q7  Another company's cycle, questions and answers are 404.
Q8  Only HR-level configures; a manager reads only their own reports' answers.
Q9  Bad settings and bad answers are refused (422).
"""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.hr.models import Employee, EmploymentType, InvitationStatus
from app.modules.identity.models import User, UserRole
from app.modules.performance.models import PerformanceAnswer
from tests.rules.test_6_1_6_2_cycles_and_goals import (  # noqa: F401  (fixture)
    _auth_headers,
    p1_setup,
)

PERF = "/api/v1/performance"
CYCLES = f"{PERF}/cycles"
QUESTIONS = f"{PERF}/questions"


@pytest.fixture
def s(request: pytest.FixtureRequest) -> dict[str, Any]:
    """The 6.1 two-company setup: HR, owner, a manager with one report, company B."""
    return request.getfixturevalue("p1_setup")


def _hr(s: dict[str, Any]) -> dict[str, str]:
    return _auth_headers(s["hr_a"])


def _new_cycle(client: TestClient, s: dict[str, Any], days_from_now: int = 1) -> str:
    start = utcnow().date() + timedelta(days=days_from_now)
    resp = client.post(
        CYCLES,
        headers=_hr(s),
        json={
            "name": f"Cycle {uuid.uuid4().hex[:4]}",
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=60)).isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _config(client: TestClient, s: dict[str, Any], cycle_id: str, **body: Any):
    return client.put(f"{CYCLES}/{cycle_id}/config", headers=_hr(s), json=body)


def _status(client: TestClient, s: dict[str, Any], cycle_id: str, status: str):
    return client.put(f"{CYCLES}/{cycle_id}", headers=_hr(s), json={"status": status})


def _bank(client: TestClient, s: dict[str, Any]) -> list[dict]:
    resp = client.get(QUESTIONS, headers=_hr(s))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _rating_question(bank: list[dict], applies_to: str = "both") -> dict:
    return next(q for q in bank if q["answer_type"] == "rating" and q["applies_to"] == applies_to)


def _answer(client, headers, cycle_id, employee_id, role, answers):
    return client.post(
        f"{CYCLES}/{cycle_id}/answers",
        headers=headers,
        json={"employee_id": str(employee_id), "reviewer_role": role, "answers": answers},
    )


def test_Q1_the_bank_ships_pre_ticked_and_the_owner_shapes_it(client, s):
    bank = _bank(client, s)
    competencies = {q["competency"] for q in bank}
    assert competencies == {"Delivery", "Collaboration", "Ownership", "Communication", "Leadership"}
    ticked = [q for q in bank if q["is_active"]]
    assert 0 < len(ticked) < len(bank)  # the obvious ones on, the rest offered
    assert [q["display_order"] for q in bank] == sorted(q["display_order"] for q in bank)
    # Asking again does not seed twice.
    assert len(_bank(client, s)) == len(bank)

    owner = _auth_headers(s["owner_a"])
    mine = client.post(
        QUESTIONS,
        headers=owner,
        json={"text": "Mentors new joiners.", "competency": "Leadership"},
    )
    assert mine.status_code == 201, mine.text
    after = _bank(client, s)
    assert after[-1]["id"] == mine.json()["id"]  # "+ Write my own" lands at the bottom

    reordered = [after[-1]["id"]] + [q["id"] for q in after[:-1]]
    resp = client.put(f"{QUESTIONS}/order", headers=owner, json={"ids": reordered})
    assert resp.status_code == 200, resp.text
    assert [q["id"] for q in resp.json()] == reordered
    # An order that leaves a question out is refused.
    assert (
        client.put(f"{QUESTIONS}/order", headers=owner, json={"ids": reordered[1:]}).status_code
        == 422
    )

    untick = client.patch(
        f"{QUESTIONS}/{ticked[0]['id']}", headers=owner, json={"is_active": False}
    )
    assert untick.status_code == 200
    assert untick.json()["is_active"] is False
    assert untick.json()["version"] == 1  # unticking never makes a version


def test_Q2_a_cycle_opens_with_its_chosen_questions_and_scale(client, s):
    bank = _bank(client, s)
    cycle_id = _new_cycle(client, s)

    created = client.get(f"{CYCLES}/{cycle_id}/config", headers=_hr(s)).json()
    assert [q["id"] for q in created["questions"]] == [q["id"] for q in bank if q["is_active"]]
    assert created["rating_scale"] == "one_to_five" and len(created["rating_labels"]) == 5
    assert created["weightage_total"] == 100

    chosen = [
        _rating_question(bank)["id"],
        next(q["id"] for q in bank if q["answer_type"] == "text"),
    ]
    labels = [f"Point {n}" for n in range(1, 11)]
    resp = _config(
        client, s, cycle_id, rating_scale="one_to_ten", rating_labels=labels, question_ids=chosen
    )
    assert resp.status_code == 200, resp.text
    assert _status(client, s, cycle_id, "active").status_code == 200

    opened = client.get(f"{CYCLES}/{cycle_id}/config", headers=_hr(s)).json()
    assert opened["status"] == "active"
    assert [q["id"] for q in opened["questions"]] == chosen
    assert opened["rating_scale"] == "one_to_ten"
    assert opened["rating_labels"] == labels

    emp = _auth_headers(s["emp_user_a"])
    too_high = _answer(
        client, emp, cycle_id, s["emp_a"].id, "self", [{"question_id": chosen[0], "rating": 11}]
    )
    assert too_high.status_code == 422
    ok = _answer(
        client,
        emp,
        cycle_id,
        s["emp_a"].id,
        "self",
        [{"question_id": chosen[0], "rating": 10}, {"question_id": chosen[1], "text": "More docs"}],
    )
    assert ok.status_code == 201, ok.text
    again = _answer(
        client, emp, cycle_id, s["emp_a"].id, "self", [{"question_id": chosen[0], "rating": 9}]
    )
    assert again.status_code == 409

    # Settings are frozen once the cycle opens.
    frozen = _config(client, s, cycle_id, rating_scale="one_to_five")
    assert frozen.status_code == 409


def test_Q3_editing_a_question_a_closed_cycle_asked_keeps_its_reviews(client, s, db: Session):
    bank = _bank(client, s)
    question = _rating_question(bank)
    old_text = question["text"]
    cycle_id = _new_cycle(client, s)
    assert _config(client, s, cycle_id, question_ids=[question["id"]]).status_code == 200
    assert _status(client, s, cycle_id, "active").status_code == 200

    emp = _auth_headers(s["emp_user_a"])
    mgr = _auth_headers(s["mgr_user_a"])
    item = [{"question_id": question["id"], "rating": 4}]
    assert _answer(client, emp, cycle_id, s["emp_a"].id, "self", item).status_code == 201
    assert _answer(client, mgr, cycle_id, s["emp_a"].id, "manager", item).status_code == 201
    assert _status(client, s, cycle_id, "closed").status_code == 200

    # A draft cycle (later dates) that also asks the question moves to the new wording.
    draft_id = _new_cycle(client, s, days_from_now=120)
    assert _config(client, s, draft_id, question_ids=[question["id"]]).status_code == 200

    edited = client.patch(
        f"{QUESTIONS}/{question['id']}",
        headers=_hr(s),
        json={"text": "Delivers agreed work on time, every time."},
    )
    assert edited.status_code == 200, edited.text
    new = edited.json()
    assert new["id"] != question["id"]
    assert new["root_id"] == question["root_id"] and new["version"] == 2

    answers = client.get(f"{CYCLES}/{cycle_id}/answers/{s['emp_a'].id}", headers=_hr(s)).json()
    assert len(answers) == 2
    assert {a["question_text"] for a in answers} == {old_text}
    assert {a["question_version"] for a in answers} == {1}
    closed = client.get(f"{CYCLES}/{cycle_id}/config", headers=_hr(s)).json()
    assert closed["questions"][0]["text"] == old_text

    current = {q["root_id"]: q for q in _bank(client, s)}
    assert current[question["root_id"]]["text"] == "Delivers agreed work on time, every time."
    draft = client.get(f"{CYCLES}/{draft_id}/config", headers=_hr(s)).json()
    assert draft["questions"][0]["id"] == new["id"]

    # The old version is gone from the bank; the stored answers still point at it.
    assert (
        client.patch(
            f"{QUESTIONS}/{question['id']}", headers=_hr(s), json={"text": "x"}
        ).status_code
        == 404
    )
    stored = db.scalars(
        select(PerformanceAnswer.question_id).where(
            PerformanceAnswer.cycle_id == uuid.UUID(cycle_id)
        )
    ).all()
    assert {str(q) for q in stored} == {question["id"]}

    # A question a cycle asked is never deleted.
    assert client.delete(f"{QUESTIONS}/{new['id']}", headers=_hr(s)).status_code == 409


def test_Q3b_editing_a_question_only_drafts_use_changes_it_in_place(client, s):
    question = _rating_question(_bank(client, s))
    _new_cycle(client, s)  # a draft asks it
    edited = client.patch(
        f"{QUESTIONS}/{question['id']}", headers=_hr(s), json={"competency": "Execution"}
    )
    assert edited.status_code == 200
    assert edited.json()["id"] == question["id"] and edited.json()["version"] == 1

    unused = client.post(
        QUESTIONS, headers=_hr(s), json={"text": "Temporary", "competency": "Delivery"}
    ).json()
    assert client.delete(f"{QUESTIONS}/{unused['id']}", headers=_hr(s)).status_code == 204
    assert unused["id"] not in {q["id"] for q in _bank(client, s)}


def test_Q4_weightages_must_total_100_before_a_cycle_opens(client, s):
    cycle_id = _new_cycle(client, s)
    saved = _config(client, s, cycle_id, section_weightages={"Goals": 60, "Competencies": 30})
    assert saved.status_code == 200  # saving a draft is fine; the screen flags the sum
    assert saved.json()["weightage_total"] == 90

    refused = _status(client, s, cycle_id, "active")
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "invalid_weightage_sum"
    assert "90" in refused.json()["error"]["message"]
    assert client.get(f"{CYCLES}/{cycle_id}/config", headers=_hr(s)).json()["status"] == "draft"

    _config(client, s, cycle_id, section_weightages={"Goals": 60, "Competencies": 40})
    assert _status(client, s, cycle_id, "active").status_code == 200


def test_Q5_below_minimum_service_is_not_included(client, s, db: Session):
    newcomer = Employee(
        id=uuid.uuid4(),
        company_id=s["cid_a"],
        employee_code=f"EMP{uuid.uuid4().hex[:6].upper()}",
        first_name="New",
        last_name="Joiner",
        email=f"new_{uuid.uuid4().hex[:6]}@compa.com",
        hire_date=utcnow().date() - timedelta(days=30),
        employment_type=EmploymentType.full_time,
        invitation_status=InvitationStatus.activated,
        is_active=True,
    )
    db.add(newcomer)
    db.commit()

    cycle_id = _new_cycle(client, s)
    everyone = client.get(f"{CYCLES}/{cycle_id}/participants", headers=_hr(s)).json()
    assert str(newcomer.id) in {p["employee_id"] for p in everyone}

    assert _config(client, s, cycle_id, min_service_months=6).status_code == 200
    included = {
        p["employee_id"]
        for p in client.get(f"{CYCLES}/{cycle_id}/participants", headers=_hr(s)).json()
    }
    assert str(newcomer.id) not in included
    assert str(s["emp_a"].id) in included

    assert _status(client, s, cycle_id, "active").status_code == 200
    question = _rating_question(_bank(client, s))
    # The newcomer has no manager, so HR writes the manager review: refused, not included.
    refused = _answer(
        client,
        _hr(s),
        cycle_id,
        newcomer.id,
        "manager",
        [{"question_id": question["id"], "rating": 3}],
    )
    assert refused.status_code == 409
    assert "6 months" in refused.json()["error"]["message"]


def test_Q6_self_review_off_creates_no_self_review(client, s, db: Session):
    question = _rating_question(_bank(client, s))
    cycle_id = _new_cycle(client, s)
    resp = _config(
        client,
        s,
        cycle_id,
        self_review_enabled=False,
        reviewers="manager",
        question_ids=[question["id"]],
    )
    assert resp.status_code == 200, resp.text
    assert _status(client, s, cycle_id, "active").status_code == 200

    emp = _auth_headers(s["emp_user_a"])
    item = [{"question_id": question["id"], "rating": 4}]
    refused = _answer(client, emp, cycle_id, s["emp_a"].id, "self", item)
    assert refused.status_code == 409
    goal = client.post(
        f"{PERF}/goals",
        headers=emp,
        json={"cycle_id": cycle_id, "goals": [{"title": "Ship", "weightage": 100}]},
    )
    assert goal.status_code == 201, goal.text
    self_review = client.post(
        f"{PERF}/goals/{goal.json()[0]['id']}/self-review",
        headers=emp,
        json={"rating": 4},
    )
    assert self_review.status_code == 409
    assert "Self review is switched off" in self_review.json()["error"]["message"]

    rows = db.scalars(
        select(PerformanceAnswer).where(PerformanceAnswer.cycle_id == uuid.UUID(cycle_id))
    ).all()
    assert rows == []

    # The manager's review no longer waits for a self review.
    mgr = _auth_headers(s["mgr_user_a"])
    assert _answer(client, mgr, cycle_id, s["emp_a"].id, "manager", item).status_code == 201


def test_Q7_another_company_gets_404(client, s):
    emp_id = s["emp_a"].id  # read before company B's requests rebind the session
    question = _rating_question(_bank(client, s))
    cycle_id = _new_cycle(client, s)
    b = _auth_headers(s["hr_b"])

    assert client.get(f"{CYCLES}/{cycle_id}/config", headers=b).status_code == 404
    assert client.put(f"{CYCLES}/{cycle_id}/config", headers=b, json={}).status_code == 404
    assert client.get(f"{CYCLES}/{cycle_id}/participants", headers=b).status_code == 404
    assert client.get(f"{CYCLES}/{cycle_id}/answers/{emp_id}", headers=b).status_code == 404
    assert (
        client.patch(f"{QUESTIONS}/{question['id']}", headers=b, json={"text": "x"}).status_code
        == 404
    )
    assert client.delete(f"{QUESTIONS}/{question['id']}", headers=b).status_code == 404

    # Company B has its own bank; A's question cannot be put into B's cycle.
    b_bank = client.get(QUESTIONS, headers=b).json()
    assert question["id"] not in {q["id"] for q in b_bank}
    start = utcnow().date() + timedelta(days=1)
    b_cycle = client.post(
        CYCLES,
        headers=b,
        json={
            "name": "B",
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=30)).isoformat(),
        },
    ).json()["id"]
    resp = client.put(
        f"{CYCLES}/{b_cycle}/config", headers=b, json={"question_ids": [question["id"]]}
    )
    assert resp.status_code == 422


def test_Q8_roles(client, s, db: Session):
    emp = _auth_headers(s["emp_user_a"])
    mgr = _auth_headers(s["mgr_user_a"])
    cycle_id = _new_cycle(client, s)

    assert client.get(QUESTIONS, headers=emp).status_code == 200  # everyone reads the bank
    body = {"text": "x", "competency": "Delivery"}
    assert client.post(QUESTIONS, headers=emp, json=body).status_code == 403
    assert client.post(QUESTIONS, headers=mgr, json=body).status_code == 403
    assert _status(client, s, cycle_id, "active").status_code == 200
    assert client.put(f"{CYCLES}/{cycle_id}/config", headers=mgr, json={}).status_code == 403
    assert client.get(f"{CYCLES}/{cycle_id}/participants", headers=mgr).status_code == 403

    # A manager reads their report's answers, not someone else's; an employee only their own.
    assert (
        client.get(f"{CYCLES}/{cycle_id}/answers/{s['emp_a'].id}", headers=mgr).status_code == 200
    )
    other = s["other_emp_a"].id
    assert client.get(f"{CYCLES}/{cycle_id}/answers/{other}", headers=mgr).status_code == 404
    assert client.get(f"{CYCLES}/{cycle_id}/answers/{other}", headers=emp).status_code == 404

    # A manager writes the manager review only for a direct report; nobody writes another's
    # self review.
    question = _rating_question(_bank(client, s))
    item = [{"question_id": question["id"], "rating": 3}]
    assert _answer(client, mgr, cycle_id, other, "manager", item).status_code == 403
    assert _answer(client, mgr, cycle_id, s["emp_a"].id, "self", item).status_code == 403

    # An HR user who is not the employee's manager cannot write the manager review.
    hr_only = User(
        id=uuid.uuid4(),
        company_id=s["cid_a"],
        email=f"hr2_{uuid.uuid4().hex[:6]}@compa.com",
        hashed_password="x",
        role=UserRole.hr_admin,
        is_active=True,
    )
    db.add(hr_only)
    db.commit()
    hr2 = _auth_headers(hr_only)
    assert _answer(client, hr2, cycle_id, s["emp_a"].id, "manager", item).status_code == 403


def test_Q9_bad_settings_and_answers_are_refused(client, s):
    bank = _bank(client, s)
    cycle_id = _new_cycle(client, s)

    assert _config(client, s, cycle_id, rating_labels=["a", "b", "c", "d"]).status_code == 422
    assert _config(client, s, cycle_id, rating_labels=["a", " ", "c", "d", "e"]).status_code == 422
    assert (
        _config(client, s, cycle_id, self_review_enabled=False, reviewers="self").status_code == 422
    )
    assert _config(client, s, cycle_id, section_weightages={"Goals": 120}).status_code == 422
    assert _config(client, s, cycle_id, min_service_months=-1).status_code == 422
    assert _config(client, s, cycle_id, reviewers="peer").status_code == 422
    q = bank[0]["id"]
    assert _config(client, s, cycle_id, question_ids=[q, q]).status_code == 422
    assert _config(client, s, cycle_id, question_ids=[str(uuid.uuid4())]).status_code == 422

    # The labels-only scale takes as many points as it has labels.
    labels = _config(client, s, cycle_id, rating_scale="labels")
    assert labels.status_code == 200
    assert len(labels.json()["rating_labels"]) == 3

    rating_q = _rating_question(bank)
    manager_only = next(q for q in bank if q["applies_to"] == "manager")
    unasked = next(q for q in bank if not q["is_active"] and q["applies_to"] == "both")
    _config(client, s, cycle_id, question_ids=[rating_q["id"], manager_only["id"]])
    assert _status(client, s, cycle_id, "active").status_code == 200
    emp = _auth_headers(s["emp_user_a"])
    for bad in (
        [{"question_id": rating_q["id"], "rating": 4}],  # 3-point scale
        [{"question_id": rating_q["id"]}],  # no rating
        [{"question_id": manager_only["id"], "rating": 1}],  # not a self question
        [{"question_id": unasked["id"], "rating": 1}],  # not in this cycle
        [
            {"question_id": rating_q["id"], "rating": 1},
            {"question_id": rating_q["id"], "rating": 2},
        ],
    ):
        resp = _answer(client, emp, cycle_id, s["emp_a"].id, "self", bad)
        assert resp.status_code == 422, (bad, resp.text)
