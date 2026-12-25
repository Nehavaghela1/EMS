"""Package 21: onboarding and invites (ONBOARDING_VIEWS_SPEC O1–O22, settings boxes 3 and 4).

What this file proves, in the order of "what done looks like":
- a manager sees only the candidates joining their own team; anyone else's is 404;
- conversion is atomic: a failure part-way leaves no employee, no tasks, no audit (O7, O8);
- a converted candidate's record survives and stays linked (O6);
- mass invite invites exactly the candidates named: 5 of 500 is 5 (O9, O10);
- per-row outcomes, a partial failure reads as one (O12);
- re-invite issues a fresh link and the old one stops working (O11);
- no invite secret in a response, an audit entry, a log line or a URL (O13);
- a scheduled invite fires on its day and can be cancelled before (O14);
- an unresolved placeholder renders empty; preview shows a real candidate's message (O16, O18);
- templates per department through the override engine (O17); the task checklist (O19);
- mandatory documents block conversion when the setting says so (O21);
- every invite, re-invite, conversion and withdrawal is audited (O22);
- another tenant's candidate, invite, template and task are 404;
- box 3 and box 4 settings each change what happens; every limited route answers 429.
"""

import json
import logging
import re
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.locale import company_date_formatter
from app.core.security import create_access_token, hash_token
from app.core.template_catalogue import ONBOARDING_INVITE, render_text
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Department, Employee
from app.modules.identity.models import User, UserRole
from app.modules.onboarding.models import Candidate, CandidateInvite, CandidateTask
from app.modules.onboarding.service import OnboardingService
from app.modules.platform.models import AuditLog, EmployeeDocument
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_4_1_approval_engine import _emp

API = "/api/v1/onboarding"
SETTINGS = "/api/v1/companies/me/settings"
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
    b"\x00\x00\x00IEND\xaeB`\x82"
)
LINK = re.compile(r"/join#([A-Za-z0-9_\-]+)")


def _today():
    return default_company_today()


def _in(days: int) -> str:
    return (_today() + timedelta(days=days)).isoformat()


