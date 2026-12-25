# ruff: noqa: F811
"""Payroll package 43: payslip and letter templates, payroll letters, employee portal.

D1  The catalogue is sound: every letter's default wording names only its own merge
    fields and renders with no {{ }} left; every kind has at least one layout.
D2  An untouched company sees every kind with the catalogue defaults, the first layout
    as default, nothing custom; a real document draws with exactly those defaults.
D3  Saving stores only the options given, audited; an option the kind does not offer,
    an unknown merge field, a bad colour or picture is 422 and nothing is saved; an
    unknown kind or layout is 404.
D4  Set as default: exactly one default layout per kind, moved by the action, audited;
    the real payslip download uses the default layout and its options.
D5  Reset puts the catalogue options back; the layout stays the default.
D6  Preview draws a real PDF from unsaved options and saves nothing.
D7  Templates are HR-level only; one company's templates never reach another
    (API and RLS).
D8  The real payslip: tax number and bank account only ever masked, each only when
    enabled; YTD sums this fiscal year's approved runs; hidden details stay hidden.
D9  Employees download only the letters the company allows (Employee portal setting);
    HR can always download them.
D10 Salary revision letter: the revision's own figures (new and previous CTC, date,
    change); the first salary is not a revision (422); another company's is 404.
D11 Bonus letter: from a bonus line; an employee sees only bonuses paid with an
    approved run; HR sees all; not a bonus or not theirs is 404.
D12 The final settlement statement draws the settlement's own figures (HR only).
D13 The employee portal shows the banner until its last day, the contact and the
    letters on offer.
D14 Every new limited route answers 429 past its limit.
D15 (15 Dec) Seven payslip layouts, as many as a Zoho-class product: standard, elegant,
    professional, simple, mini, lite and spreadsheet; each can be the default and drawn.
D16 (15 Dec) A letter can be switched off ("enable now" in Zoho): switched off, HR cannot
    issue it and employees cannot download it (409), and the portal stops offering it;
    switched on again, both work. Letters start switched on.
D17 (15 Dec) The template page switches a letter on or off by itself: the kind shows
    `enabled`, the switch is HR-level configure only, audited, payslips cannot be
    switched off (404), and another company's switch never changes ours.
"""

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.document_layouts import (
    DOCUMENT_KINDS,
    default_options,
    sample_letter_values,
    unknown_letter_fields,
)
from app.core.rate_limit import limiter
from app.core.template_catalogue import render_text
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.payroll.models import DocumentTemplate
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (  # noqa: F401
    RUNS,
    _fill,
    _filled_world,
    _make_run,
    _month_back,
    _seed_statutory,
    world,
)

TPL = "/api/v1/payroll/document-templates"
LET = "/api/v1/payroll/letters"
SETTINGS = "/api/v1/companies/me/settings"
CERT = "/api/v1/payroll/salary-certificate"
PAYSLIPS = "/api/v1/payroll/payslips"
ADJ = "/api/v1/payroll/adjustments"


# --- helpers ---------------------------------------------------------------------------


class _Capture:
    """Stands in for the PDF drawing functions and keeps what they were asked to draw."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def payslip(self, doc, layout, options, logo):  # type: ignore[no-untyped-def]
        self.calls.append({"doc": doc, "layout": layout, "options": dict(options), "logo": logo})
        return b"%PDF-captured"

    def letter(self, doc, layout, options, logo):  # type: ignore[no-untyped-def]
        return self.payslip(doc, layout, options, logo)

    @property
    def last(self) -> dict[str, Any]:
        assert self.calls, "nothing was drawn"
        return self.calls[-1]


@pytest.fixture
def capture(monkeypatch) -> _Capture:
    cap = _Capture()
    monkeypatch.setattr("app.modules.payroll.document_render.render_payslip", cap.payslip)
    monkeypatch.setattr("app.modules.payroll.document_render.render_letter", cap.letter)
    return cap


def _audits(db: Session, ctx: TenantContext, action: str) -> list[AuditLog]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.company_id == ctx.company_id, AuditLog.action == action)
        )
    )


def _rows(db: Session, ctx: TenantContext) -> list[DocumentTemplate]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.expire_all()
    return list(
        db.scalars(select(DocumentTemplate).where(DocumentTemplate.company_id == ctx.company_id))
    )


def _kind(client: TestClient, headers: dict[str, str], kind: str) -> dict[str, Any]:
    resp = client.get(f"{TPL}/{kind}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _layout(body: dict[str, Any], layout: str) -> dict[str, Any]:
    return next(entry for entry in body["layouts"] if entry["layout"] == layout)


def _set_setting(client: TestClient, headers: dict[str, str], key: str, value: Any) -> None:
    resp = client.put(SETTINGS, headers=headers, json={"values": {key: value}})
    assert resp.status_code == 200, resp.text


def _released(client: TestClient, w: dict[str, Any], year: int, month: int) -> dict:
    run = _make_run(client, w["hr1"], year, month)
    resp = client.post(f"{RUNS}/{run['id']}/approve", headers=w["hr2"])
    assert resp.status_code == 200, resp.text
    return run


def _my_payslip_id(client: TestClient, w: dict[str, Any], year: int, month: int) -> str:
    resp = client.get(f"{PAYSLIPS}/me", headers=w["emp"]["h"])
    assert resp.status_code == 200, resp.text
    items = [i for i in resp.json()["items"] if (i["year"], i["month"]) == (year, month)]
    assert items, resp.json()
    return items[0]["id"]


def _detail(doc: Any) -> dict[str, str]:
    return dict(doc.details)


def _as_issued_before_the_freeze(db: Session, ctx: TenantContext, item_id: str) -> None:
    """Package 19 froze a payslip's template at issue, so a template change no longer
    reaches an issued payslip (tests/rules/test_19_payslip_templates.py). A payslip
    issued before package 19 has no frozen record and follows the company's template
    today; the D8 tests use one of those to see each option's effect."""
    from app.modules.payroll.models import PayrollItem

    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    item = db.get(PayrollItem, uuid.UUID(item_id))
    assert item is not None and item.issued_template is not None
    item.issued_template = None
    db.commit()


