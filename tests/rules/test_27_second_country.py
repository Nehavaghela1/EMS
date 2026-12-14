"""Work prompt 27 — a second country (the United Arab Emirates).

C1  An AE company runs payroll end to end: run, approve, payslip; amounts in AED, the net
    pay worded in dirhams, no PAN row, no Indian line on any payslip.
C2  An AE company is offered no Indian scheme: its statutory settings list none, switch
    none on, refuse switching PF, ESI, PT, LWF or TDS on (422), and an employee override
    cannot bring one back.
C3  An India company's figures are unchanged, to the paisa (pinned below); the existing
    payroll suites run unchanged.
C4  A company in a country that is not payroll ready is refused, with the country named.
C5  Statutory lookups never cross a country boundary: India's PF/ESI rows are in force and
    still never reach an AE run; an AE row would never reach an India run.
C6  UAE bank details are an IBAN of the UAE and carry no IFSC; India still needs its IFSC.
C7  The UAE end-of-service gratuity comes from the gratuity_rules row: nothing under a
    year, 21 days a year for five years, 30 after, pro rata, capped; it reaches F&F.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.gratuity_rules import seed_gratuity_rules
from app.modules.hr.models import Employee
from app.modules.identity.models import Company
from app.modules.payroll.models import GratuityRule, PayrollItem, StatutoryRate
from app.modules.payroll.service import GratuityService
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_5_4_payroll_runs import (
    RUNS,
    _filled_world,
    _make_run,
)
from tests.rules.test_5_4_payroll_runs import (
    _seed_statutory as _seed_statutory,  # autouse: India's PF/ESI/PT/tax rows are present
)
from tests.rules.test_5_4_payroll_runs import (
    world as world,
)

INDIAN_CODES = {"EPF_EE", "EPF_ER", "ESI_EE", "ESI_ER", "PT", "LWF", "TDS"}
STATUTORY = "/api/v1/payroll/statutory-config"


def _set_country(db: Session, company_id: uuid.UUID, country: str, currency: str) -> None:
    company = db.get(Company, company_id)
    assert company is not None
    company.country = country
    company.currency = currency
    db.commit()


@pytest.fixture
def ae(request: pytest.FixtureRequest, db: Session, company_a: TenantContext) -> dict[str, Any]:
    """The 5.4 payroll world, for a company in the United Arab Emirates."""
    _set_country(db, company_a.company_id, "AE", "AED")
    seed_gratuity_rules(db)
    db.commit()
    return request.getfixturevalue("world")


def _items(db: Session, ctx: TenantContext, run_id: str) -> list[PayrollItem]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    return list(
        db.scalars(select(PayrollItem).where(PayrollItem.payroll_run_id == uuid.UUID(run_id)))
    )


def _codes(item: PayrollItem) -> set[str]:
    lines = [
        *(item.earnings_json or []),
        *(item.deductions_json or []),
        *(item.employer_contributions_json or []),
    ]
    return {str(line.get("code")) for line in lines}


def test_C1_an_AE_company_runs_payroll_end_to_end(client, db, ae, monkeypatch):
    _filled_world(db, ae)
    run = _make_run(client, ae["hr1"], ae["year"], ae["month"])
    assert run["status"] in ("draft", "processed", "pending_approval"), run
    approved = client.post(f"{RUNS}/{run['id']}/approve", headers=ae["owner"])
    assert approved.status_code == 200, approved.text

    items = _items(db, ae["ctx"], run["id"])
    assert len(items) == 2
    for item in items:
        assert not (_codes(item) & INDIAN_CODES), _codes(item)
        assert item.total_deductions == Decimal("0.00")
        assert item.net_salary == item.gross_salary > 0

    captured: dict[str, Any] = {}

    def fake_pdf(**kwargs: Any) -> bytes:
        captured.update(kwargs)
        return b"%PDF-fake"

    monkeypatch.setattr("app.modules.payroll.pdf_export.generate_payslip_pdf", fake_pdf)
    emp_item = next(i for i in items if str(i.employee_id) == ae["emp"]["id"])
    pdf = client.get(
        f"/api/v1/payroll/payslips/{ae['emp']['id']}/{emp_item.id}/pdf", headers=ae["hr1"]
    )
    assert pdf.status_code == 200, pdf.text
    assert captured["currency_symbol"] == "AED "
    assert captured["net_payable"].startswith("AED ")
    assert all(amount.startswith("AED ") for _, amount in captured["earnings"])
    assert captured["net_pay_words"].startswith("UAE Dirham ")
    assert "Lakh" not in captured["net_pay_words"]
    labels = [label for label, _ in captured["employee_details"]]
    assert "PAN" not in labels
    assert ("Work Location", "Ahmedabad") not in captured["employee_details"]


def test_C2_an_AE_company_is_offered_no_indian_scheme(client, db, ae):
    resp = client.get(STATUTORY, headers=ae["hr1"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["country"] == "AE"
    assert body["currency"] == "AED"
    # Work prompt 32 added the UAE's GPSSA; still no Indian scheme.
    assert body["offered_schemes"] == ["eosb", "gpssa"]
    for switch in ("pf_enabled", "esi_enabled", "pt_enabled", "lwf_enabled", "tds_enabled"):
        assert body[switch] is False, switch
        refused = client.put(STATUTORY, headers=ae["hr1"], json={switch: True})
        assert refused.status_code == 422, (switch, refused.text)
        assert "United Arab Emirates" in refused.json()["error"]["message"]
    pt_state = client.put(STATUTORY, headers=ae["hr1"], json={"pt_state": "Dubai"})
    assert pt_state.status_code == 422

    # Even a stored switch and an employee override that say "on" change nothing.
    from app.modules.payroll.models import EmployeeStatutoryOverride, StatutoryConfig

    bind_tenant_to_session(db, company_id=ae["ctx"].company_id, is_platform_admin=False)
    config = db.scalar(
        select(StatutoryConfig).where(StatutoryConfig.company_id == ae["ctx"].company_id)
    )
    assert config is not None
    config.pf_enabled = True
    config.esi_enabled = True
    db.add(
        EmployeeStatutoryOverride(
            company_id=ae["ctx"].company_id,
            employee_id=uuid.UUID(ae["emp"]["id"]),
            pf_enabled=True,
            esi_enabled=True,
            pt_enabled=True,
        )
    )
    db.commit()
    assert client.get(STATUTORY, headers=ae["hr1"]).json()["pf_enabled"] is False
    _filled_world(db, ae)
    run = _make_run(client, ae["hr1"], ae["year"], ae["month"])
    for item in _items(db, ae["ctx"], run["id"]):
        assert not (_codes(item) & INDIAN_CODES), _codes(item)


def test_C3_an_india_company_is_unchanged_to_the_paisa(client, db, world):
    """The 5.4 world (CTC 6,00,000, 50% basic, 40% HRA, balance special) for a full month.
    These figures were produced by the code before work prompt 27 and pinned here."""
    _filled_world(db, world)
    run = _make_run(client, world["hr1"], world["year"], world["month"])
    item = next(
        i for i in _items(db, world["ctx"], run["id"]) if str(i.employee_id) == world["emp"]["id"]
    )
    codes = _codes(item)
    assert {"EPF_EE", "PT"} <= codes, codes
    assert (item.gross_salary, item.total_deductions, item.net_salary) == PINNED_INDIA, (
        item.gross_salary,
        item.total_deductions,
        item.net_salary,
    )
    lines = (
        sorted((d["code"], d["amount"]) for d in item.deductions_json),
        sorted((d["code"], d["amount"]) for d in (item.employer_contributions_json or [])),
    )
    assert lines == PINNED_INDIA_LINES, lines
    assert client.get(STATUTORY, headers=world["hr1"]).json()["offered_schemes"] == [
        "epf",
        "esi",
        "income_tax",
        "lwf",
        "professional_tax",
    ]


#: Gross, total deductions and net for the C3 employee, and their deduction and employer
#: lines, as the code before work prompt 27 (commit 4e5363e) produced them.
PINNED_INDIA = (Decimal("47000.00"), Decimal("3200.00"), Decimal("43800.00"))
PINNED_INDIA_LINES = (
    [("EPF_EE", "3000.00"), ("PT", "200.00")],
    [("EPF_ER", "3000.00")],
)


def test_C4_a_country_without_a_pack_is_refused_by_name(client, db, world):
    _set_country(db, world["ctx"].company_id, "GB", "GBP")
    resp = client.post(
        RUNS,
        json={"month": world["month"], "year": world["year"], "run_type": "regular"},
        headers={**world["hr1"], "Idempotency-Key": f"k-{uuid.uuid4()}"},
    )
    assert resp.status_code == 409, resp.text
    assert "United Kingdom" in resp.json()["error"]["message"]


def test_C5_statutory_lookups_never_cross_a_country(client, db, ae):
    today = default_company_today()
    india_pf = db.scalar(
        select(StatutoryRate).where(
            StatutoryRate.country == "IN",
            StatutoryRate.scheme == "epf",
            StatutoryRate.effective_from <= today,
        )
    )
    assert india_pf is not None  # India's PF is in force, and still:
    _filled_world(db, ae)
    run = _make_run(client, ae["hr1"], ae["year"], ae["month"])
    for item in _items(db, ae["ctx"], run["id"]):
        assert not (_codes(item) & INDIAN_CODES)
    # The AE company's settings list no rate of another country.
    rates = client.get(STATUTORY, headers=ae["hr1"]).json()["effective_rates"]
    assert all(r.get("country", "AE") == "AE" for r in rates), rates
    # Since work prompt 32 the UAE has a rate row of its own (GPSSA): only that one.
    assert {(r["country"], r["scheme"]) for r in rates} == {("AE", "gpssa")}, rates


def test_C6_bank_details_follow_the_country(client, db, ae):
    url = f"/api/v1/payroll/employees/{ae['emp']['id']}/bank-account"
    base = {"account_holder": "A Person", "bank_name": "Emirates NBD"}
    iban = "AE070331234567890123456"
    ok = client.put(url, headers=ae["hr1"], json={**base, "account_number": iban})
    assert ok.status_code == 200, ok.text
    assert ok.json()["ifsc_code"] is None
    assert ok.json()["account_number"].endswith("3456")
    assert iban not in ok.text

    for bad in (
        {**base, "account_number": iban, "ifsc_code": "HDFC0001234"},  # no IFSC in the UAE
        {**base, "account_number": "123456789012"},  # an Indian number
        {**base, "account_number": "GB82WEST12345698765432"},  # another country's IBAN
        {**base, "account_number": "AE07033123456789012345"},  # one short
    ):
        resp = client.put(url, headers=ae["hr1"], json=bad)
        assert resp.status_code == 422, (bad, resp.text)
        assert iban not in resp.text


def test_C6b_india_still_needs_its_ifsc(client, db, world):
    url = f"/api/v1/payroll/employees/{world['emp']['id']}/bank-account"
    base = {"account_holder": "A Person", "bank_name": "HDFC", "account_number": "123456789012"}
    assert client.put(url, headers=world["hr1"], json=base).status_code == 422
    assert (
        client.put(
            url,
            headers=world["hr1"],
            json={**base, "account_number": "AE070331234567890123456", "ifsc_code": "HDFC0001234"},
        ).status_code
        == 422
    )
    ok = client.put(url, headers=world["hr1"], json={**base, "ifsc_code": "HDFC0001234"})
    assert ok.status_code == 200, ok.text


def test_C7_uae_end_of_service_gratuity(db):
    seed_gratuity_rules(db)
    db.flush()
    service = GratuityService(db)
    basic = Decimal("9000.00")  # a day's wage: 300.00
    hire = date(2023, 1, 1)  # after the rule took effect (2 Feb 2022)

    def on(days_served: int) -> Decimal:
        return service.end_of_service("AE", basic, hire, hire + timedelta(days=days_served - 1))

    assert on(364) == Decimal("0.00")  # under a year: nothing
    assert on(365) == Decimal("6300.00")  # one year: 21 days
    assert on(5 * 365) == Decimal("31500.00")  # five years: 105 days
    assert on(10 * 365) == Decimal("76500.00")  # 105 + 5 x 30 = 255 days
    assert on(40 * 365) == Decimal("216000.00")  # capped at 24 months of basic
    with pytest.raises(Exception, match="No end-of-service gratuity rule"):
        service.end_of_service("IN", basic, hire, hire + timedelta(days=4000))
    assert db.scalar(select(GratuityRule.source_note)).startswith("Not independently verified")


def test_C7b_gratuity_reaches_the_settlement_only_in_the_uae(client, db, ae):
    emp_id = uuid.UUID(ae["emp"]["id"])
    bind_tenant_to_session(db, company_id=ae["ctx"].company_id, is_platform_admin=False)
    emp = db.get(Employee, emp_id)
    assert emp is not None
    hire = emp.hire_date
    emp.last_working_date = hire + timedelta(days=5 * 365 - 1)
    db.commit()
    resp = client.get(f"/api/v1/employees/{emp_id}/fnf", headers=ae["hr1"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    fnf = body.get("settlement", body)
    # CTC 6,00,000 a year, basic 50%: 25,000 a month; five years = 105 days of 25,000/30.
    assert Decimal(str(fnf["end_of_service_gratuity"])) == Decimal("87500.00")
