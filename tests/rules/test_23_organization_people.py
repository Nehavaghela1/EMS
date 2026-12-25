"""Package 23, boxes 1 (Organization) and 2 (People): every new setting is read by the
code it names.

O1 Number format: ``group_amount`` writes each format exactly; ``/auth/me`` carries the
   company's choice (or its country's) as ``number_locale``.
O2 Week start and currency display reach the screens through ``/auth/me``.
O3 Org chart: ``org_chart.max_levels`` drops people below the limit; ``node_details``
   blanks what is switched off; levels are counted from the top, loops included.
P1 ``hr.duplicate_check``: block refuses (409, fields named, values never), warn adds and
   audits the fields only, off does nothing; the match fields follow ``duplicate_match_on``.
P2 Code series: a location override of ``hr.employee_code_prefix`` gives people at that
   location their own prefix; the number keeps counting company-wide.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.money_format import format_money, group_amount
from app.modules.hr.service import org_chart_levels
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext

BASE = "/api/v1/companies/me/settings"


def _ok(resp, status: int = 200) -> Any:
    assert resp.status_code == status, resp.text
    return resp.json()


def _set(client: TestClient, h: dict, key: str, value: Any) -> None:
    _ok(client.put(f"{BASE}/{key}", json={"value": value}, headers=h))


def _employee(client: TestClient, h: dict, **extra: Any):
    body = {
        "first_name": extra.pop("first_name", "Ravi"),
        "last_name": extra.pop("last_name", f"K{uuid.uuid4().hex[:5]}"),
        "email": f"p23.{uuid.uuid4().hex[:8]}@example.com",
        "employment_type": "full_time",
        "hire_date": "2026-01-01",
        **extra,
    }
    return client.post("/api/v1/employees", json=body, headers=h)


def _location(client: TestClient, h: dict, code: str) -> str:
    return _ok(
        client.post(
            "/api/v1/companies/locations",
            json={
                "name": f"Site {code}",
                "code": code,
                "country": "IN",
                "state": "GJ",
                "city": "Surat",
            },
            headers=h,
        ),
        201,
    )["id"]


# ------------------------------------------------------------------------------ O1


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("en-IN", "1,23,45,678.90"),
        ("en-US", "12,345,678.90"),
        ("de-DE", "12.345.678,90"),
        ("fr-FR", "12\u202f345\u202f678,90"),
        ("de-CH", "12’345’678.90"),
        (None, "12,345,678.90"),
    ],
)
def test_O1_group_amount_writes_each_format(locale: str | None, expected: str):
    assert group_amount(Decimal("12345678.90"), locale) == expected


def test_O1_group_amount_edges():
    assert group_amount(Decimal("999.00"), "en-IN") == "999.00"
    assert group_amount(Decimal("1000.00"), "en-IN") == "1,000.00"
    assert group_amount(Decimal("100000.00"), "en-IN") == "1,00,000.00"
    assert group_amount(Decimal("-1234567.50"), "en-US") == "-1,234,567.50"
    assert group_amount(Decimal("0.00"), "de-DE") == "0,00"
    # format_money rounds half up and uses the chosen grouping.
    assert format_money(Decimal("1234.565"), None, "INR", number_locale="de-DE").endswith(
        "1.234,57"
    )


def test_O1_me_carries_the_number_format(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    me = _ok(client.get("/api/v1/auth/me", headers=h))
    country_default = me["locale"]["number_locale"]
    _set(client, h, "locale.number_format", "de-DE")
    assert _ok(client.get("/api/v1/auth/me", headers=h))["locale"]["number_locale"] == "de-DE"
    _set(client, h, "locale.number_format", "country")
    assert (
        _ok(client.get("/api/v1/auth/me", headers=h))["locale"]["number_locale"] == country_default
    )


# ------------------------------------------------------------------------------ O2


def test_O2_week_start_and_currency_display_reach_the_screens(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    loc = _ok(client.get("/api/v1/auth/me", headers=h))["locale"]
    assert loc["week_start_day"] == 1 and loc["currency_display"] == "symbol"
    _set(client, h, "locale.week_start_day", "7")
    _set(client, h, "locale.currency_display", "code")
    # An employee's screen gets the same company values.
    loc = _ok(client.get("/api/v1/auth/me", headers=company_a.employee_headers))["locale"]
    assert loc["week_start_day"] == 7 and loc["currency_display"] == "code"
    bad = client.put(f"{BASE}/locale.week_start_day", json={"value": "8"}, headers=h)
    assert bad.status_code == 422


# ------------------------------------------------------------------------------ O3


def test_O3_levels_count_from_the_top_and_survive_a_loop():
    a, b, c, d, x, y = (uuid.uuid4() for _ in range(6))
    levels = org_chart_levels({a: None, b: a, c: b, d: c, x: y, y: x})
    assert (levels[a], levels[b], levels[c], levels[d]) == (1, 2, 3, 4)
    assert {levels[x], levels[y]} == {1, 2}


def test_O3_org_chart_follows_its_settings(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    top = _ok(_employee(client, h, position="CEO"), 201)
    mid = _ok(_employee(client, h, position="Lead", reporting_manager_id=top["id"]), 201)
    low = _ok(_employee(client, h, position="Dev", reporting_manager_id=mid["id"]), 201)

    def chart() -> dict[str, dict]:
        rows = _ok(client.get("/api/v1/employees/org-chart", headers=h))
        return {r["id"]: r for r in rows}

    everyone = chart()
    assert {top["id"], mid["id"], low["id"]} <= set(everyone)
    assert everyone[low["id"]]["position"] == "Dev"

    _set(client, h, "org_chart.max_levels", "2")
    two = chart()
    assert top["id"] in two and mid["id"] in two and low["id"] not in two

    _set(client, h, "org_chart.max_levels", "1")
    assert mid["id"] not in chart()

    _set(client, h, "org_chart.max_levels", "all")
    _set(client, h, "org_chart.node_details", ["department"])
    row = chart()[low["id"]]
    assert row["position"] is None and row["name"]


# ------------------------------------------------------------------------------ P1


def _dup_audits(db: Session, company_id: uuid.UUID) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.company_id == company_id,
                AuditLog.action == "EMPLOYEE_POSSIBLE_DUPLICATE",
            )
        )
    )


def test_P1_block_refuses_and_names_only_the_fields(
    client: TestClient, company_a: TenantContext, db: Session
):
    h = company_a.hr_headers
    _set(client, h, "hr.duplicate_check", "block")
    _ok(_employee(client, h, phone="+919812345678", personal_email="Me@Home.example.com"), 201)
    again = _employee(client, h, phone="+919812345678")
    assert again.status_code == 409, again.text
    body = again.json()
    assert body["error"]["details"]["duplicate_fields"] == ["phone"]
    assert "9812345678" not in again.text
    # Personal email matches case-insensitively.
    mail = _employee(client, h, personal_email="me@home.example.com")
    assert mail.status_code == 409 and mail.json()["error"]["details"]["duplicate_fields"] == [
        "personal_email"
    ]
    # A field not chosen to match does not count.
    _set(client, h, "hr.duplicate_match_on", ["personal_email"])
    _ok(_employee(client, h, phone="+919812345678"), 201)


def test_P1_warn_adds_and_audits_fields_only(
    client: TestClient, company_a: TenantContext, db: Session
):
    h = company_a.hr_headers
    assert _dup_audits(db, company_a.company_id) == []  # default is warn; nothing matched
    _ok(_employee(client, h, first_name="Meera", last_name="Shah", phone="+919800000001"), 201)
    _set(client, h, "hr.duplicate_match_on", ["phone", "full_name"])
    _ok(_employee(client, h, first_name=" meera", last_name="SHAH", phone="+919800000001"), 201)
    rows = _dup_audits(db, company_a.company_id)
    assert len(rows) == 1
    assert rows[0].details == {"fields": ["phone", "full_name"]}


def test_P1_off_does_not_check(client: TestClient, company_a: TenantContext, db: Session):
    h = company_a.hr_headers
    _set(client, h, "hr.duplicate_check", "off")
    _ok(_employee(client, h, phone="+919800000002"), 201)
    _ok(_employee(client, h, phone="+919800000002"), 201)
    assert _dup_audits(db, company_a.company_id) == []
    # Match fields do nothing while the check is off (S68).
    off = client.put(f"{BASE}/hr.duplicate_match_on", json={"value": ["full_name"]}, headers=h)
    assert off.status_code == 422


# ------------------------------------------------------------------------------ P2


def test_P2_code_series_per_location(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    _set(client, h, "hr.employee_code_prefix", "ACME")
    mumbai = _location(client, h, f"M{uuid.uuid4().hex[:4].upper()}")
    other = _location(client, h, f"O{uuid.uuid4().hex[:4].upper()}")
    _ok(
        client.post(
            f"{BASE}/hr.employee_code_prefix/overrides",
            json={"scope_type": "location", "scope_value": mumbai, "value": "MUM"},
            headers=h,
        ),
        200,
    )
    first = _ok(_employee(client, h, location_id=mumbai), 201)["employee_code"]
    second = _ok(_employee(client, h, location_id=other), 201)["employee_code"]
    third = _ok(_employee(client, h), 201)["employee_code"]
    assert first.startswith("MUM")
    assert second.startswith("ACME") and third.startswith("ACME")
    # One company-wide number: the three codes carry three different numbers.
    numbers = {c[-4:] for c in (first, second, third)}
    assert len(numbers) == 3