# --- D1 --------------------------------------------------------------------------------


@pytest.mark.parametrize("key", sorted(DOCUMENT_KINDS))
def test_D1_the_catalogue_is_sound(key: str) -> None:
    spec = DOCUMENT_KINDS[key]
    assert spec.layouts, f"D1: {key} has no layout"
    if spec.group != "letter":
        return
    opts = default_options(spec)
    texts = (opts["title"], opts["intro_text"], opts["closing_text"])
    assert unknown_letter_fields(spec, *texts) == [], f"D1: {key} names a foreign field"
    for text in texts:
        rendered = render_text(text, sample_letter_values(spec))
        assert "{{" not in rendered and "}}" not in rendered, f"D1: {key} left a field"


# --- D2 --------------------------------------------------------------------------------


def test_D2_an_untouched_company_gets_the_catalogue(client, company_a: TenantContext) -> None:
    resp = client.get(TPL, headers=company_a.hr_headers)
    assert resp.status_code == 200, resp.text
    kinds = {k["kind"]: k for k in resp.json()}
    assert set(kinds) == set(DOCUMENT_KINDS), "D2: every kind is listed"
    for key, body in kinds.items():
        spec = DOCUMENT_KINDS[key]
        assert body["default_layout"] == spec.default_layout, f"D2: {key} default layout"
        for layout in body["layouts"]:
            assert layout["is_custom"] is False, f"D2: {key}/{layout['layout']} is not custom"
            assert layout["options"] == default_options(spec), f"D2: {key} default options"
        assert [lay["is_default"] for lay in body["layouts"]].count(True) == 1
    assert kinds["salary_certificate"]["employee_download"] is True, (
        "D2: employees may download the salary certificate by default (today's behaviour)"
    )
    assert kinds["revision_letter"]["employee_download"] is False
    assert kinds["payslip"]["employee_download"] is None


def test_D2_a_real_payslip_draws_with_the_defaults(client, db, world, capture) -> None:
    _filled_world(db, world)
    _released(client, world, world["year"], world["month"])
    item_id = _my_payslip_id(client, world, world["year"], world["month"])
    resp = client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=world["emp"]["h"])
    assert resp.status_code == 200, resp.text
    assert resp.content == b"%PDF-captured"
    assert capture.last["layout"] == "standard", "D2: the catalogue's first layout"
    assert capture.last["options"] == default_options(DOCUMENT_KINDS["payslip"])


# --- D3 --------------------------------------------------------------------------------


def test_D3_saving_stores_only_the_given_options_and_is_audited(client, db, company_a) -> None:
    resp = client.put(
        f"{TPL}/payslip/professional",
        headers=company_a.hr_headers,
        json={"accent_color": "#0F766E", "show_ytd": False, "footer_text": "  Ask payroll  "},
    )
    assert resp.status_code == 200, resp.text
    layout = _layout(resp.json(), "professional")
    assert layout["is_custom"] is True
    assert layout["options"]["accent_color"] == "#0f766e", "D3: colour stored lower-case"
    assert layout["options"]["show_ytd"] is False
    assert layout["options"]["footer_text"] == "Ask payroll", "D3: text is trimmed"
    assert layout["options"]["show_logo"] is True, "D3: untouched options keep the default"
    rows = _rows(db, company_a)
    assert len(rows) == 1 and rows[0].options == {
        "accent_color": "#0f766e",
        "show_ytd": False,
        "footer_text": "Ask payroll",
    }, "D3: a row holds only what was changed, never a copy of the defaults"
    audits = _audits(db, company_a, "DOCUMENT_TEMPLATE_SAVED")
    assert len(audits) == 1 and audits[0].details["kind"] == "payslip"
    assert _layout(_kind(client, company_a.hr_headers, "payslip"), "standard")["is_default"]