def _new(client: TestClient, h: dict, **fields) -> dict:
    body = {
        "first_name": fields.pop("first_name", "Asha"),
        "email": fields.pop("email", f"{uuid.uuid4().hex[:10]}@cand.example"),
        "joining_date": fields.pop("joining_date", _in(3)),
        **fields,
    }
    r = client.post(f"{API}/candidates", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _invite(client: TestClient, h: dict, ids: list, **extra) -> dict:
    r = client.post(
        f"{API}/invites", json={"candidate_ids": [str(i) for i in ids], **extra}, headers=h
    )
    assert r.status_code == 200, r.text
    return r.json()


def _token(outbox: list[dict], to: str) -> str:
    mails = [m for m in outbox if m["to"] == to]
    assert mails, f"no email to {to}"
    found = LINK.search(mails[-1]["text_body"])
    assert found, mails[-1]["text_body"]
    return found.group(1)


def _set(client: TestClient, h: dict, key: str, value) -> None:
    r = client.put(f"{SETTINGS}/{key}", json={"value": value}, headers=h)
    assert r.status_code == 200, r.text


def _dept(db: Session, tenant: TenantContext, name: str) -> Department:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    d = Department(company_id=tenant.company_id, name=name)
    db.add(d)
    db.commit()
    return d


def _headers(user: User) -> dict:
    token = create_access_token(
        sub=str(user.id), company_id=str(user.company_id), role=user.role.value
    )
    return {"Authorization": f"Bearer {token}"}


def _hr(db: Session, tenant: TenantContext) -> User:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    user = db.scalar(
        select(User).where(User.company_id == tenant.company_id, User.role == UserRole.hr_admin)
    )
    assert user is not None
    return user


def _complete_documents(client: TestClient, h: dict, cand: dict) -> None:
    """HR uploads and verifies every mandatory document."""
    for doc in cand["documents"]:
        if not doc["is_mandatory"]:
            continue
        r = client.post(
            f"{API}/candidates/{cand['id']}/documents/{doc['id']}/upload",
            files={"file": ("scan.png", PNG, "image/png")},
            headers=h,
        )
        assert r.status_code == 200, r.text
        r = client.post(f"{API}/candidates/{cand['id']}/documents/{doc['id']}/verify", headers=h)
        assert r.status_code == 200, r.text


# -- the candidate record (O4–O6) --------------------------------------------------------


def test_O4_O21_a_new_candidate_is_a_draft_with_the_settings_document_checklist(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents", ["id_proof", "bank_proof"])
    _set(client, h, "onboarding.optional_documents", ["bank_proof", "photo"])
    cand = _new(client, h, position="Accountant")
    assert cand["status"] == "draft"
    assert cand["invite_count"] == 0
    docs = {d["document_type"]: d["is_mandatory"] for d in cand["documents"]}
    # A type in both lists is mandatory, once.
    assert docs == {"id_proof": True, "bank_proof": True, "photo": False}
    assert cand["documents_mandatory"] == 2 and cand["documents_verified"] == 0


def test_a_second_open_candidate_with_the_same_email_is_refused(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    _new(client, h, email="same@cand.example")
    r = client.post(
        f"{API}/candidates",
        json={"first_name": "B", "email": "SAME@cand.example", "joining_date": _in(5)},
        headers=h,
    )
    assert r.status_code == 409


def test_O6_O7_conversion_creates_the_employee_from_the_candidate_and_keeps_the_link(
    client: TestClient, db: Session, company_a: TenantContext, email_outbox
):
    h = company_a.hr_headers
    dept = _dept(db, company_a, "Finance")
    manager, _ = _emp(client, db, company_a, None, first_name="Mona")
    _set(client, h, "onboarding.probation_months", "3")
    cand = _new(
        client,
        h,
        first_name="Ravi",
        last_name="Kumar",
        email="ravi.personal@cand.example",
        work_email="ravi@work.example",
        position="Analyst",
        department_id=str(dept.id),
        reporting_manager_id=str(manager.id),
        joining_date=_in(2),
    )
    _invite(client, h, [cand["id"]])
    _complete_documents(client, h, cand)

    r = client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["activation_sent_to"] == "ravi.personal@cand.example"

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    emp = db.get(Employee, uuid.UUID(out["employee_id"]))
    assert emp is not None
    assert (emp.first_name, emp.last_name, emp.email) == ("Ravi", "Kumar", "ravi@work.example")
    assert emp.personal_email == "ravi.personal@cand.example"
    assert emp.department_id == dept.id and emp.reporting_manager_id == manager.id
    assert emp.position == "Analyst" and emp.hire_date.isoformat() == _in(2)
    # The account activation is the existing mechanism, pending until they activate.
    assert emp.invitation_status.value == "sent" and emp.activation_token_hash
    # Probation from the box 3 setting: 3 months from joining.
    assert emp.probation_end_date is not None
    assert (emp.probation_end_date.year * 12 + emp.probation_end_date.month) - (
        emp.hire_date.year * 12 + emp.hire_date.month
    ) == 3

    detail = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()
    assert detail["status"] == "converted" and detail["employee_id"] == out["employee_id"]
    assert detail["invites"], "onboarding history survives the conversion"
    carried = db.scalars(
        select(EmployeeDocument).where(EmployeeDocument.employee_id == emp.id)
    ).all()
    assert {d.document_type for d in carried} == {
        d["document_type"] for d in cand["documents"] if d["is_mandatory"]
    }
    assert any(
        m["to"] == "ravi.personal@cand.example" and "/activate/" in m["text_body"]
        for m in email_outbox
    )
    # A converted candidate is locked.
    r = client.patch(f"{API}/candidates/{cand['id']}", json={"position": "X"}, headers=h)
    assert r.status_code == 409


def test_O8_a_failure_part_way_through_conversion_writes_nothing(
    client: TestClient, db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents_gate", "off")
    client.post(
        f"{API}/task-templates",
        json={"title": "Laptop", "owner_role": "hr", "trigger": "conversion"},
        headers=h,
    )
    cand = _new(client, h, email="half@cand.example", work_email="half@work.example")

    def boom(self, candidate, employee):  # the last step before the commit
        raise RuntimeError("disk full")

    real_carry = OnboardingService._carry_documents
    monkeypatch.setattr(OnboardingService, "_carry_documents", boom)
    hr = _hr(db, company_a)
    with pytest.raises(RuntimeError):
        OnboardingService(db).convert(hr, uuid.UUID(cand["id"]), confirm_warnings=False)

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.scalar(select(Employee).where(Employee.email == "half@work.example")) is None
    row = db.get(Candidate, uuid.UUID(cand["id"]))
    assert row is not None and row.status == "draft" and row.employee_id is None
    assert db.scalars(select(CandidateTask).where(CandidateTask.candidate_id == row.id)).all() == []
    actions = set(
        db.scalars(select(AuditLog.action).where(AuditLog.company_id == company_a.company_id)).all()
    )
    assert "CANDIDATE_CONVERTED" not in actions and "EMPLOYEE_CREATED" not in actions

    # The same candidate converts cleanly once the fault is gone, with every part done.
    monkeypatch.setattr(OnboardingService, "_carry_documents", real_carry)
    r = client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h)
    assert r.status_code == 200, r.text
    db.expire_all()
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = db.get(Candidate, uuid.UUID(cand["id"]))
    assert row is not None and row.status == "converted" and row.converted_at is not None
    emp = db.scalar(select(Employee).where(Employee.email == "half@work.example"))
    assert emp is not None and row.employee_id == emp.id
    titles = [
        t.title
        for t in db.scalars(select(CandidateTask).where(CandidateTask.candidate_id == row.id))
    ]
    assert titles == ["Laptop"]
    done = db.scalar(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id, AuditLog.action == "CANDIDATE_CONVERTED"
        )
    )
    assert done is not None and done.entity_type == "candidate" and done.entity_id == row.id
    assert done.details["employee_id"] == str(emp.id) and done.details["tasks_created"] == 1


# -- invites (O9–O14) ---------------------------------------------------------------------


def test_O10_five_of_five_hundred_invites_five_and_says_five(
    client: TestClient, db: Session, company_a: TenantContext, email_outbox
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    rows = [
        Candidate(
            company_id=company_a.company_id,
            first_name=f"C{n:03d}",
            email=f"c{n:03d}@bulk.example",
            joining_date=_today() + timedelta(days=10 + n % 3),
            position="Engineer" if n % 100 == 7 else "Sales",
            status="draft",
        )
        for n in range(500)
    ]
    db.add_all(rows)
    db.commit()
    h = company_a.hr_headers
    listed = client.get(f"{API}/candidates", params={"q": "Engineer"}, headers=h).json()
    assert len(listed) == 5
    email_outbox.clear()
    result = _invite(client, h, [c["id"] for c in listed])
    assert result["requested"] == 5 and result["sent"] == 5
    assert len(result["results"]) == 5
    assert len(email_outbox) == 5
    assert sorted(m["to"] for m in email_outbox) == sorted(c["email"] for c in listed)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    invited = db.scalars(
        select(Candidate).where(
            Candidate.company_id == company_a.company_id, Candidate.status == "invited"
        )
    ).all()
    assert len(invited) == 5


def test_O12_each_row_has_its_own_outcome_and_a_partial_failure_reads_as_one(
    client: TestClient, db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    h = company_a.hr_headers
    fresh = _new(client, h, first_name="Fresh")
    gone = _new(client, h, first_name="Gone")
    client.post(
        f"{API}/candidates/{gone['id']}/withdraw", json={"reason": "Took another offer"}, headers=h
    )
    responded = _new(client, h, first_name="Answered")
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.get(Candidate, uuid.UUID(responded["id"])).status = "details_submitted"
    db.commit()
    bounce = _new(client, h, first_name="Bounce", email="bounce@cand.example")

    import app.workers.tasks.email as email_tasks

    real = email_tasks.send_email_task.delay

    def flaky(**kwargs):
        if kwargs["to"] == "bounce@cand.example":
            raise ConnectionError("broker down")
        return real(**kwargs)

    monkeypatch.setattr(email_tasks.send_email_task, "delay", flaky)
    missing = uuid.uuid4()
    out = _invite(client, h, [fresh["id"], gone["id"], responded["id"], bounce["id"], missing])
    by_id = {r["candidate_id"]: r for r in out["results"]}
    assert by_id[fresh["id"]]["outcome"] == "sent"
    assert by_id[gone["id"]]["outcome"] == "failed"
    assert "Took another offer" in by_id[gone["id"]]["reason"]
    assert by_id[responded["id"]]["outcome"] == "skipped"
    assert by_id[bounce["id"]]["outcome"] == "failed"
    assert "could not be queued" in by_id[bounce["id"]]["reason"]
    assert by_id[str(missing)]["outcome"] == "failed"
    assert (out["sent"], out["failed"], out["skipped"]) == (1, 3, 1)
    # The failed send is undone: no live link, still a draft.
    detail = client.get(f"{API}/candidates/{bounce['id']}", headers=h).json()
    assert detail["status"] == "draft" and detail["invite_count"] == 0
    assert detail["invites"][0]["status"] == "failed"
    assert "could not be queued" in detail["invites"][0]["failure_reason"]
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    stored = db.get(Candidate, uuid.UUID(bounce["id"]))
    assert stored is not None and stored.invite_token_hash is None
    failed = db.scalar(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.action == "CANDIDATE_INVITE_FAILED",
        )
    )
    assert failed is not None and failed.entity_type == "candidate"
    assert failed.entity_id == stored.id and failed.actor_user_id is not None
    assert failed.details == {
        "invite_id": detail["invites"][0]["id"],
        "reason": detail["invites"][0]["failure_reason"],
    }


def test_O11_reinvite_issues_a_fresh_link_and_the_old_one_stops_working(
    client: TestClient, company_a: TenantContext, email_outbox
):
    h = company_a.hr_headers
    cand = _new(client, h, email="again@cand.example")
    _invite(client, h, [cand["id"]])
    old = _token(email_outbox, "again@cand.example")
    assert client.post(f"{API}/join/view", json={"token": old}).status_code == 200

    out = _invite(client, h, [cand["id"]])
    assert out["results"][0]["outcome"] == "sent"
    assert out["results"][0]["invite_count"] == 2
    new = _token(email_outbox, "again@cand.example")
    assert new != old
    assert client.post(f"{API}/join/view", json={"token": old}).status_code == 404
    assert client.post(f"{API}/join/view", json={"token": new}).status_code == 200
    listed = client.get(f"{API}/candidates", headers=h).json()
    row = next(c for c in listed if c["id"] == cand["id"])
    assert row["invite_count"] == 2 and row["last_invited_at"]


def test_O15_the_chosen_template_is_sent_resolved_and_the_send_is_recorded(
    client: TestClient, db: Session, company_a: TenantContext, email_outbox
):
    """The template picked for the batch beats the default, every merge field in it is
    filled (expiry from the link-validity setting, sender = the HR person who sent it),
    and the invite row and audit entries say what went out."""
    hr_emp, hr_user = _emp(client, db, company_a, UserRole.hr_admin, first_name="Hema")
    assert hr_user is not None
    h = _headers(hr_user)
    _set(client, company_a.hr_headers, "onboarding.invite_link_valid_days", 9)
    default = client.post(
        f"{API}/invite-templates",
        json={"name": "Plain", "subject": "Plain", "body": "Plain {{invite.link}}"},
        headers=company_a.hr_headers,
    ).json()
    assert default["is_default"] is True
    chosen = client.post(
        f"{API}/invite-templates",
        json={
            "name": "Warm",
            "subject": "Hi\n{{candidate.first_name}}",
            "body": "From {{sender.name}}. Open {{invite.link}} by {{invite.expires_on}}.",
        },
        headers=company_a.hr_headers,
    ).json()
    cand = _new(client, h, first_name="Ravi", email="warm@cand.example")
    _invite(client, h, [cand["id"]], template_id=chosen["id"])

    mail = email_outbox[-1]
    assert mail["to"] == "warm@cand.example"
    assert mail["subject"] == "Hi Ravi"
    write = company_date_formatter(db, company_a.company_id)
    expires = write(_today() + timedelta(days=9))
    assert f"by {expires}." in mail["text_body"]
    assert mail["text_body"].startswith("From Hema")
    assert "Plain" not in mail["text_body"]
    assert mail["html_body"] and "Hema" in mail["html_body"]

    row = client.get(f"{API}/invites", headers=company_a.hr_headers).json()
    sent = next(i for i in row if i["candidate_id"] == cand["id"])
    assert sent["status"] == "sent" and sent["sent_at"] and not sent["is_reinvite"]
    assert sent["sent_to"] == "warm@cand.example" and sent["template_name"] == "Warm"
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    stored = db.scalar(
        select(CandidateInvite).where(CandidateInvite.candidate_id == uuid.UUID(cand["id"]))
    )
    assert stored is not None and stored.requested_by == hr_user.id

    again = _invite(client, h, [cand["id"]])["results"][0]
    assert again["outcome"] == "sent" and "earlier link no longer works" in again["reason"]
    audits = {
        a.action: a
        for a in db.scalars(
            select(AuditLog).where(
                AuditLog.company_id == company_a.company_id,
                AuditLog.entity_id == uuid.UUID(cand["id"]),
            )
        )
    }
    first = audits["CANDIDATE_INVITED"]
    assert first.entity_type == "candidate" and first.actor_user_id == hr_user.id
    assert first.details["invite_id"] == str(stored.id)
    assert first.details["invite_count"] == 1 and first.details["sent_to"] == "warm@cand.example"
    assert audits["CANDIDATE_REINVITED"].details["invite_count"] == 2


def test_O13_the_invite_secret_is_in_no_response_audit_entry_log_or_url(
    client: TestClient,
    db: Session,
    company_a: TenantContext,
    email_outbox,
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.DEBUG)
    h = company_a.hr_headers
    cand = _new(client, h, email="secret@cand.example")
    bodies = [_invite(client, h, [cand["id"]])]
    token = _token(email_outbox, "secret@cand.example")
    digest = hash_token(token)
    # The email link carries it in the fragment, which a browser never sends anywhere.
    assert f"/join#{token}" in email_outbox[-1]["text_body"]
    bodies.append(client.post(f"{API}/join/view", json={"token": token}).json())
    for url in (
        f"{API}/candidates",
        f"{API}/candidates/{cand['id']}",
        f"{API}/invites",
        f"{API}/tasks",
    ):
        bodies.append(client.get(url, headers=h).json())
    text = json.dumps(bodies)
    assert token not in text and digest not in text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    audit = json.dumps(
        [
            a.details
            for a in db.scalars(select(AuditLog).where(AuditLog.company_id == company_a.company_id))
        ],
        default=str,
    )
    assert token not in audit and digest not in audit
    assert token not in caplog.text and digest not in caplog.text
    # No onboarding route takes a secret in its URL.
    from app.main import app
    from tests.security.test_route_access_matrix import _discover_app_routes

    paths = [p for _m, p, _r in _discover_app_routes(app) if p.startswith("/api/v1/onboarding")]
    assert len(paths) == 29 and not any("token" in p for p in paths)


def test_O14_a_scheduled_invite_fires_on_its_day_and_can_be_cancelled(
    client: TestClient, db: Session, company_a: TenantContext, email_outbox
):
    h = company_a.hr_headers
    later = _new(client, h, email="later@cand.example", joining_date=_in(5))
    soon = _new(client, h, email="soon@cand.example", joining_date=_in(1))
    out = _invite(client, h, [later["id"], soon["id"]], timing="day_before_joining")
    assert out["scheduled"] == 2 and out["sent"] == 0
    assert not [m for m in email_outbox if m["to"] in ("later@cand.example", "soon@cand.example")]
    detail = client.get(f"{API}/candidates/{later['id']}", headers=h).json()
    assert detail["status"] == "draft" and detail["scheduled_invite_on"] == _in(4)
    invite_id = detail["invites"][0]["id"]
    assert client.post(f"{API}/invites/{invite_id}/cancel", headers=h).status_code == 200
    assert client.post(f"{API}/invites/{invite_id}/cancel", headers=h).status_code == 409

    # The sweep: soon's day (today) has come; later's was cancelled.
    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    assert OnboardingService(db).send_due_invites() == 1
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert [m["to"] for m in email_outbox] == ["soon@cand.example"]
    assert client.get(f"{API}/candidates/{soon['id']}", headers=h).json()["status"] == "invited"
    assert client.get(f"{API}/candidates/{later['id']}", headers=h).json()["status"] == "draft"


def test_O14_a_send_day_already_past_fails_with_the_reason(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    cand = _new(client, h, joining_date=_in(0))
    out = _invite(client, h, [cand["id"]], timing="day_before_joining")
    assert out["results"][0]["outcome"] == "failed"
    assert "already passed" in out["results"][0]["reason"]
    r = client.post(
        f"{API}/invites", json={"candidate_ids": [cand["id"]], "timing": "on_date"}, headers=h
    )
    assert r.status_code == 422


# -- templates (O15–O18) ------------------------------------------------------------------


def test_O16_an_unresolved_placeholder_renders_empty():
    assert render_text("Hi {{ candidate.role }}!", {}) == "Hi !"
    assert render_text("{{ nothing.here }}x", {"other": "y"}) == "x"
    assert "{{" not in render_text(ONBOARDING_INVITE.default_body, {})


def test_O15_O16_O18_templates_refuse_unknown_fields_and_preview_a_real_candidate(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    r = client.post(
        f"{API}/invite-templates",
        json={"name": "Bad", "subject": "Hi", "body": "{{ candidate.salary }}"},
        headers=h,
    )
    assert r.status_code == 422 and "candidate.salary" in r.text
    cand = _new(client, h, first_name="Meera", joining_date=_in(9))
    r = client.post(
        f"{API}/invite-templates/preview",
        json={
            "candidate_id": cand["id"],
            "subject": "Welcome {{ candidate.first_name }}",
            "body": "Role: [{{ candidate.role }}] Link: {{ invite.link }}",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["to"] == cand["email"] and out["subject"] == "Welcome Meera"
    # No position: the placeholder renders empty, never as the raw token.
    assert "Role: []" in out["body"] and "{{" not in out["body"]
    # A preview never contains a real secret.
    assert "secret link made when the invite is sent" in out["body"]


def test_O17_a_department_gets_its_own_template_through_the_override_engine(
    client: TestClient, db: Session, company_a: TenantContext, email_outbox
):
    h = company_a.hr_headers
    std = client.post(
        f"{API}/invite-templates",
        json={"name": "Standard", "subject": "Standard welcome", "body": "{{ invite.link }}"},
        headers=h,
    ).json()
    eng = client.post(
        f"{API}/invite-templates",
        json={"name": "Engineering", "subject": "Engineering welcome", "body": "{{ invite.link }}"},
        headers=h,
    ).json()
    assert std["is_default"] and not eng["is_default"]
    dept = _dept(db, company_a, "Engineering")
    r = client.post(
        f"{SETTINGS}/onboarding.invite_template/overrides",
        json={"scope_type": "department", "scope_value": str(dept.id), "value": eng["id"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    a = _new(client, h, email="eng@cand.example", department_id=str(dept.id))
    b = _new(client, h, email="other@cand.example")
    _invite(client, h, [a["id"], b["id"]])
    subjects = {m["to"]: m["subject"] for m in email_outbox}
    assert subjects["eng@cand.example"] == "Engineering welcome"
    assert subjects["other@cand.example"] == "Standard welcome"
    r = client.delete(f"{API}/invite-templates/{std['id']}", headers=h)
    assert r.status_code == 409  # the default goes last


# -- tasks (O19) and documents (O21) ---------------------------------------------------------


def test_O19_checklist_tasks_by_role_with_due_offsets_matching_the_department(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    sales = _dept(db, company_a, "Sales")
    other = _dept(db, company_a, "Ops")
    for body in (
        {"title": "Laptop", "owner_role": "hr", "due_offset_days": -2, "blocks_conversion": True},
        {"title": "Meet the team", "owner_role": "manager", "due_offset_days": 5},
        {"title": "Sales kit", "owner_role": "hr", "department_id": str(sales.id)},
        {"title": "Ops kit", "owner_role": "hr", "department_id": str(other.id)},
        {"title": "Payroll set-up", "owner_role": "hr", "trigger": "conversion"},
    ):
        assert client.post(f"{API}/task-templates", json=body, headers=h).status_code == 201
    cand = _new(client, h, department_id=str(sales.id), joining_date=_in(6))
    _invite(client, h, [cand["id"]])
    _invite(client, h, [cand["id"]])  # re-invite never duplicates tasks
    tasks = {
        t["title"]: t
        for t in client.get(f"{API}/candidates/{cand['id']}", headers=h).json()["tasks"]
    }
    assert set(tasks) == {"Laptop", "Meet the team", "Sales kit"}
    assert tasks["Laptop"]["due_date"] == _in(4)
    # No manager: manager tasks go to HR by default (onboarding.manager_task_fallback).
    assert tasks["Meet the team"]["owner_role"] == "hr"
    check = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()["conversion"]
    assert not check["allowed"] and any("Laptop" in b for b in check["blockers"])
    r = client.put(
        f"{API}/tasks/{tasks['Laptop']['id']}/status", json={"status": "done"}, headers=h
    )
    assert r.status_code == 200
    open_tasks = client.get(f"{API}/tasks", params={"status": "open"}, headers=h).json()
    assert "Laptop" not in {t["title"] for t in open_tasks}


@pytest.mark.parametrize("gate", ["block", "warn", "off"])
def test_O21_mandatory_documents_gate_conversion_as_the_setting_says(
    client: TestClient, company_a: TenantContext, gate: str
):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents_gate", gate)
    cand = _new(client, h)
    r = client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h)
    if gate == "block":
        assert r.status_code == 409 and "Mandatory documents" in r.text
        _complete_documents(client, h, cand)
        r = client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h)
        assert r.status_code == 200, r.text
    elif gate == "warn":
        assert r.status_code == 409
        assert r.json()["error"]["details"]["confirmation_required"] is True
        r = client.post(
            f"{API}/candidates/{cand['id']}/convert", json={"confirm_warnings": True}, headers=h
        )
        assert r.status_code == 200, r.text
    else:
        assert r.status_code == 200, r.text


def test_O21_the_candidate_fills_the_form_and_hr_verifies_or_rejects_with_a_reason(
    client: TestClient, company_a: TenantContext, email_outbox
):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents", ["id_proof"])
    _set(client, h, "onboarding.optional_documents", [])
    cand = _new(client, h, email="form@cand.example")
    _invite(client, h, [cand["id"]])
    token = _token(email_outbox, "form@cand.example")
    view = client.post(f"{API}/join/view", json={"token": token}).json()
    assert view["status"] == "invited" and view["can_submit"]
    r = client.post(
        f"{API}/join/details", json={"token": token, "details": {"date_of_birth": "1995-02-03"}}
    )
    assert r.status_code == 422  # required details missing
    details = {
        "date_of_birth": "1995-02-03",
        "current_address": "12 Example Road",
        "emergency_contact_name": "Raj",
        "emergency_contact_phone": "99999",
    }
    r = client.post(f"{API}/join/details", json={"token": token, "details": details})
    assert r.status_code == 200 and r.json()["status"] == "details_submitted"
    doc_id = view["documents"][0]["id"]
    r = client.post(
        f"{API}/join/upload",
        data={"token": token, "document_id": doc_id},
        files={"file": ("id.png", PNG, "image/png")},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"{API}/candidates/{cand['id']}/documents/{doc_id}/reject",
        json={"reason": "Blurry"},
        headers=h,
    )
    assert r.status_code == 200
    view = client.post(f"{API}/join/view", json={"token": token}).json()
    assert view["documents"][0]["status"] == "rejected"
    assert view["documents"][0]["rejection_reason"] == "Blurry"
    client.post(
        f"{API}/join/upload",
        data={"token": token, "document_id": doc_id},
        files={"file": ("id.png", PNG, "image/png")},
    )
    r = client.post(f"{API}/candidates/{cand['id']}/documents/{doc_id}/verify", headers=h)
    assert r.json()["status"] == "documents_verified"
    assert (
        client.get(f"{API}/candidates/{cand['id']}/documents/{doc_id}/file", headers=h).status_code
        == 200
    )


# -- audit (O22), withdrawal (O5) -----------------------------------------------------------


def test_O22_invite_reinvite_conversion_and_withdrawal_are_audited(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents_gate", "off")
    a = _new(client, h)
    b = _new(client, h)
    _invite(client, h, [a["id"]])
    _invite(client, h, [a["id"]])
    client.post(f"{API}/candidates/{a['id']}/convert", json={}, headers=h)
    r = client.post(f"{API}/candidates/{b['id']}/withdraw", json={"reason": "  "}, headers=h)
    assert r.status_code == 422  # a withdrawal needs a reason
    client.post(f"{API}/candidates/{b['id']}/withdraw", json={"reason": "No show"}, headers=h)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    actions = db.scalars(
        select(AuditLog.action).where(AuditLog.company_id == company_a.company_id)
    ).all()
    for action in (
        "CANDIDATE_INVITED",
        "CANDIDATE_REINVITED",
        "CANDIDATE_CONVERTED",
        "CANDIDATE_WITHDRAWN",
    ):
        assert action in actions, action


def test_O5_withdrawal_kills_the_link_and_cancels_a_scheduled_invite(
    client: TestClient, company_a: TenantContext, email_outbox
):
    h = company_a.hr_headers
    cand = _new(client, h, email="leave@cand.example", joining_date=_in(9))
    _invite(client, h, [cand["id"]])
    token = _token(email_outbox, "leave@cand.example")
    _invite(client, h, [cand["id"]], timing="day_before_joining")
    client.post(f"{API}/candidates/{cand['id']}/withdraw", json={"reason": "Declined"}, headers=h)
    assert client.post(f"{API}/join/view", json={"token": token}).status_code == 404
    detail = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()
    assert detail["status"] == "withdrawn" and detail["withdrawn_reason"] == "Declined"
    assert detail["scheduled_invite_on"] is None
    assert (
        client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h).status_code == 409
    )


# -- scope (O3) and isolation ------------------------------------------------------------------


def test_O3_a_manager_sees_only_their_own_team_read_only(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    mine_mgr, mine_user = _emp(client, db, company_a, UserRole.manager, first_name="Maya")
    other_mgr, _ = _emp(client, db, company_a, None, first_name="Otto")
    assert mine_user is not None
    mh = _headers(mine_user)
    mine = _new(client, h, reporting_manager_id=str(mine_mgr.id))
    theirs = _new(client, h, reporting_manager_id=str(other_mgr.id))
    ids = {c["id"] for c in client.get(f"{API}/candidates", headers=mh).json()}
    assert ids == {mine["id"]}
    assert client.get(f"{API}/candidates/{mine['id']}", headers=mh).status_code == 200
    assert client.get(f"{API}/candidates/{theirs['id']}", headers=mh).status_code == 404
    detail = client.get(f"{API}/candidates/{mine['id']}", headers=mh).json()
    assert (
        not detail["can_edit"] and not detail["can_invite"] and not detail["can_verify_documents"]
    )
    assert client.patch(f"{API}/candidates/{mine['id']}", json={}, headers=mh).status_code == 403
    assert (
        client.post(f"{API}/invites", json={"candidate_ids": [mine["id"]]}, headers=mh).status_code
        == 403
    )
    assert client.get(f"{API}/candidates", headers=company_a.employee_headers).status_code == 403


def test_task_can_update_flag_matches_what_the_server_allows(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    mgr, user = _emp(client, db, company_a, UserRole.manager, first_name="Tara")
    assert user is not None
    mh = _headers(user)
    for body in (
        {"title": "Laptop", "owner_role": "hr"},
        {"title": "Meet the team", "owner_role": "manager"},
    ):
        assert client.post(f"{API}/task-templates", json=body, headers=h).status_code == 201
    cand = _new(client, h, reporting_manager_id=str(mgr.id))
    _invite(client, h, [cand["id"]])
    detail = client.get(f"{API}/candidates/{cand['id']}", headers=mh).json()
    assert detail["detail_fields"] and "date_of_birth" in detail["detail_fields"]
    flags = {t["title"]: t["can_update"] for t in detail["tasks"]}
    assert flags == {"Laptop": False, "Meet the team": True}
    hr_flags = {
        t["title"]: t["can_update"]
        for t in client.get(f"{API}/candidates/{cand['id']}", headers=h).json()["tasks"]
    }
    assert hr_flags == {"Laptop": True, "Meet the team": True}
    for t in detail["tasks"]:
        code = client.put(
            f"{API}/tasks/{t['id']}/status", json={"status": "done"}, headers=mh
        ).status_code
        assert code == (200 if t["can_update"] else 403)


def test_document_verifier_setting_lets_the_candidates_manager_verify(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    mgr, user = _emp(client, db, company_a, UserRole.manager, first_name="Vera")
    assert user is not None
    mh = _headers(user)
    cand = _new(client, h, reporting_manager_id=str(mgr.id))
    doc = cand["documents"][0]
    client.post(
        f"{API}/candidates/{cand['id']}/documents/{doc['id']}/upload",
        files={"file": ("a.png", PNG, "image/png")},
        headers=h,
    )
    url = f"{API}/candidates/{cand['id']}/documents/{doc['id']}/verify"
    assert client.post(url, headers=mh).status_code == 403
    _set(client, h, "onboarding.document_verifier", "hr_or_manager")
    assert client.post(url, headers=mh).status_code == 200


def test_another_tenants_candidate_invite_template_and_task_are_404(
    client: TestClient, company_a: TenantContext, company_b: TenantContext
):
    h, hb = company_a.hr_headers, company_b.hr_headers
    cand = _new(client, h, joining_date=_in(9))
    tpl = client.post(
        f"{API}/invite-templates", json={"name": "A", "subject": "A", "body": "A"}, headers=h
    ).json()
    task_tpl = client.post(
        f"{API}/task-templates", json={"title": "Desk", "owner_role": "hr"}, headers=h
    ).json()
    _invite(client, h, [cand["id"]], timing="day_before_joining")
    detail = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()
    invite_id = detail["invites"][0]["id"]
    _invite(client, h, [cand["id"]])
    task_id = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()["tasks"][0]["id"]

    assert client.get(f"{API}/candidates/{cand['id']}", headers=hb).status_code == 404
    assert (
        client.patch(
            f"{API}/candidates/{cand['id']}", json={"position": "x"}, headers=hb
        ).status_code
        == 404
    )
    assert client.post(f"{API}/invites/{invite_id}/cancel", headers=hb).status_code == 404
    assert (
        client.put(
            f"{API}/invite-templates/{tpl['id']}",
            json={"name": "B", "subject": "B", "body": "B"},
            headers=hb,
        ).status_code
        == 404
    )
    assert (
        client.put(f"{API}/tasks/{task_id}/status", json={"status": "done"}, headers=hb).status_code
        == 404
    )
    assert (
        client.put(
            f"{API}/task-templates/{task_tpl['id']}",
            json={"title": "X", "owner_role": "hr"},
            headers=hb,
        ).status_code
        == 404
    )
    # Company B's invite of A's candidate is a per-row failure, not an invite.
    out = _invite(client, hb, [cand["id"]])
    assert out["results"][0]["outcome"] == "failed" and out["sent"] == 0
    assert client.get(f"{API}/candidates", headers=hb).json() == []


# -- box 3 and box 4 settings --------------------------------------------------------------


def test_box3_conversion_opens_n_days_before_joining(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents_gate", "off")
    cand = _new(client, h, joining_date=_in(10))
    check = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()["conversion"]
    assert not check["allowed"] and check["opens_on"] == _in(3)
    assert (
        client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h).status_code == 409
    )
    _set(client, h, "onboarding.portal_access_days", "any_time")
    assert (
        client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h).status_code == 200
    )


def test_box3_invite_link_lasts_the_configured_days(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    _set(client, h, "onboarding.invite_link_valid_days", 3)
    cand = _new(client, h)
    _invite(client, h, [cand["id"]])
    detail = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()
    expires = detail["invite_link_expires_at"][:10]
    assert expires in {(_today() + timedelta(days=d)).isoformat() for d in (2, 3, 4)}


def test_box3_probation_length_by_department_override(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents_gate", "off")
    dept = _dept(db, company_a, "Interns")
    r = client.post(
        f"{SETTINGS}/onboarding.probation_months/overrides",
        json={"scope_type": "department", "scope_value": str(dept.id), "value": "0"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    cand = _new(client, h, department_id=str(dept.id))
    out = client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h).json()
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.get(Employee, uuid.UUID(out["employee_id"])).probation_end_date is None


def test_box3_buddy_rule_picks_the_longest_serving_colleague(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    _set(client, h, "onboarding.mandatory_documents_gate", "off")
    dept = _dept(db, company_a, "Support")
    senior, _ = _emp(
        client,
        db,
        company_a,
        None,
        first_name="Sen",
        department_id=str(dept.id),
        hire_date=(_today() - timedelta(days=900)).isoformat(),
    )
    _emp(
        client,
        db,
        company_a,
        None,
        first_name="Jun",
        department_id=str(dept.id),
        hire_date=(_today() - timedelta(days=30)).isoformat(),
    )
    cand = _new(client, h, department_id=str(dept.id))
    r = client.patch(
        f"{API}/candidates/{cand['id']}", json={"buddy_employee_id": str(senior.id)}, headers=h
    )
    assert r.status_code == 422  # buddies off by default
    _set(client, h, "onboarding.buddy_rule", "senior_in_department")
    client.post(f"{API}/candidates/{cand['id']}/convert", json={}, headers=h)
    detail = client.get(f"{API}/candidates/{cand['id']}", headers=h).json()
    assert detail["buddy_employee_id"] == str(senior.id)


def test_box3_probation_extension_limits(client: TestClient, db: Session, company_a: TenantContext):
    h = company_a.hr_headers
    emp, _ = _emp(
        client,
        db,
        company_a,
        None,
        hire_date=(_today() - timedelta(days=200)).isoformat(),
        probation_end_date=_today().isoformat(),
    )
    url = f"/api/v1/employees/{emp.id}/probation-decision"
    _set(client, h, "onboarding.probation_extensions", "never")
    body = {"outcome": "extended", "new_end_date": _in(30), "reason": "More time"}
    r = client.post(url, json=body, headers=h)
    assert r.status_code == 409, r.text
    _set(client, h, "onboarding.probation_extensions", "once")
    _set(client, h, "onboarding.probation_max_extension_months", "1")
    r = client.post(url, json={**body, "new_end_date": _in(90)}, headers=h)
    assert r.status_code == 422, r.text
    assert client.post(url, json=body, headers=h).status_code in (200, 201)


def test_box4_notice_period_by_department_through_the_override_engine(
    client: TestClient, db: Session, company_a: TenantContext
):
    h = company_a.hr_headers
    dept = _dept(db, company_a, "Leadership")
    r = client.post(
        f"{SETTINGS}/hr.notice_period_days_l2/overrides",
        json={"scope_type": "department", "scope_value": str(dept.id), "value": 90},
        headers=h,
    )
    assert r.status_code == 200, r.text
    inside, _ = _emp(client, db, company_a, None, level="L2", department_id=str(dept.id))
    outside, _ = _emp(client, db, company_a, None, level="L2")
    assert inside.notice_period_days == 90
    assert outside.notice_period_days == 30


def test_config_tells_the_screens_the_settings(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    _set(client, h, "onboarding.default_invite_timing", "week_before_joining")
    cfg = client.get(f"{API}/config", headers=h).json()
    assert cfg["default_invite_timing"] == "week_before_joining"
    assert cfg["max_invite_batch"] == 500 and "id_proof" in cfg["document_types"]


# -- rate limits ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "limit", "public"),
    [
        ("get", "/candidates", 60, False),
        ("post", "/candidates", 30, False),
        ("post", "/invites", 10, False),
        ("post", "/invite-templates/preview", 60, False),
        ("post", "/candidates/{cid}/convert", 20, False),
        ("post", "/candidates/{cid}/documents/{did}/upload", 20, False),
        ("post", "/join/view", 20, True),
        ("post", "/join/details", 10, True),
        ("post", "/join/upload", 10, True),
    ],
)
def test_limited_routes_answer_429(
    client: TestClient, company_a: TenantContext, limits_on, method, path, limit, public
):
    """A valid body every time, so each call reaches the limiter (validation runs first)."""
    cid, did = uuid.uuid4(), uuid.uuid4()
    url = API + path.format(cid=cid, did=did)
    headers = {} if public else company_a.hr_headers

    def body() -> dict:
        kwargs: dict = {"headers": headers}
        if path.endswith("upload"):
            kwargs["files"] = {"file": ("a.png", PNG, "image/png")}
            if public:
                kwargs["data"] = {"token": "x" * 20, "document_id": str(did)}
        elif public:
            kwargs["json"] = {"token": "x" * 20}
        elif path == "/candidates" and method == "post":
            kwargs["json"] = {
                "first_name": "Rate",
                "email": f"{uuid.uuid4().hex[:10]}@cand.example",
                "joining_date": _in(5),
            }
        elif path == "/invites":
            kwargs["json"] = {"candidate_ids": [str(cid)]}
        elif path.endswith("preview"):
            kwargs["json"] = {"candidate_id": str(cid), "subject": "S", "body": "B"}
        elif method == "post":
            kwargs["json"] = {}
        return kwargs

    codes = [getattr(client, method)(url, **body()).status_code for _ in range(limit + 1)]
    assert 429 not in codes[:limit]
    assert codes[-1] == 429


def test_invite_rows_are_never_more_than_named(db: Session, company_a: TenantContext):
    """O10 at the model level: nothing but the named candidates gets an invite row."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.scalars(select(CandidateInvite)).all() == []
