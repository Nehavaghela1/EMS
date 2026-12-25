"""Work prompt 34 — every surface a person sees follows the company's country.

S1  A NEW company's currency, time zone and date format start from its country (both the
    register-and-approve path and the workspace path); a choice made at creation wins; an
    existing company's settings are never touched. `/auth/me` carries the locale the
    screens write money, dates and identifiers with.
S2  A UAE payslip response carries AED and its net pay in words in dirhams with no Lakh or
    Crore; India's words keep Lakh and Crore.
S3  The company's payout account takes a UAE IBAN and no branch code in the UAE, and refuses
    an IBAN in India.
S4  The employee tax identifier is named and checked by the country's pack: none in the UAE;
    India's PAN as before. A value encrypted before the rename (associated data "pan_enc")
    is revealed intact from the renamed column, and the migration only renames.
S5  India is unchanged: symbol, number writing, words, date format and labels.
S6  Business identifiers at registration are checked by the country's pack, not India's.
"""

import re
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.encryption import TAX_ID_AAD_COLUMN, encrypt_field
from app.core.money_format import amount_in_words, currency_symbol, format_money
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import Company, CompanySettingValue
from app.modules.identity.service import SettingsService
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _create_employee,
    _filled_world,
    _item_for,
    _make_run,
)
from tests.rules.test_5_4_payroll_runs import _seed_statutory as _seed_statutory
from tests.rules.test_5_4_payroll_runs import world as world
from tests.rules.test_27_second_country import ae as ae

REGISTER = "/api/v1/companies/register"
WORKSPACES = "/api/v1/companies/workspaces"
STATUTORY = "/api/v1/payroll/statutory-config"
LOCALE_KEYS = ("locale.timezone", "locale.date_format")


def _register_and_approve(
    client: TestClient, super_admin_headers: dict[str, str], **extra: Any
) -> uuid.UUID:
    email = f"wp34-{uuid.uuid4().hex[:8]}@example.com"
    payload = {"company_name": "Locale Co", "company_email": email, "password": "ValidPass123!"}
    reg = client.post(REGISTER, json={**payload, **extra})
    assert reg.status_code == 201, reg.text
    comp_id = reg.json()["id"]
    ok = client.post(f"/api/v1/companies/{comp_id}/approve", headers=super_admin_headers)
    assert ok.status_code == 200, ok.text
    return uuid.UUID(comp_id)


def _settings(db: Session, company_id: uuid.UUID) -> dict[str, Any]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    return SettingsService(db).values(company_id)


# ------------------------------------------------------------------ S1


def test_S1_an_approved_company_starts_from_its_country(client, db, super_admin_headers):
    ae_id = _register_and_approve(client, super_admin_headers, country="AE")
    in_id = _register_and_approve(client, super_admin_headers, country="IN")

    ae_company = db.get(Company, ae_id)
    assert ae_company is not None and ae_company.currency == "AED"
    assert _settings(db, ae_id)["locale.timezone"] == "Asia/Dubai"
    assert _settings(db, ae_id)["locale.date_format"] == "DD/MM/YYYY"

    in_company = db.get(Company, in_id)
    assert in_company is not None and in_company.currency == "INR"
    assert _settings(db, in_id)["locale.timezone"] == "Asia/Kolkata"


def test_S1_a_new_workspace_starts_from_its_country_and_me_carries_the_locale(
    client, db, company_a: TenantContext
):
    made = client.post(
        WORKSPACES,
        headers=company_a.hr_headers,
        json={"company_name": "Gulf Co", "country": "AE"},
    )
    assert made.status_code == 201, made.text
    company_id = uuid.UUID(made.json()["company"]["id"])
    company = db.get(Company, company_id)
    assert company is not None and company.currency == "AED"
    assert _settings(db, company_id)["locale.timezone"] == "Asia/Dubai"

    me = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {made.json()['access_token']}"}
    )
    assert me.status_code == 200, me.text
    assert me.json()["locale"] == {
        "country": "AE",
        "currency": "AED",
        "date_format": "DD/MM/YYYY",
        "timezone": "Asia/Dubai",
        "number_locale": "en-AE",
        "week_start_day": 1,
        "currency_display": "symbol",
        "tax_id_label": None,
        "bank_identifier": "iban",
        "branch_code_label": None,
    }