@pytest.mark.parametrize(
    "kind,layout,body,code",
    [
        ("salary_certificate", "standard", {"show_ytd": True}, 422),
        ("payslip", "standard", {"title": "Hello"}, 422),
        ("revision_letter", "standard", {"intro_text": "Hi {{ employee.salary }}"}, 422),
        ("bonus_letter", "standard", {"closing_text": "{{ salary.annual_ctc }}"}, 422),
        ("payslip", "standard", {"accent_color": "red"}, 422),
        ("payslip", "standard", {"logo_size": 500}, 422),
        ("payslip", "standard", {"signature_image": "data:image/svg+xml;base64,PHN2Zz4="}, 422),
        ("payslip", "standard", {"show_logo": None}, 422),
        ("payslip", "standard", {"surprise": True}, 422),
        ("revision_letter", "standard", {"title": "   "}, 422),
        ("nope", "standard", {"show_logo": True}, 404),
        ("payslip", "fancy", {"show_logo": True}, 404),
    ],
)
def test_D3_bad_input_is_refused_and_nothing_is_saved(
    client, db, company_a, kind, layout, body, code
) -> None:
    resp = client.put(f"{TPL}/{kind}/{layout}", headers=company_a.hr_headers, json=body)
    assert resp.status_code == code, resp.text
    assert _rows(db, company_a) == [], "D3: a refused save stores nothing"
    assert _audits(db, company_a, "DOCUMENT_TEMPLATE_SAVED") == []


def test_D3_letter_wording_with_its_own_fields_is_saved(client, company_a) -> None:
    intro = "Dear {{ employee.full_name }}, from {{ salary.effective_from }}."
    resp = client.put(
        f"{TPL}/revision_letter/modern",
        headers=company_a.hr_headers,
        json={"title": "Pay revision", "intro_text": intro, "signer_name": "Priya"},
    )
    assert resp.status_code == 200, resp.text
    opts = _layout(resp.json(), "modern")["options"]
    assert (opts["title"], opts["intro_text"], opts["signer_name"]) == (
        "Pay revision",
        intro,
        "Priya",
    )


# --- D4 --------------------------------------------------------------------------------


def test_D4_exactly_one_default_and_it_moves(client, db, company_a) -> None:
    h = company_a.hr_headers
    for layout in ("professional", "simple", "professional"):
        resp = client.post(f"{TPL}/payslip/{layout}/default", headers=h)
        assert resp.status_code == 200, resp.text
        flags = {lay["layout"]: lay["is_default"] for lay in resp.json()["layouts"]}
        assert flags == {
            key: key == layout
            for key in (
                "standard",
                "elegant",
                "mini",
                "lite",
                "spreadsheet",
                "professional",
                "simple",
            )
        }, f"D4: after choosing {layout}: {flags}"
    defaults = [r for r in _rows(db, company_a) if r.is_default and r.kind == "payslip"]
    assert len(defaults) == 1 and defaults[0].layout == "professional"
    assert len(_audits(db, company_a, "DOCUMENT_TEMPLATE_DEFAULT_SET")) == 3


def test_D4_the_payslip_download_uses_the_default_layout_and_options(
    client, db, world, capture
) -> None:
    h = world["hr1"]
    assert (
        client.put(
            f"{TPL}/payslip/simple", headers=h, json={"footer_text": "Questions? Ask HR."}
        ).status_code
        == 200
    )
    assert client.post(f"{TPL}/payslip/simple/default", headers=h).status_code == 200
    _filled_world(db, world)
    _released(client, world, world["year"], world["month"])
    item_id = _my_payslip_id(client, world, world["year"], world["month"])
    resp = client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=world["emp"]["h"])
    assert resp.status_code == 200, resp.text
    assert capture.last["layout"] == "simple"
    assert capture.last["options"]["footer_text"] == "Questions? Ask HR."


# --- D5 --------------------------------------------------------------------------------


