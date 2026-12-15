# ruff: noqa: F811
"""Payroll package 45: provident-fund and state-insurance options (money).

O1  The company's PF options are settings with the country's defaults: the employer's PF
    in the CTC (India: yes), the employer's EDLI in the CTC (no) and a pro-rated ceiling
    (no); HR changes them, audited.
O2  The options reach the payroll run: employer PF out of the CTC leaves the gross whole
    and adds the employer's share on top; EDLI in the CTC adds an employer EDLI line at the
    rate row's percentage of the capped PF wage and takes it out of the balance.
O3  An employee's own PF settings (excluded, or their own wage rule) are HR's to change,
    audited, 404 for another company; the run follows them.
O4  A salary component may count towards PF only while the PF wage is under the ceiling;
    it cannot also be always counted (422) and must be an earning.
O5  State insurance continues to the end of its contribution period for someone covered
    earlier in it (the periods come from the ESI rate row), and stops at the next period.
O6  Every new limited route answers 429 past its limit.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rate_limit import limiter
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (  # noqa: F401
    RUNS,
    _fill,
    _item_for,
    _make_run,
    _seed_statutory,
    _staff,
    _structure,
    world,
)

CONFIG = "/api/v1/payroll/statutory-config"
PF_SETTINGS = "/api/v1/payroll/employees/{id}/pf-settings"


def _audits(db: Session, ctx: TenantContext, action: str) -> list[AuditLog]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.company_id == ctx.company_id, AuditLog.action == action)
        )
    )


def _line(lines: list[dict[str, Any]], code: str) -> Decimal | None:
    found = next((x for x in lines if x["code"] == code), None)
    return Decimal(found["amount"]) if found else None


def _month_pairs() -> tuple[tuple[int, int], tuple[int, int], tuple[int, int], tuple[int, int]]:
    """Two consecutive past months inside one ESI contribution period (April to September or
    October to March), and the September and October of the most recent past October, so
    the second crosses into a new period. Computed from today, never typed."""
    today = utcnow().date()

    def back(n: int) -> tuple[int, int]:
        y, m = today.year, today.month - n
        while m < 1:
            m += 12
            y -= 1
        return y, m

    def period(m: int) -> int:
        return 0 if 4 <= m <= 9 else 1

    same = next(
        (back(n + 1), back(n)) for n in range(2, 14) if period(back(n + 1)[1]) == period(back(n)[1])
    )
    october = next(back(n) for n in range(2, 15) if back(n)[1] == 10)
    september = (october[0], 9)
    return same[0], same[1], september, october


def _approved(client: TestClient, w: dict[str, Any], year: int, month: int) -> dict:
    run = _make_run(client, w["hr1"], year, month)
    resp = client.post(f"{RUNS}/{run['id']}/approve", headers=w["hr2"])
    assert resp.status_code == 200, resp.text
    return run


def _assign(client: TestClient, hr: dict[str, str], emp_id: str, structure: str, ctc: str, on):
    resp = client.post(
        f"/api/v1/payroll/employees/{emp_id}/assign",
        json={
            "structure_id": structure,
            "ctc": ctc,
            "effective_from": on.isoformat(),
            "revision_reason": "Annual revision",
        },
        headers=hr,
    )
    assert resp.status_code == 201, resp.text


# --- O1 --------------------------------------------------------------------------------


def test_O1_the_company_pf_options_start_at_the_countrys_defaults(client, world) -> None:
    body = client.get(CONFIG, headers=world["hr1"]).json()
    assert body["pf_employer_in_ctc"] is True, "O1: India puts the employer's PF in the CTC"
    assert body["pf_edli_in_ctc"] is False
    assert body["pf_prorate_ceiling"] is False


def test_O1_hr_changes_them_and_it_is_audited(client, db, world) -> None:
    resp = client.put(
        CONFIG,
        headers=world["hr1"],
        json={"pf_employer_in_ctc": False, "pf_edli_in_ctc": True, "pf_prorate_ceiling": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["pf_employer_in_ctc"], body["pf_edli_in_ctc"], body["pf_prorate_ceiling"]) == (
        False,
        True,
        True,
    )
    rows = _audits(db, world["ctx"], "STATUTORY_CONFIG_UPDATED")
    assert rows and {"pf_employer_in_ctc", "pf_edli_in_ctc", "pf_prorate_ceiling"} <= set(
        rows[-1].details["fields"]
    )


# --- O2 --------------------------------------------------------------------------------


def _one_month(client, db, world, emp_id: str) -> tuple[str, dict]:
    """A run of the world's month with everyone's attendance filled: (run id, emp's item)."""
    year, month = world["year"], world["month"]
    for who in {world["emp"]["id"], world["manager"]["id"], emp_id}:
        _fill(db, world["ctx"], who, year, month)
    run = _make_run(client, world["hr1"], year, month)
    return run["id"], _item_for(client, world["hr1"], run["id"], emp_id)


def _pf_ceiling(client, world) -> Decimal:
    rates = client.get(CONFIG, headers=world["hr1"]).json()["effective_rates"]
    return Decimal(next(r for r in rates if r["scheme"] == "epf")["wage_ceiling"])


def test_O2_employer_pf_out_of_the_ctc_is_paid_on_top(client, db, world) -> None:
    emp = world["emp"]["id"]
    run_id, inside = _one_month(client, db, world, emp)
    er = _line(inside["employer_contributions_json"], "EPF_ER")
    assert er is not None and er > 0
    assert client.delete(f"{RUNS}/{run_id}", headers=world["hr1"]).status_code in (200, 204)
    client.put(CONFIG, headers=world["hr1"], json={"pf_employer_in_ctc": False})
    rerun = _make_run(client, world["hr1"], world["year"], world["month"])
    again = _item_for(client, world["hr1"], rerun["id"], emp)
    assert Decimal(again["gross_salary"]) == Decimal(inside["gross_salary"]) + er, (
        "O2: out of the CTC, the gross no longer pays for the employer's PF"
    )
    assert _line(again["employer_contributions_json"], "EPF_ER") == er
    assert Decimal(again["employer_cost"]) == Decimal(inside["employer_cost"]) + er


def test_O2_edli_in_the_ctc_adds_its_employer_line(client, db, world) -> None:
    client.put(CONFIG, headers=world["hr1"], json={"pf_edli_in_ctc": True})
    _run, item = _one_month(client, db, world, world["emp"]["id"])
    ceiling = _pf_ceiling(client, world)
    basic = next(e for e in item["earnings_json"] if e["code"] == "BASIC")
    wage = min(Decimal(basic["amount"]), ceiling)
    edli = _line(item["employer_contributions_json"], "EPF_EDLI")
    assert edli == (wage * Decimal("0.005")).quantize(Decimal("0.01")), (
        "O2: EDLI is the rate row's 0.5% of the PF wage, capped at the ceiling"
    )


# --- O3 --------------------------------------------------------------------------------


def test_O3_hr_excludes_an_employee_from_pf_and_the_run_follows(client, db, world) -> None:
    emp = world["emp"]["id"]
    url = PF_SETTINGS.format(id=emp)
    assert client.get(url, headers=world["hr1"]).json() == {
        "employee_id": emp,
        "pf_exempt": False,
        "pf_wage_rule": None,
    }
    resp = client.put(url, headers=world["hr1"], json={"pf_exempt": True})
    assert resp.status_code == 200, resp.text
    assert resp.json()["pf_exempt"] is True
    rows = _audits(db, world["ctx"], "EMPLOYEE_PF_SETTINGS_UPDATED")
    assert rows and rows[-1].details["fields"] == ["pf_exempt"]
    run_id, item = _one_month(client, db, world, emp)
    assert _line(item["deductions_json"], "EPF_EE") is None
    assert _line(item["employer_contributions_json"], "EPF_ER") is None
    other = _item_for(client, world["hr1"], run_id, world["manager"]["id"])
    assert _line(other["deductions_json"], "EPF_EE"), "O3: only that employee"


def test_O3_an_employees_own_wage_rule_beats_the_companys(client, db, world) -> None:
    # 1200000 a year: a basic of 50000 a month, over any PF ceiling on file.
    emp = _staff(client, db, world["ctx"], world["structure_id"], ctc="1200000.00")["id"]
    resp = client.put(
        PF_SETTINGS.format(id=emp), headers=world["hr1"], json={"pf_wage_rule": "actual"}
    )
    assert resp.status_code == 200, resp.text
    _run, item = _one_month(client, db, world, emp)
    basic = Decimal(next(e for e in item["earnings_json"] if e["code"] == "BASIC")["amount"])
    assert basic > _pf_ceiling(client, world), "fixture: the basic is over the ceiling"
    assert _line(item["deductions_json"], "EPF_EE") == (basic * Decimal("0.12")).quantize(
        Decimal("0.01")
    ), "O3: 12% of the actual basic"


@pytest.mark.parametrize("body", [{"pf_wage_rule": "half"}, {"pf_exempt": "maybe"}, {"x": 1}])
def test_O3_bad_settings_are_422(client, world, body) -> None:
    resp = client.put(PF_SETTINGS.format(id=world["emp"]["id"]), headers=world["hr1"], json=body)
    assert resp.status_code == 422, resp.text


def test_O3_only_hr_and_only_their_own_company(client, db, world, company_b) -> None:
    url = PF_SETTINGS.format(id=world["emp"]["id"])
    assert client.put(url, headers=world["emp"]["h"], json={"pf_exempt": True}).status_code == 403
    emp_b = _staff(client, db, company_b, _structure(client, company_b.hr_headers))
    other = PF_SETTINGS.format(id=emp_b["id"])
    assert client.get(other, headers=world["hr1"]).status_code == 404
    assert client.put(other, headers=world["hr1"], json={"pf_exempt": True}).status_code == 404
    assert client.get(PF_SETTINGS.format(id=uuid.uuid4()), headers=world["hr1"]).status_code == 404


# --- O4 --------------------------------------------------------------------------------


def _structure_with(client, hr, **component) -> Any:
    components = [
        {
            "code": "BASIC",
            "name": "Basic Pay",
            "type": "earning",
            "calculation_type": "percentage",
            "value": "30.00",
            "percentage_of": "ctc",
            "display_order": 1,
        },
        {
            "code": "CONV",
            "name": "Conveyance",
            "type": "earning",
            "calculation_type": "percentage",
            "value": "20.00",
            "percentage_of": "ctc",
            "display_order": 2,
            **component,
        },
        {
            "code": "SPECIAL",
            "name": "Special Allowance",
            "type": "earning",
            "calculation_type": "balance",
            "display_order": 3,
        },
    ]
    return client.post(
        "/api/v1/payroll/structures",
        json={"name": f"Top-up {uuid.uuid4().hex[:6]}", "components": components},
        headers=hr,
    )


def test_O4_a_component_tops_the_pf_wage_up_to_the_ceiling(client, db, world) -> None:
    resp = _structure_with(client, world["hr1"], pf_below_ceiling_only=True)
    assert resp.status_code == 201, resp.text
    conv = next(c for c in resp.json()["components"] if c["code"] == "CONV")
    assert conv["pf_below_ceiling_only"] is True
    # 360000 a year: basic 9000 and conveyance 6000 a month.
    emp = _staff(client, db, world["ctx"], resp.json()["id"], ctc="360000.00")
    _run, item = _one_month(client, db, world, emp["id"])
    ceiling = _pf_ceiling(client, world)
    assert _line(item["deductions_json"], "EPF_EE") == (
        min(Decimal("15000.00"), ceiling) * Decimal("0.12")
    ).quantize(Decimal("0.01")), "O4: 9000 + 6000, at most the ceiling"


@pytest.mark.parametrize(
    "component",
    [
        {"pf_below_ceiling_only": True, "in_pf_wage": True},
        {"pf_below_ceiling_only": True, "type": "deduction"},
    ],
)
def test_O4_bad_component_settings_are_422(client, world, component) -> None:
    resp = _structure_with(client, world["hr1"], **component)
    assert resp.status_code == 422, resp.text


# --- O5 --------------------------------------------------------------------------------


def test_O5_esi_continues_within_its_contribution_period(client, db, world) -> None:
    (y1, m1), (y2, m2), _sep, _oct = _month_pairs()
    structure = world["structure_id"]
    # 240000 a year: 20000 a month, under the 21000 ESI ceiling; then 300000 (25000).
    emp = _staff(client, db, world["ctx"], structure, ctc="240000.00", hire="2020-01-15")
    _assign(client, world["hr1"], emp["id"], structure, "300000.00", date(y2, m2, 1))
    for who in (world["emp"]["id"], world["manager"]["id"], emp["id"]):
        _fill(db, world["ctx"], who, y1, m1)
        _fill(db, world["ctx"], who, y2, m2)
    first = _approved(client, world, y1, m1)
    covered = _item_for(client, world["hr1"], first["id"], emp["id"])
    assert _line(covered["deductions_json"], "ESI_EE"), "fixture: covered in the first month"
    second = _make_run(client, world["hr1"], y2, m2)
    item = _item_for(client, world["hr1"], second["id"], emp["id"])
    gross = Decimal(item["gross_salary"])
    assert gross > Decimal("21000"), "fixture: over the ceiling in the second month"
    assert _line(item["deductions_json"], "ESI_EE") == (gross * Decimal("0.0075")).quantize(
        Decimal("0.01")
    ), "O5: ESI continues on the whole wage to the end of the period"
    never = _item_for(client, world["hr1"], second["id"], world["emp"]["id"])
    assert _line(never["deductions_json"], "ESI_EE") is None, (
        "O5: someone never covered in the period still pays none over the ceiling"
    )


def test_O5_esi_stops_when_a_new_contribution_period_starts(client, db, world) -> None:
    _a, _b, (y1, m1), (y2, m2) = _month_pairs()
    structure = world["structure_id"]
    emp = _staff(client, db, world["ctx"], structure, ctc="240000.00", hire="2020-01-15")
    _assign(client, world["hr1"], emp["id"], structure, "300000.00", date(y2, m2, 1))
    for who in (world["emp"]["id"], world["manager"]["id"], emp["id"]):
        _fill(db, world["ctx"], who, y1, m1)
        _fill(db, world["ctx"], who, y2, m2)
    _approved(client, world, y1, m1)
    second = _make_run(client, world["hr1"], y2, m2)
    item = _item_for(client, world["hr1"], second["id"], emp["id"])
    assert _line(item["deductions_json"], "ESI_EE") is None, (
        "O5: October starts a new period; over the ceiling, ESI stops"
    )


# --- O6 --------------------------------------------------------------------------------


@pytest.mark.parametrize("method,limit", [("GET", 60), ("PUT", 30)])
def test_O6_pf_settings_are_rate_limited(client, world, limits_on, method, limit) -> None:
    url = PF_SETTINGS.format(id=world["emp"]["id"])
    kwargs: dict[str, Any] = {"headers": world["hr1"]}
    if method == "PUT":
        kwargs["json"] = {}
    limiter.reset()
    codes = [client.request(method, url, **kwargs).status_code for _ in range(limit + 1)]
    assert 429 not in codes[:limit], codes
    assert codes[limit] == 429


def test_O3_rls_keeps_each_companys_pf_settings_apart(client, db, world, company_b) -> None:
    """Rule 2: the new tenant table is isolated at the database too."""
    from app.modules.payroll.models import EmployeePfSettings

    url = PF_SETTINGS.format(id=world["emp"]["id"])
    assert client.put(url, headers=world["hr1"], json={"pf_exempt": True}).status_code == 200
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    db.expire_all()
    assert len(list(db.scalars(select(EmployeePfSettings)))) == 1
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.expire_all()
    assert list(db.scalars(select(EmployeePfSettings))) == [], "O3: RLS hides A's rows"