def test_S1_a_choice_made_at_creation_wins_and_a_bad_one_is_refused(
    client, db, company_a: TenantContext
):
    made = client.post(
        WORKSPACES,
        headers=company_a.hr_headers,
        json={
            "company_name": "London Desk",
            "country": "AE",
            "timezone": "Europe/London",
            "date_format": "YYYY-MM-DD",
        },
    )
    assert made.status_code == 201, made.text
    values = _settings(db, uuid.UUID(made.json()["company"]["id"]))
    assert values["locale.timezone"] == "Europe/London"
    assert values["locale.date_format"] == "YYYY-MM-DD"

    bad = client.post(
        WORKSPACES,
        headers=company_a.hr_headers,
        json={"company_name": "Nowhere Co", "country": "AE", "timezone": "Mars/Base"},
    )
    assert bad.status_code == 422, bad.text


def test_S1_an_existing_company_is_never_moved(client, db, company_a: TenantContext):
    before = _settings(db, company_a.company_id)
    # Another company being created does not touch this one.
    assert (
        client.post(
            WORKSPACES, headers=company_a.hr_headers, json={"company_name": "X", "country": "AE"}
        ).status_code
        == 201
    )
    rows = db.scalars(
        select(CompanySettingValue.key).where(
            CompanySettingValue.company_id == company_a.company_id,
            CompanySettingValue.key.in_(LOCALE_KEYS),
        )
    ).all()
    assert rows == []
    assert _settings(db, company_a.company_id) == before


# ------------------------------------------------------------------ S2


def test_S2_a_uae_payslip_carries_aed_and_dirham_words(client, db, ae):
    _filled_world(db, ae)
    run = _make_run(client, ae["hr1"], ae["year"], ae["month"])
    item = _item_for(client, ae["hr1"], run["id"], ae["emp"]["id"])
    assert item["currency"] == "AED"
    assert item["net_pay_in_words"].startswith("UAE Dirham ")
    assert item["net_pay_in_words"].endswith(" Only")
    assert not re.search(r"Lakh|Crore|Rupee", item["net_pay_in_words"])


def test_S2_an_indian_payslip_keeps_rupee_words(client, db, world):
    _filled_world(db, world)
    run = _make_run(client, world["hr1"], world["year"], world["month"])
    item = _item_for(client, world["hr1"], run["id"], world["emp"]["id"])
    assert item["currency"] == "INR"
    assert item["net_pay_in_words"] == amount_in_words(Decimal(item["net_salary"]), "IN")
    assert item["net_pay_in_words"].startswith("Indian Rupee ")


# ------------------------------------------------------------------ S3

IBAN = "AE070331234567890123456"


def test_S3_the_uae_payout_account_is_an_iban_with_no_branch_code(client, db, ae):
    ok = client.put(STATUTORY, headers=ae["hr1"], json={"payout_account_number": IBAN})
    assert ok.status_code == 200, ok.text
    assert IBAN not in ok.text
    bad = client.put(
        STATUTORY,
        headers=ae["hr1"],
        json={"payout_account_number": IBAN, "payout_ifsc_code": "HDFC0001234"},
    )
    assert bad.status_code == 422, bad.text
    assert IBAN not in bad.text
    wrong = client.put(STATUTORY, headers=ae["hr1"], json={"payout_account_number": "123456789012"})
    assert wrong.status_code == 422, wrong.text


def test_S3_india_refuses_an_iban_and_keeps_its_account_rule(client, db, world):
    bad = client.put(STATUTORY, headers=world["hr1"], json={"payout_account_number": IBAN})
    assert bad.status_code == 422, bad.text
    ok = client.put(STATUTORY, headers=world["hr1"], json={"payout_account_number": "123456789012"})
    assert ok.status_code == 200, ok.text


# ------------------------------------------------------------------ S4


