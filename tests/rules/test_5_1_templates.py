"""Package 5.1 — the template engine.

T1  The catalogue is sound: each default names only its own merge fields, and the
    defaults render with the sample values leaving no {{ }} behind.
T2  An untouched company keeps today's email exactly (the hand-written function).
T3  A company's own wording is rendered from the same values; values are escaped in
    the HTML, so a name cannot inject markup.
T4  Saving checks the merge fields: an unknown one is 422 and nothing is saved.
T5  Preview renders unsaved wording with the sample values, saving nothing.
T6  Reset puts the shipped default back. Saves and resets are audited.
T7  The leave decision email really goes out in the company's wording.
T8  HR level only; one company's wording never reaches another company.
"""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.email_templates import leave_decision_email
from app.core.template_catalogue import TEMPLATES, render_text, sample_values, unknown_fields
from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import AuditLog, MessageTemplate
from app.modules.platform.service import TemplateService
from tests.conftest import TenantContext
from tests.integration.test_approval_hierarchy import _setup_hierarchy
from tests.integration.test_leaves import _create_leave_type, _next_monday_through_friday

URL = "/api/v1/templates"


@pytest.mark.parametrize("key", sorted(TEMPLATES))
def test_T1_the_catalogue_is_sound(key: str):
    spec = TEMPLATES[key]
    assert unknown_fields(spec, spec.default_subject, spec.default_body) == []
    rendered = render_text(spec.default_body, sample_values(spec))
    assert "{{" not in rendered and "}}" not in rendered


def _values() -> dict[str, str]:
    return {
        "employee.first_name": "<b>Asha</b>",
        "leave.decision": "rejected",
        "leave.start_date": "2026-12-14",
        "leave.end_date": "2026-12-18",
        "leave.rejection_reason": "Busy week",
    }


def _fallback():
    return leave_decision_email(
        first_name="<b>Asha</b>",
        status="rejected",
        start_date="2026-12-14",
        end_date="2026-12-18",
        rejection_reason="Busy week",
    )


def test_T2_an_untouched_company_keeps_todays_email(db: Session, company_a: TenantContext):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    rendered = TemplateService(db).render(
        company_a.company_id, "leave.decision", _values(), fallback=_fallback
    )
    assert rendered == _fallback()


def test_T3_a_companys_wording_is_rendered_and_escaped(client, db, company_a):
    body = (
        "Dear {{ employee.first_name }}, your leave {{ leave.start_date }} was "
        "{{ leave.decision }}."
    )
    resp = client.put(
        f"{URL}/leave.decision",
        headers=company_a.hr_headers,
        json={"subject": "Leave {{ leave.decision }}", "body": body},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_custom"] is True
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    subject, text, html = TemplateService(db).render(
        company_a.company_id, "leave.decision", _values(), fallback=_fallback
    )
    assert subject == "Leave rejected"
    assert text == "Dear <b>Asha</b>, your leave 2026-12-14 was rejected."
    assert "&lt;b&gt;Asha&lt;/b&gt;" in html and "<b>Asha</b>" not in html


@pytest.mark.parametrize(
    "body",
    [
        {"subject": "Hi", "body": "Hello {{ employee.salary }}"},
        {"subject": "{{ company.secret }}", "body": "Hello"},
        {"subject": "", "body": "Hello"},
        {"subject": "Hi", "body": ""},
        {"subject": "Hi", "body": "Hello", "extra": 1},
    ],
)
def test_T4_unknown_fields_are_refused(client, db, company_a, body):
    resp = client.put(f"{URL}/leave.decision", headers=company_a.hr_headers, json=body)
    assert resp.status_code == 422, resp.text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.scalars(select(MessageTemplate)).all() == []


def test_T4_an_unknown_template_is_404(client, company_a):
    resp = client.put(
        f"{URL}/nope.nothing", headers=company_a.hr_headers, json={"subject": "a", "body": "b"}
    )
    assert resp.status_code == 404


def test_T5_preview_uses_samples_and_saves_nothing(client, db, company_a):
    resp = client.post(
        f"{URL}/payroll.payslip_ready/preview",
        headers=company_a.hr_headers,
        json={
            "subject": "Pay for {{ payslip.month }}",
            "body": "Net: {{ payslip.net_pay }} <script>",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["subject"] == "Pay for December"
    assert body["text"] == "Net: INR 45000.00 <script>"
    assert "&lt;script&gt;" in body["html"]
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.scalars(select(MessageTemplate)).all() == []


def test_T6_reset_and_audit(client, db, company_a):
    h = company_a.hr_headers
    client.put(f"{URL}/leave.decision", headers=h, json={"subject": "S", "body": "B"})
    resp = client.delete(f"{URL}/leave.decision", headers=h)
    assert resp.status_code == 200, resp.text
    spec = TEMPLATES["leave.decision"]
    assert (resp.json()["subject"], resp.json()["is_custom"]) == (spec.default_subject, False)
    actions = db.scalars(
        select(AuditLog.action)
        .where(
            AuditLog.company_id == company_a.company_id, AuditLog.entity_type == "message_template"
        )
        .order_by(AuditLog.created_at)
    ).all()
    # Both rows share one test transaction, so created_at is equal and the
    # order is not defined (CI run 49206921222 got them reversed).
    assert sorted(actions) == ["TEMPLATE_RESET", "TEMPLATE_SAVED"]


def test_T7_the_leave_email_goes_out_in_the_companys_wording(client, db, company_a, email_outbox):
    h = _setup_hierarchy(client, db, company_a)
    client.put(
        f"{URL}/leave.decision",
        headers=company_a.hr_headers,
        json={
            "subject": "Your leave: {{ leave.decision }}",
            "body": "Hello {{ employee.first_name }}",
        },
    )
    lt = _create_leave_type(client, company_a.hr_headers)
    monday, friday = _next_monday_through_friday(db, company_a)
    leave = client.post(
        "/api/v1/leaves",
        headers=h["emp_headers"],
        json={
            "employee_id": h["emp"]["id"],
            "leave_type_id": lt["id"],
            "start_date": monday.isoformat(),
            "end_date": friday.isoformat(),
            "reason": "Trip",
        },
    ).json()
    email_outbox.clear()
    resp = client.put(
        f"/api/v1/leaves/{leave['id']}",
        headers=h["direct_headers"],
        json={"status": "rejected", "rejection_reason": "Busy"},
    )
    assert resp.status_code == 200, resp.text
    assert [m["subject"] for m in email_outbox] == ["Your leave: rejected"]


def test_T8_hr_only_and_per_company(client, db, company_a, company_b):
    assert client.get(URL, headers=company_a.manager_headers).status_code == 403
    assert (
        client.put(
            f"{URL}/leave.decision",
            headers=company_a.manager_headers,
            json={"subject": "a", "body": "b"},
        ).status_code
        == 403
    )
    client.put(
        f"{URL}/leave.decision",
        headers=company_b.hr_headers,
        json={"subject": "B only", "body": "B"},
    )
    mine = client.get(f"{URL}/leave.decision", headers=company_a.hr_headers).json()
    assert mine["is_custom"] is False and mine["subject"] != "B only"
    listed = {t["key"]: t for t in client.get(URL, headers=company_a.hr_headers).json()}
    assert set(listed) == set(TEMPLATES)
    assert [f["name"] for f in listed["leave.decision"]["fields"]][0] == "employee.first_name"