def test_D5_reset_restores_the_options_and_keeps_the_default(client, db, company_a) -> None:
    h = company_a.hr_headers
    client.put(f"{TPL}/salary_certificate/modern", headers=h, json={"title": "Pay cert"})
    client.post(f"{TPL}/salary_certificate/modern/default", headers=h)
    resp = client.delete(f"{TPL}/salary_certificate/modern", headers=h)
    assert resp.status_code == 200, resp.text
    modern = _layout(resp.json(), "modern")
    assert modern["is_default"] is True, "D5: still the default"
    assert modern["is_custom"] is False
    assert modern["options"] == default_options(DOCUMENT_KINDS["salary_certificate"])
    assert len(_audits(db, company_a, "DOCUMENT_TEMPLATE_RESET")) == 1
    # A layout that is not the default leaves no row behind.
    client.put(f"{TPL}/salary_certificate/standard", headers=h, json={"title": "X"})
    client.delete(f"{TPL}/salary_certificate/standard", headers=h)
    assert {r.layout for r in _rows(db, company_a)} == {"modern"}


# --- D6 --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind,layout",
    [(k, lay.key) for k, spec in DOCUMENT_KINDS.items() for lay in spec.layouts],
)
def test_D6_every_layout_previews_as_a_real_pdf(client, db, company_a, kind, layout) -> None:
    resp = client.post(
        f"{TPL}/{kind}/{layout}/preview",
        headers=company_a.hr_headers,
        json={"accent_color": "#7c3aed", "footer_text": "R&D <team>", "show_signature": True},
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content.startswith(b"%PDF-"), "D6: a real PDF"
    assert resp.headers["cache-control"] == "private, no-store"
    assert _rows(db, company_a) == [], "D6: a preview saves nothing"


def test_D6_preview_uses_the_unsaved_options(client, company_a, capture) -> None:
    resp = client.post(
        f"{TPL}/bonus_letter/standard/preview",
        headers=company_a.hr_headers,
        json={"title": "Thank you, {{ employee.full_name }}", "show_logo": False},
    )
    assert resp.status_code == 200, resp.text
    doc = capture.last["doc"]
    assert doc.title == "Thank you, Asha Rao", "D6: unsaved wording, sample values"
    assert capture.last["options"]["show_logo"] is False
    bad = client.post(
        f"{TPL}/bonus_letter/standard/preview",
        headers=company_a.hr_headers,
        json={"title": "{{ secret.value }}"},
    )
    assert bad.status_code == 422, "D6: the preview checks merge fields too"


# --- D7 --------------------------------------------------------------------------------


def test_D7_templates_are_hr_level_only(client, world) -> None:
    for who in ("emp", "manager"):
        h = world[who]["h"]
        codes = [
            client.get(TPL, headers=h).status_code,
            client.put(f"{TPL}/payslip/standard", headers=h, json={}).status_code,
            client.post(f"{TPL}/payslip/simple/default", headers=h).status_code,
            client.delete(f"{TPL}/payslip/standard", headers=h).status_code,
            client.post(f"{TPL}/payslip/standard/preview", headers=h, json={}).status_code,
        ]
        assert codes == [403] * 5, f"D7: {who} must get 403 everywhere: {codes}"
    assert client.get(TPL, headers=world["owner"]).status_code == 200


def test_D7_one_company_never_sees_anothers_templates(
    client, db, company_a: TenantContext, company_b: TenantContext
) -> None:
    client.put(f"{TPL}/payslip/standard", headers=company_a.hr_headers, json={"show_ytd": False})
    client.post(f"{TPL}/payslip/simple/default", headers=company_a.hr_headers)
    theirs = _kind(client, company_b.hr_headers, "payslip")
    assert theirs["default_layout"] == "standard"
    assert _layout(theirs, "standard")["options"]["show_ytd"] is True
    # And at the database: company B's session cannot read A's rows (RLS).
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.expire_all()
    assert list(db.scalars(select(DocumentTemplate))) == []


# --- D8 --------------------------------------------------------------------------------


def test_D8_tax_number_and_bank_are_masked_and_only_shown_when_enabled(
    client, db, world, capture
) -> None:
    from app.modules.hr.models import Employee

    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    emp = db.get(Employee, uuid.UUID(world["emp"]["id"]))
    assert emp is not None
    emp.tax_id_last3 = "34F"
    db.commit()
    resp = client.put(
        "/api/v1/payroll/bank-account/me",
        headers=world["emp"]["h"],
        json={
            "account_holder": "Asha",
            "bank_name": "Example Bank",
            "account_number": "123456789012",
            "ifsc_code": "EXMP0001234",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    _filled_world(db, world)
    _released(client, world, world["year"], world["month"])
    item_id = _my_payslip_id(client, world, world["year"], world["month"])

    client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=world["emp"]["h"])
    details = _detail(capture.last["doc"])
    assert "PAN" not in details, "D8: the tax number is off by default"
    assert details["Bank Account"].endswith("9012") and "123456789012" not in str(details)

    _as_issued_before_the_freeze(db, world["ctx"], item_id)
    client.put(
        f"{TPL}/payslip/standard",
        headers=world["hr1"],
        json={"show_tax_id": True, "show_bank_account": False, "show_department": False},
    )
    client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=world["emp"]["h"])
    details = _detail(capture.last["doc"])
    assert details["PAN"] == "•••••••34F", "D8: masked to the last three characters"
    assert "Bank Account" not in details and "Department" not in details


def test_D8_ytd_sums_this_fiscal_years_approved_runs(client, db, world, capture) -> None:
    (y1, m1), (y2, m2) = _month_back(2), _month_back(1)
    for who in ("emp", "manager"):
        _fill(db, world["ctx"], world[who]["id"], y1, m1)
        _fill(db, world["ctx"], world[who]["id"], y2, m2)
    _released(client, world, y1, m1)
    _released(client, world, y2, m2)
    first = client.get(f"{PAYSLIPS}/me", headers=world["emp"]["h"]).json()["items"]
    by_month = {(i["year"], i["month"]): i for i in first}
    item = by_month[(y2, m2)]
    earlier = by_month[(y1, m1)]
    client.get(f"{PAYSLIPS}/me/{item['id']}/pdf", headers=world["emp"]["h"])
    doc = capture.last["doc"]
    from app.core.payroll_packs import fiscal_year_start_year

    same_year = fiscal_year_start_year(4, y1, m1) == fiscal_year_start_year(4, y2, m2)
    expected_gross = Decimal(item["gross_salary"]) + (
        Decimal(earlier["gross_salary"]) if same_year else Decimal("0")
    )
    assert doc.gross_ytd == f"₹{expected_gross:,.2f}", (
        f"D8: YTD gross {doc.gross_ytd} must be {expected_gross} (same FY: {same_year})"
    )
    basic_now = next(e for e in item["earnings_json"] if e["code"] == "BASIC")
    basic_before = next(e for e in earlier["earnings_json"] if e["code"] == "BASIC")
    want = Decimal(basic_now["amount"]) + (
        Decimal(basic_before["amount"]) if same_year else Decimal("0")
    )
    line = next(line for line in doc.earnings if line.name == basic_now["name"])
    assert line.ytd == f"₹{want:,.2f}", f"D8: per-line YTD {line.ytd} must be {want}"

    _as_issued_before_the_freeze(db, world["ctx"], item["id"])
    client.put(f"{TPL}/payslip/standard", headers=world["hr1"], json={"show_ytd": False})
    client.get(f"{PAYSLIPS}/me/{item['id']}/pdf", headers=world["emp"]["h"])
    assert capture.last["doc"].gross_ytd is None, "D8: YTD off means no YTD figures"


# --- D9 --------------------------------------------------------------------------------


def test_D9_employees_download_only_the_letters_the_company_allows(client, world, capture) -> None:
    emp = world["emp"]
    assert client.get(f"{CERT}/me/pdf", headers=emp["h"]).status_code == 200
    _set_setting(client, world["hr1"], "payroll.portal_documents", [])
    assert client.get(f"{CERT}/me/pdf", headers=emp["h"]).status_code == 403
    assert client.get(f"{CERT}/me", headers=emp["h"]).status_code == 200, (
        "D9: an employee always sees their own salary break-up; only the PDF is gated"
    )
    assert client.get(f"{LET}/me/revisions", headers=emp["h"]).status_code == 403
    assert client.get(f"{LET}/me/bonuses", headers=emp["h"]).status_code == 403
    hr = client.get(f"{CERT}/{emp['id']}/pdf", headers=world["hr1"])
    assert hr.status_code == 200, "D9: HR can always download"
    assert capture.last["doc"].title == "Salary Certificate"


# --- D10 -------------------------------------------------------------------------------


def _revise(client: TestClient, w: dict[str, Any], ctc: str) -> str:
    effective = (utcnow().date() - timedelta(days=20)).isoformat()
    resp = client.post(
        f"/api/v1/payroll/employees/{w['emp']['id']}/assign",
        json={
            "structure_id": w["structure_id"],
            "ctc": ctc,
            "effective_from": effective,
            "revision_reason": "annual raise",
        },
        headers=w["hr1"],
    )
    assert resp.status_code == 201, resp.text
    return effective


def test_D10_the_revision_letter_carries_the_revisions_own_figures(
    client, db, world, company_b, capture
) -> None:
    effective = _revise(client, world, "720000.00")
    resp = client.get(f"{LET}/employees/{world['emp']['id']}/revisions", headers=world["hr1"])
    assert resp.status_code == 200, resp.text
    revisions = resp.json()
    assert len(revisions) == 1, revisions
    rev = revisions[0]
    assert (Decimal(rev["ctc"]), Decimal(rev["previous_ctc"]), rev["effective_from"]) == (
        Decimal("720000.00"),
        Decimal("600000.00"),
        effective,
    )
    pdf = client.get(
        f"{LET}/employees/{world['emp']['id']}/revisions/{rev['id']}/pdf", headers=world["hr1"]
    )
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-disposition"].startswith("attachment;")
    doc = capture.last["doc"]
    assert "₹7,20,000.00" in doc.intro or "₹720,000.00" in doc.intro, doc.intro
    assert doc.total is not None
    annual = Decimal(doc.total.annual.replace("₹", "").replace(",", ""))
    assert annual == Decimal("720000.00"), f"D10: the break-up adds up to the new CTC: {annual}"

    # Change in percent uses the previous CTC.
    client.put(
        f"{TPL}/revision_letter/standard",
        headers=world["hr1"],
        json={"closing_text": "Up {{ salary.change_percent }} from {{ salary.previous_ctc }}."},
    )
    client.get(
        f"{LET}/employees/{world['emp']['id']}/revisions/{rev['id']}/pdf", headers=world["hr1"]
    )
    assert capture.last["doc"].closing.startswith("Up 20.00% from ₹"), capture.last["doc"].closing

    # The employee: refused until allowed, then their own letter.
    me = client.get(f"{LET}/me/revisions/{rev['id']}/pdf", headers=world["emp"]["h"])
    assert me.status_code == 403
    _set_setting(
        client, world["hr1"], "payroll.portal_documents", ["salary_certificate", "revision_letter"]
    )
    assert client.get(f"{LET}/me/revisions", headers=world["emp"]["h"]).json()[0]["id"] == rev["id"]
    me = client.get(f"{LET}/me/revisions/{rev['id']}/pdf", headers=world["emp"]["h"])
    assert me.status_code == 200, me.text
    other = client.get(f"{LET}/me/revisions/{rev['id']}/pdf", headers=world["manager"]["h"])
    assert other.status_code == 404, "D10: someone else's revision is not found"

    # The first salary is not a revision; another company's is 404.
    from app.modules.payroll.models import EmployeeSalary

    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    first = db.scalars(
        select(EmployeeSalary)
        .where(EmployeeSalary.employee_id == uuid.UUID(world["emp"]["id"]))
        .order_by(EmployeeSalary.effective_from)
    ).first()
    assert first is not None
    resp = client.get(
        f"{LET}/employees/{world['emp']['id']}/revisions/{first.id}/pdf", headers=world["hr1"]
    )
    assert resp.status_code == 422, resp.text
    resp = client.get(
        f"{LET}/employees/{world['emp']['id']}/revisions/{rev['id']}/pdf",
        headers=company_b.hr_headers,
    )
    assert resp.status_code == 404


# --- D11 -------------------------------------------------------------------------------


def test_D11_bonus_letters(client, db, world, capture) -> None:
    _filled_world(db, world)
    resp = client.post(
        ADJ,
        headers=world["hr1"],
        json={
            "employee_id": world["emp"]["id"],
            "year": world["year"],
            "month": world["month"],
            "kind": "earning",
            "category": "bonus",
            "label": "Diwali bonus",
            "amount": "15000.00",
        },
    )
    assert resp.status_code == 201, resp.text
    bonus_id = resp.json()["id"]
    _set_setting(
        client, world["hr1"], "payroll.portal_documents", ["salary_certificate", "bonus_letter"]
    )
    mine = client.get(f"{LET}/me/bonuses", headers=world["emp"]["h"])
    assert mine.status_code == 200 and mine.json() == [], "D11: not paid yet, not shown"
    assert (
        client.get(f"{LET}/me/bonuses/{bonus_id}/pdf", headers=world["emp"]["h"]).status_code == 404
    )
    hr = client.get(f"{LET}/employees/{world['emp']['id']}/bonuses", headers=world["hr1"])
    assert [b["id"] for b in hr.json()] == [bonus_id], "D11: HR sees every bonus"

    _released(client, world, world["year"], world["month"])
    mine = client.get(f"{LET}/me/bonuses", headers=world["emp"]["h"]).json()
    assert [b["id"] for b in mine] == [bonus_id]
    pdf = client.get(f"{LET}/me/bonuses/{bonus_id}/pdf", headers=world["emp"]["h"])
    assert pdf.status_code == 200, pdf.text
    facts = dict(capture.last["doc"].facts)
    assert facts["Bonus"] == "Diwali bonus"
    assert facts["Amount"] == "₹15,000.00"
    other = client.get(f"{LET}/me/bonuses/{bonus_id}/pdf", headers=world["manager"]["h"])
    assert other.status_code == 404, "D11: someone else's bonus is not found"
    random = client.get(
        f"{LET}/employees/{world['emp']['id']}/bonuses/{uuid.uuid4()}/pdf", headers=world["hr1"]
    )
    assert random.status_code == 404


# --- D12 -------------------------------------------------------------------------------


def test_D12_the_final_settlement_statement(client, world, capture) -> None:
    today = utcnow().date()
    emp = world["emp"]
    resp = client.post(
        f"/api/v1/employees/{emp['id']}/resignation",
        headers=emp["h"],
        json={
            "resignation_date": str(today),
            "last_working_date": str(today + timedelta(days=30)),
            "reason": "Moving city",
        },
    )
    assert resp.status_code == 200, resp.text
    resp = client.put(
        f"/api/v1/employees/{emp['id']}/resignation/approve",
        headers=world["hr1"],
        json={"approved": True},
    )
    assert resp.status_code == 200, resp.text
    fnf = client.get(f"/api/v1/employees/{emp['id']}/fnf", headers=world["hr1"]).json()
    pdf = client.get(f"{LET}/employees/{emp['id']}/final-settlement/pdf", headers=world["hr1"])
    assert pdf.status_code == 200, pdf.text
    doc = capture.last["doc"]
    assert doc.title == "Full and final settlement statement"
    assert doc.net_pay == f"₹{Decimal(str(fnf['total_settlement_amount'])):,.2f}"
    assert "Last Working Day" in _detail(doc)
    refused = client.get(f"{LET}/employees/{emp['id']}/final-settlement/pdf", headers=emp["h"])
    assert refused.status_code == 403


# --- D13 -------------------------------------------------------------------------------


def test_D13_the_employee_portal(client, world) -> None:
    h = world["hr1"]
    _set_setting(client, h, "payroll.portal_banner_message", "Submit proofs by 15 Jan")
    _set_setting(client, h, "payroll.portal_contact_name", "Payroll desk")
    _set_setting(client, h, "payroll.portal_contact_email", "payroll@example.com")
    body = client.get(f"{LET}/portal", headers=world["emp"]["h"]).json()
    assert body == {
        "banner_message": "Submit proofs by 15 Jan",
        "contact_name": "Payroll desk",
        "contact_email": "payroll@example.com",
        "documents": ["salary_certificate"],
    }
    tomorrow = (utcnow().date() + timedelta(days=2)).isoformat()
    _set_setting(client, h, "payroll.portal_banner_until", tomorrow)
    assert client.get(f"{LET}/portal", headers=world["emp"]["h"]).json()["banner_message"]
    past = (utcnow().date() - timedelta(days=2)).isoformat()
    _set_setting(client, h, "payroll.portal_banner_until", past)
    assert client.get(f"{LET}/portal", headers=world["emp"]["h"]).json()["banner_message"] is None
    bad = client.put(
        SETTINGS, headers=h, json={"values": {"payroll.portal_banner_until": "2027-02-31"}}
    )
    assert bad.status_code == 422
    bad = client.put(
        SETTINGS, headers=h, json={"values": {"payroll.portal_contact_email": "not-an-email"}}
    )
    assert bad.status_code == 422


# --- D15 / D16 -------------------------------------------------------------------------


def test_D15_seven_payslip_layouts_each_can_be_the_default(client, company_a) -> None:
    body = client.get(f"{TPL}/payslip", headers=company_a.hr_headers).json()
    keys = [lay["layout"] for lay in body["layouts"]]
    assert keys == [
        "standard",
        "elegant",
        "mini",
        "lite",
        "spreadsheet",
        "professional",
        "simple",
    ], keys
    for key in ("elegant", "mini", "lite", "spreadsheet"):
        resp = client.post(f"{TPL}/payslip/{key}/default", headers=company_a.hr_headers)
        assert resp.status_code == 200, resp.text


def test_D16_a_switched_off_letter_is_refused_until_enabled(client, world, capture) -> None:
    emp = world["emp"]
    hr = world["hr1"]
    assert client.get(f"{CERT}/me/pdf", headers=emp["h"]).status_code == 200
    _set_setting(client, hr, "payroll.enabled_letters", ["bonus_letter"])
    assert client.get(f"{CERT}/me/pdf", headers=emp["h"]).status_code == 409
    assert client.get(f"{CERT}/{emp['id']}/pdf", headers=hr).status_code == 409, (
        "D16: HR cannot issue a switched-off letter either"
    )
    portal = client.get(f"{LET}/portal", headers=emp["h"]).json()
    assert "salary_certificate" not in portal["documents"]
    _set_setting(client, hr, "payroll.enabled_letters", ["salary_certificate", "bonus_letter"])
    assert client.get(f"{CERT}/me/pdf", headers=emp["h"]).status_code == 200
    assert "salary_certificate" in client.get(f"{LET}/portal", headers=emp["h"]).json()["documents"]


def test_D17_the_template_page_switches_a_letter_on_and_off(
    client, world, capture, db, company_b: TenantContext
) -> None:
    emp = world["emp"]
    hr = world["hr1"]
    assert _kind(client, hr, "salary_certificate")["enabled"] is True
    assert _kind(client, hr, "payslip")["enabled"] is None

    resp = client.post(
        f"{TPL}/salary_certificate/enabled", headers=emp["h"], json={"enabled": False}
    )
    assert resp.status_code == 403, "D17: an employee cannot switch letters"

    resp = client.post(f"{TPL}/salary_certificate/enabled", headers=hr, json={"enabled": False})
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is False
    assert client.get(f"{CERT}/me/pdf", headers=emp["h"]).status_code == 409
    assert _kind(client, hr, "bonus_letter")["enabled"] is True, "D17: other letters untouched"
    assert len(_audits(db, world["ctx"], "DOCUMENT_TEMPLATE_DISABLED")) == 1

    again = client.post(f"{TPL}/salary_certificate/enabled", headers=hr, json={"enabled": True})
    assert again.status_code == 200 and again.json()["enabled"] is True
    assert client.get(f"{CERT}/me/pdf", headers=emp["h"]).status_code == 200
    assert len(_audits(db, world["ctx"], "DOCUMENT_TEMPLATE_ENABLED")) == 1

    assert (
        client.post(f"{TPL}/payslip/enabled", headers=hr, json={"enabled": False}).status_code
        == 404
    ), "D17: payslips are always on"
    assert (
        client.post(f"{TPL}/salary_certificate/enabled", headers=hr, json={"on": 1}).status_code
        == 422
    )

    other = company_b.hr_headers
    resp = client.post(f"{TPL}/salary_certificate/enabled", headers=other, json={"enabled": False})
    assert resp.status_code == 200
    assert _kind(client, hr, "salary_certificate")["enabled"] is True, (
        "D17: another company's switch never reaches ours"
    )


# --- D14 -------------------------------------------------------------------------------

_LIMITED = [
    ("GET", TPL, 60, "hr"),
    ("GET", f"{TPL}/payslip", 60, "hr"),
    ("PUT", f"{TPL}/nope/standard", 30, "hr"),
    ("POST", f"{TPL}/nope/standard/default", 30, "hr"),
    ("POST", f"{TPL}/nope/enabled", 30, "hr"),
    ("DELETE", f"{TPL}/nope/standard", 30, "hr"),
    ("POST", f"{TPL}/nope/standard/preview", 60, "hr"),
    ("GET", f"{LET}/portal", 60, "emp"),
    ("GET", f"{LET}/me/revisions", 60, "emp"),
    ("GET", f"{LET}/me/revisions/{{id}}/pdf", 30, "emp"),
    ("GET", f"{LET}/me/bonuses", 60, "emp"),
    ("GET", f"{LET}/me/bonuses/{{id}}/pdf", 30, "emp"),
    ("GET", f"{LET}/employees/{{id}}/revisions", 60, "hr"),
    ("GET", f"{LET}/employees/{{id}}/revisions/{{id}}/pdf", 30, "hr"),
    ("GET", f"{LET}/employees/{{id}}/bonuses", 60, "hr"),
    ("GET", f"{LET}/employees/{{id}}/bonuses/{{id}}/pdf", 30, "hr"),
    ("GET", f"{LET}/employees/{{id}}/final-settlement/pdf", 30, "hr"),
]


@pytest.mark.parametrize("method,path,limit,who", _LIMITED)
def test_D14_every_new_route_is_rate_limited(
    client, world, limits_on, method, path, limit, who
) -> None:
    headers = world["hr1"] if who == "hr" else world["emp"]["h"]
    url = path.replace("{id}", str(uuid.uuid4()))
    kwargs: dict[str, Any] = {"headers": headers}
    if method in ("PUT", "POST"):
        kwargs["json"] = {"enabled": True} if url.endswith("/enabled") else {}
    limiter.reset()
    codes = [client.request(method, url, **kwargs).status_code for _ in range(limit + 1)]
    assert 429 not in codes[:limit], f"D14: {method} {path} limited too early: {codes}"
    assert codes[limit] == 429, f"D14: {method} {path} must answer 429 after {limit}"