def test_S4_a_uae_employee_has_no_tax_identifier(client, db, ae):
    resp = client.put(
        f"/api/v1/employees/{ae['emp']['id']}", headers=ae["hr1"], json={"tax_id": "ABCDE1234F"}
    )
    assert resp.status_code == 422, resp.text
    assert "ABCDE1234F" not in resp.text
    assert "United Arab Emirates" in resp.text


def test_S4_a_value_encrypted_before_the_rename_is_revealed_intact(
    client, db, company_a: TenantContext
):
    emp_id = _create_employee(client, company_a.hr_headers)["id"]
    blob = encrypt_field("PQRSX6789Z", company_id=company_a.company_id, column="pan_enc")
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.execute(
        text("UPDATE employees SET tax_id_enc = :b, tax_id_last3 = '89Z' WHERE id = :i"),
        {"b": blob, "i": uuid.UUID(emp_id)},
    )
    db.commit()
    shown = client.post(f"/api/v1/employees/{emp_id}/pan/reveal", headers=company_a.hr_headers)
    assert shown.status_code == 200, shown.text
    assert shown.json()["tax_id"] == "PQRSX6789Z"
    assert shown.json()["tax_id_last3"] == "89Z"
    assert TAX_ID_AAD_COLUMN == "pan_enc"


def test_S4_the_migration_only_renames():
    root = Path(__file__).resolve().parents[2]
    source = (root / "alembic/versions/c3e8a1f5d7b2_tax_identity_rename.py").read_text()
    body = source.split('"""', 2)[2]
    assert "encrypt" not in body and "decrypt" not in body and "SELECT" not in body.upper()
    assert body.count("op.alter_column(") == 4  # two renames up, the same two down
    assert "op.execute" not in body


# ------------------------------------------------------------------ S5


def test_S5_india_is_unchanged(client, db, company_a: TenantContext):
    assert currency_symbol("IN") == "₹"
    assert format_money(Decimal("1234567.505"), "IN") == "₹1,234,567.51"
    assert amount_in_words(Decimal("1234567.89"), "IN") == (
        "Indian Rupee Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven Only"
    )
    assert amount_in_words(Decimal("0"), "IN") == "Zero"
    me = client.get("/api/v1/auth/me", headers=company_a.hr_headers)
    assert me.status_code == 200, me.text
    assert me.json()["locale"] == {
        "country": "IN",
        "currency": "INR",
        "date_format": "DD/MM/YYYY",
        "timezone": "Asia/Kolkata",
        "number_locale": "en-IN",
        "week_start_day": 1,
        "currency_display": "symbol",
        "tax_id_label": "PAN",
        "bank_identifier": "ifsc",
        "branch_code_label": "IFSC code",
    }


def test_S5_uae_words_are_international():
    assert amount_in_words(Decimal("1234567.89"), "AE") == (
        "UAE Dirham One Million Two Hundred Thirty Four Thousand Five Hundred Sixty Seven Only"
    )
    assert currency_symbol("AE") == "AED "


# ------------------------------------------------------------------ S6


def _register(client: TestClient, **extra: Any) -> Any:
    email = f"wp34b-{uuid.uuid4().hex[:8]}@example.com"
    base = {"company_name": "Ids Co", "company_email": email, "password": "ValidPass123!"}
    return client.post(REGISTER, json={**base, **extra})


# Registration is limited to 5 an hour per caller, so each country has its own test.
def test_S6_uae_business_ids_follow_its_pack(client):
    # The UAE has no PAN; its tax registration number (TRN) is 15 digits.
    assert _register(client, country="AE", pan_number="ABCDE1234F").status_code == 422
    assert _register(client, country="AE", gst_number="27AAPFU0939F1ZV").status_code == 422
    assert _register(client, country="AE", gst_number="100123456700003").status_code == 201


def test_S6_india_keeps_its_pan_and_gstin_rules(client):
    # India keeps its PAN and GSTIN rules.
    assert _register(client, country="IN", pan_number="ABCDE1234F").status_code == 201
    assert _register(client, country="IN", pan_number="12345").status_code == 422
    assert _register(client, country="IN", gst_number="27AAPFU0939F1ZV").status_code == 201
