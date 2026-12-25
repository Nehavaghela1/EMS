# ruff: noqa: F811
"""Package 19 Part B: the payslip and letter template screen (S53 to S57).

The freeze at issue (S58, T1 and T2) is in tests/rules/test_19_template_freeze.py.

T3  Every payslip template option is a catalogue setting, with the same default (point 8).
T4  A template's value for an option is checked by that option's setting.
T5  The company's setting is every template's starting point; a template's own value wins.
T6  A template is assigned to an employment type through the package 11 override engine.
T7  Names and versions: a save is a new version.
T8  The live preview's figures all come from the backend (Rule 13), HR level only.
T9  A component left off is not printed; the totals stay the run's own.
T10 The new route has a rate limit.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.document_layouts import (
    COMMON_OPTIONS,
    DOCUMENT_KINDS,
    NON_SETTING_OPTIONS,
    PAYSLIP_OPTIONS,
    default_options,
)
from app.core.settings_catalogue import PAYSLIP_TEMPLATE_PREFIX, SETTINGS, parse_value
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (  # noqa: F401
    _fill,
    _filled_world,
    _make_run,
    _month_back,
    _seed_statutory,
    world,
)
from tests.rules.test_43_payroll_documents import (  # noqa: F401
    PAYSLIPS,
    TPL,
    _my_payslip_id,
    _released,
    capture,
)


def _download(client, w: dict[str, Any], item_id: str, cap) -> dict[str, Any]:
    resp = client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=w["emp"]["h"])
    assert resp.status_code == 200, resp.text
    return cap.last


def _issued(client, db, w: dict[str, Any]) -> str:
    _filled_world(db, w)
    _released(client, w, w["year"], w["month"])
    return _my_payslip_id(client, w, w["year"], w["month"])


# --- T3 --------------------------------------------------------------------------------

_PAYSLIP_OPTION_KEYS = sorted(set(COMMON_OPTIONS) | set(PAYSLIP_OPTIONS))


@pytest.mark.parametrize("option", _PAYSLIP_OPTION_KEYS)
def test_T3_every_payslip_option_is_a_catalogue_setting(option: str) -> None:
    if option in NON_SETTING_OPTIONS:
        assert PAYSLIP_TEMPLATE_PREFIX + option not in SETTINGS
        return
    spec = SETTINGS.get(PAYSLIP_TEMPLATE_PREFIX + option)
    assert spec is not None, f"T3: {option} is not declared in the settings catalogue"
    assert (spec.box, spec.page) == ("payroll_documents", "payslip_templates")
    default = default_options(DOCUMENT_KINDS["payslip"])[option]
    assert parse_value(spec, str(default) if spec.type.value == "decimal" else default) == (
        spec.default
    ), f"T3: {option}'s setting default differs from the template default"


def test_T3_no_template_option_is_a_column() -> None:
    from app.modules.payroll.models import DocumentTemplate

    columns = set(DocumentTemplate.__table__.columns.keys())
    assert not columns & set(_PAYSLIP_OPTION_KEYS), "T3: an option became a table column"


# --- T4 --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"font_size": "20"},
        {"font_size": "6.9"},
        {"block_order": "header,nonsense"},
        {"block_order": "header;details"},
        {"blocks": ["header", "watermark"]},
        {"hidden_components": "SPL;LTA"},
        {"logo_size": 10},
    ],
)
def test_T4_a_template_value_is_checked_by_its_setting(client, company_a, body) -> None:
    resp = client.put(f"{TPL}/payslip/standard", headers=company_a.hr_headers, json=body)
    assert resp.status_code == 422, f"T4: {body} was accepted: {resp.text}"


def test_T4_a_good_value_is_stored_in_its_canonical_form(client, company_a) -> None:
    resp = client.put(
        f"{TPL}/payslip/standard",
        headers=company_a.hr_headers,
        json={
            "font_size": "9.25",
            "blocks": ["footer", "header", "net_pay"],
            "block_order": "net_pay, header",
        },
    )
    assert resp.status_code == 200, resp.text
    options = next(x for x in resp.json()["layouts"] if x["layout"] == "standard")["options"]
    assert options["font_size"] == "9.3", "T4: rounded half up to the setting's one place"
    assert options["blocks"] == ["header", "net_pay", "footer"], "T4: catalogue order"
    assert options["block_order"] == "net_pay, header"


# --- T5 --------------------------------------------------------------------------------


def test_T5_the_company_setting_is_the_base_and_a_template_wins(client, company_a) -> None:
    h = company_a.hr_headers
    resp = client.put(
        "/api/v1/companies/me/settings",
        headers=h,
        json={"values": {"payslip_template.footer_text": "From the company setting."}},
    )
    assert resp.status_code == 200, resp.text
    assert (
        client.put(
            f"{TPL}/payslip/mini", headers=h, json={"footer_text": "Mini's own."}
        ).status_code
        == 200
    )
    body = client.get(f"{TPL}/payslip", headers=h).json()
    footers = {x["layout"]: x["options"]["footer_text"] for x in body["layouts"]}
    assert footers["standard"] == "From the company setting."
    assert footers["mini"] == "Mini's own."
    assert body["default_options"]["footer_text"] == "From the company setting."


# --- T6 --------------------------------------------------------------------------------


def _employment_type(db: Session, ctx: TenantContext, emp_id: str) -> str:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    emp = db.get(Employee, uuid.UUID(emp_id))
    assert emp is not None
    return str(getattr(emp.employment_type, "value", emp.employment_type))


def test_T6_a_template_is_assigned_through_the_override_engine(client, db, world, capture) -> None:
    h = world["hr1"]
    kind = _employment_type(db, world["ctx"], world["emp"]["id"])
    resp = client.post(
        "/api/v1/companies/me/settings/payroll.payslip_template/overrides",
        json={"scope_type": "employment_type", "scope_value": kind, "value": "mini"},
        headers=h,
    )
    assert resp.status_code in (200, 201), resp.text
    # A department is a valid scope; a person is not (the setting narrows its scopes).
    bad = client.post(
        "/api/v1/companies/me/settings/payroll.payslip_template/overrides",
        json={"scope_type": "employee", "scope_value": world["emp"]["id"], "value": "mini"},
        headers=h,
    )
    assert bad.status_code == 422, bad.text
    item_id = _issued(client, db, world)
    assert _download(client, world, item_id, capture)["layout"] == "mini", (
        "T6: the employment type's template was used"
    )


# --- T7 --------------------------------------------------------------------------------


def test_T7_a_save_is_a_new_version(client, company_a) -> None:
    h = company_a.hr_headers
    first = client.put(f"{TPL}/payslip/standard", headers=h, json={"name": "Head office"})
    assert first.status_code == 200, first.text
    second = client.put(f"{TPL}/payslip/standard", headers=h, json={"footer_text": "v2"})
    standard = next(x for x in second.json()["layouts"] if x["layout"] == "standard")
    assert (standard["name"], standard["version"]) == ("Head office", 2)
    renamed = client.put(f"{TPL}/payslip/standard", headers=h, json={"name": ""})
    standard = next(x for x in renamed.json()["layouts"] if x["layout"] == "standard")
    assert (standard["name"], standard["version"]) == ("Standard", 3), "T7: empty name = label"
    # An untouched layout is named by its label.
    elegant = next(x for x in second.json()["layouts"] if x["layout"] == "elegant")
    assert (elegant["name"], elegant["version"]) == ("Elegant", 1)


# --- T8 --------------------------------------------------------------------------------


def test_T8_the_live_preview_data_comes_from_the_backend(client, company_a) -> None:
    h = company_a.hr_headers
    resp = client.post(
        f"{TPL}/payslip/standard/preview-data",
        headers=h,
        json={"block_order": "net_pay,header", "blocks": ["header", "earnings", "net_pay"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["blocks"] == ["net_pay", "header", "earnings"]
    assert body["company_name"] == "Company A"
    assert body["earnings"] and all(line["amount"].startswith("₹") for line in body["earnings"])
    gross = sum(Decimal(line["amount"].lstrip("₹").replace(",", "")) for line in body["earnings"])
    assert body["gross_total"] == f"₹{gross:,.2f}", "T8: the total is summed by the backend"
    net = gross - Decimal(body["deductions_total"].lstrip("₹").replace(",", ""))
    assert body["net_pay"] == f"₹{net:,.2f}"
    # Unsaved: nothing was stored.
    standard = next(
        x
        for x in client.get(f"{TPL}/payslip", headers=h).json()["layouts"]
        if x["layout"] == "standard"
    )
    assert standard["is_custom"] is False


def test_T8_preview_data_is_hr_level_and_payslip_only(client, world) -> None:
    url = f"{TPL}/payslip/standard/preview-data"
    for who in ("emp", "manager"):
        assert client.post(url, headers=world[who]["h"], json={}).status_code == 403
    letter = client.post(
        f"{TPL}/salary_certificate/standard/preview-data", headers=world["hr1"], json={}
    )
    assert letter.status_code == 404
    assert (
        client.post(f"{TPL}/payslip/nope/preview-data", headers=world["hr1"], json={}).status_code
        == 404
    )


# --- T9 --------------------------------------------------------------------------------


def test_T9_a_hidden_component_is_not_printed_and_totals_stay(client, db, world, capture) -> None:
    h = world["hr1"]
    assert (
        client.put(
            f"{TPL}/payslip/standard", headers=h, json={"hidden_components": "basic"}
        ).status_code
        == 200
    )
    item_id = _issued(client, db, world)
    items = client.get(f"{PAYSLIPS}/me", headers=world["emp"]["h"]).json()["items"]
    item = next(i for i in items if i["id"] == item_id)
    basic = next(e for e in item["earnings_json"] if e["code"] == "BASIC")
    doc = _download(client, world, item_id, capture)["doc"]
    assert basic["name"] not in [line.name for line in doc.earnings], "T9: BASIC was printed"
    assert doc.gross_total == f"₹{Decimal(item['gross_salary']):,.2f}", "T9: totals unchanged"


# --- T10 -------------------------------------------------------------------------------


def test_T10_preview_data_is_rate_limited(client, limits_on, company_a) -> None:
    url = f"{TPL}/payslip/standard/preview-data"
    codes = [
        client.post(url, headers=company_a.hr_headers, json={}).status_code for _ in range(122)
    ]
    assert codes.index(429) == 120, codes
