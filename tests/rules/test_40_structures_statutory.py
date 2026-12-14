"""WP40 — salary structure and statutory settings (Spec "Structures and statutory (WP40)").

S1  Component settings are saved and returned; the balance must stay prorated and rounded
    to the cent, and a non-earning cannot carry earning settings (400, invalid structure,
    as the other structure rules); an unknown rounding is refused (422).
S2  Structure scope: locations, departments and groups are saved; an unknown id, or
    another company's, is refused (422).
S3  A structure limited to its scope cannot be given to someone outside it (422); inside it
    can. Suggestions list the fitting structures first, most specific first, then the others
    that are not limited; another company's employee gives 404, an employee 403.
S4  Statutory settings: professional tax by work location and the "no professional tax"
    states are saved in the shared spelling; an unknown state is refused (422).
S5  Run, by work location: each employee pays their location state's professional tax; a
    state marked as having none charges none; no location falls back to the company state.
S6  Run, by work location: a state with no slabs and not marked stops the run (409),
    naming the state.
S7  Pay date: last working day by default; a set day of the next month when chosen.
S8  Attendance cut-off: an unpaid day after the cut-off is not cut this month, and the next
    run recovers it even when loss-of-pay corrections are switched off.
S9  Payslip name and "taxable" reach the run: the item shows the payslip name and keeps a
    taxable gross without the non-taxable line.
"""

import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import CompanyLocation, UserRole
from app.modules.payroll.models import PtSlab
from tests.rules.test_4_1_shifts import _create_employee
from tests.rules.test_5_4_payroll_runs import (
    _days_of,
    _extra_user,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

STRUCT = "/api/v1/payroll/structures"
CONFIG = "/api/v1/payroll/statutory-config"
SETTINGS = "/api/v1/companies/me/settings"
RUNS = "/api/v1/payroll/runs"
ADJ = "/api/v1/payroll/adjustments"
# A state for which only this file adds slabs (removed after each test).
EXTRA_STATE = "Karnataka"
EXTRA_PT = Decimal("300.00")
NO_PT_STATE = "Haryana"
UNLISTED_SLABS_STATE = "Maharashtra"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> Iterator[None]:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)
    yield
    db.rollback()
    db.execute(delete(PtSlab).where(PtSlab.state == EXTRA_STATE, PtSlab.source_title == "WP40"))
    db.commit()


def _extra_state_slab(db: Session) -> None:
    db.add(
        PtSlab(
            country="IN",
            state=EXTRA_STATE,
            income_min=Decimal("0"),
            income_max=None,
            monthly_amount=EXTRA_PT,
            effective_from=date(2000, 1, 1),
            source_url="https://example.invalid/wp40-test",
            source_title="WP40",
            verified_on=date(2026, 1, 1),
        )
    )
    db.commit()


def _location(db: Session, company_id: uuid.UUID, state: str | None) -> str:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    loc = CompanyLocation(
        company_id=company_id,
        name=f"L {uuid.uuid4().hex[:4]}",
        code=f"L{uuid.uuid4().hex[:4].upper()}",
        country="IN",
        state=state,
        is_active=True,
    )
    db.add(loc)
    db.commit()
    return str(loc.id)


def _settings(client, ctx, **values) -> None:
    body = {"values": {f"payroll.{k}": v for k, v in values.items()}}
    resp = client.put(SETTINGS, headers=ctx.hr_headers, json=body)
    assert resp.status_code == 200, resp.text


def _components(**special) -> list[dict]:
    return [
        {
            "code": "BASIC",
            "name": "Basic Pay",
            "type": "earning",
            "calculation_type": "percentage",
            "value": "50.00",
            "percentage_of": "ctc",
            "display_order": 1,
        },
        {
            "code": "SPECIAL",
            "name": "Special Allowance",
            "type": "earning",
            "calculation_type": "balance",
            "display_order": 3,
            **special,
        },
    ]


def _new_structure(client, ctx, **extra):
    body = {"name": f"S {uuid.uuid4().hex[:6]}", "components": _components(), **extra}
    return client.post(STRUCT, headers=ctx.hr_headers, json=body)


def _dept(client, ctx) -> str:
    resp = client.post(
        "/api/v1/departments", headers=ctx.hr_headers, json={"name": f"D {uuid.uuid4().hex[:6]}"}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _group(client, ctx, emp_id: str) -> str:
    resp = client.post(
        "/api/v1/groups",
        headers=ctx.hr_headers,
        json={
            "name": f"G {uuid.uuid4().hex[:6]}",
            "members": [{"employee_id": emp_id, "mode": "include"}],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _assign(client, ctx, emp_id: str, structure_id: str):
    return client.post(
        f"/api/v1/payroll/employees/{emp_id}/assign",
        headers=ctx.hr_headers,
        json={"structure_id": structure_id, "ctc": "600000.00", "effective_from": "2024-01-01"},
    )


def _item(client, ctx, run_id: str, emp_id: str) -> dict:
    detail = client.get(f"{RUNS}/{run_id}", headers=ctx.hr_headers)
    assert detail.status_code == 200, detail.text
    return next(i for i in detail.json()["items"] if i["employee_id"] == emp_id)


def _pt(item: dict) -> Decimal | None:
    lines = {d["code"]: Decimal(str(d["amount"])) for d in item["deductions_json"]}
    return lines.get("PT")


# --------------------------------------------------------------------- S1


def test_S1_component_settings(client, company_a):
    comps = _components()
    comps[0].update(
        in_pf_wage=True,
        in_esi_wage=False,
        is_prorated=False,
        rounding="unit_up",
        hide_when_zero=True,
        payslip_name="Basic salary",
    )
    resp = client.post(
        STRUCT, headers=company_a.hr_headers, json={"name": "Settings", "components": comps}
    )
    assert resp.status_code == 201, resp.text
    basic = next(c for c in resp.json()["components"] if c["code"] == "BASIC")
    assert {k: basic[k] for k in comps[0] if k in basic} == {
        k: v for k, v in comps[0].items() if k != "value"
    } | {"value": basic["value"]}
    special = next(c for c in resp.json()["components"] if c["code"] == "SPECIAL")
    assert (special["in_pf_wage"], special["in_esi_wage"], special["is_prorated"]) == (
        False,
        True,
        True,
    )
    assert special["rounding"] == "cent" and special["payslip_name"] is None

    assert (
        _new_structure(client, company_a, components=_components(is_prorated=False)).status_code
        == 400
    )
    assert (
        _new_structure(
            client, company_a, components=_components(rounding="unit_nearest")
        ).status_code
        == 400
    )
    deduction = {
        "code": "LOAN",
        "name": "Loan",
        "type": "deduction",
        "calculation_type": "fixed",
        "value": "100",
        "in_pf_wage": True,
    }
    assert (
        _new_structure(client, company_a, components=[*_components(), deduction]).status_code == 400
    )
    assert (
        _new_structure(
            client, company_a, components=[{**_components()[0], "rounding": "banker"}]
        ).status_code
        == 422
    )


# --------------------------------------------------------------------- S2


def test_S2_structure_scope_saved_and_checked(client, db: Session, company_a, company_b):
    loc = _location(db, company_a.company_id, "Gujarat")
    dept = _dept(client, company_a)
    emp = _create_employee(client, company_a.hr_headers)
    group = _group(client, company_a, emp["id"])
    resp = _new_structure(
        client,
        company_a,
        location_ids=[loc, loc],  # a repeat is kept once
        department_ids=[dept],
        group_ids=[group],
        restrict_to_scope=True,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert (body["location_ids"], body["department_ids"], body["group_ids"]) == (
        [loc],
        [dept],
        [group],
    )
    assert body["restrict_to_scope"] is True
    listed = client.get(STRUCT, headers=company_a.hr_headers).json()["items"]
    assert next(s for s in listed if s["id"] == body["id"])["location_ids"] == [loc]

    other_dept = _dept(client, company_b)
    for field, value in (
        ("department_ids", [other_dept]),
        ("location_ids", [str(uuid.uuid4())]),
        ("group_ids", [str(uuid.uuid4())]),
    ):
        refused = _new_structure(client, company_a, **{field: value})
        assert refused.status_code == 422, (field, refused.text)
        changed = client.put(
            f"{STRUCT}/{body['id']}", headers=company_a.hr_headers, json={field: value}
        )
        assert changed.status_code == 422, (field, changed.text)
    cleared = client.put(
        f"{STRUCT}/{body['id']}",
        headers=company_a.hr_headers,
        json={"location_ids": [], "restrict_to_scope": False},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["location_ids"] == [] and cleared.json()["department_ids"] == [dept]


# --------------------------------------------------------------------- S3


def test_S3_restricted_structure_and_suggestions(client, db: Session, company_a, company_b):
    loc = _location(db, company_a.company_id, "Gujarat")
    dept = _dept(client, company_a)
    inside = _create_employee(client, company_a.hr_headers, location_id=loc, department_id=dept)
    outside = _create_employee(client, company_a.hr_headers)
    narrow = _new_structure(
        client, company_a, location_ids=[loc], department_ids=[dept], restrict_to_scope=True
    ).json()
    wide = _new_structure(client, company_a, location_ids=[loc]).json()
    anyone = _new_structure(client, company_a).json()

    refused = _assign(client, company_a, outside["id"], narrow["id"])
    assert refused.status_code == 422, refused.text
    assert refused.json()["error"]["details"]["field"] == "structure_id"
    assert _assign(client, company_a, inside["id"], narrow["id"]).status_code == 201
    # Not restricted: the scope only ranks the suggestions, it never refuses.
    assert _assign(client, company_a, outside["id"], wide["id"]).status_code == 201

    url = f"{STRUCT}/for-employee"
    got = client.get(f"{url}/{inside['id']}", headers=company_a.hr_headers)
    assert got.status_code == 200, got.text
    order = [s["id"] for s in got.json()]
    assert order.index(narrow["id"]) < order.index(wide["id"]) < order.index(anyone["id"])
    assert got.json()[0]["matched_on"] == ["location", "department"]
    outside_ids = [
        s["id"] for s in client.get(f"{url}/{outside['id']}", headers=company_a.hr_headers).json()
    ]
    # Limited to its scope: not offered. Not limited: offered after the ones that fit.
    assert narrow["id"] not in outside_ids
    assert outside_ids.index(anyone["id"]) < outside_ids.index(wide["id"])
    shown = {s["id"]: s["fits"] for s in got.json()}
    assert shown[narrow["id"]] is True
    assert client.get(f"{url}/{outside['id']}", headers=company_b.hr_headers).status_code == 404
    assert (
        client.get(f"{url}/{inside['id']}", headers=company_a.employee_headers).status_code == 403
    )


# --------------------------------------------------------------------- S4


def test_S4_statutory_pt_by_location_settings(client, company_a):
    resp = client.put(
        CONFIG,
        headers=company_a.hr_headers,
        json={
            "pt_enabled": True,
            "pt_state": None,
            "pt_state_source": "work_location",
            "pt_exempt_states": ["haryana", "Haryana"],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["pt_state_source"] == "work_location"
    assert body["pt_exempt_states"] == [NO_PT_STATE]
    bad = client.put(CONFIG, headers=company_a.hr_headers, json={"pt_exempt_states": ["Atlantis"]})
    assert bad.status_code == 422
    # Back to one company state: a state is then needed again.
    back = client.put(CONFIG, headers=company_a.hr_headers, json={"pt_state_source": "company"})
    assert back.status_code == 422
    assert (
        client.put(
            CONFIG, headers=company_a.hr_headers, json={"pt_state_source": "region"}
        ).status_code
        == 422
    )


# --------------------------------------------------------------------- S5 / S6


def _by_location(client, ctx, fallback: str | None = "Gujarat") -> None:
    resp = client.put(
        CONFIG,
        headers=ctx.hr_headers,
        json={
            "pt_enabled": True,
            "pt_state": fallback,
            "pt_state_source": "work_location",
            "pt_exempt_states": [NO_PT_STATE],
        },
    )
    assert resp.status_code == 200, resp.text


def _staff_at(client, db, ctx, structure: str, location: str | None) -> str:
    emp = _staff(client, db, ctx, structure)
    if location is not None:
        resp = client.put(
            f"/api/v1/employees/{emp['id']}",
            headers=ctx.hr_headers,
            json={"location_id": location},
        )
        assert resp.status_code == 200, resp.text
    return emp["id"]


def test_S5_pt_by_work_location(client, db: Session, company_a):
    _extra_state_slab(db)
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    _by_location(client, company_a)
    extra = _staff_at(
        client, db, company_a, structure, _location(db, company_a.company_id, EXTRA_STATE.lower())
    )
    none = _staff_at(
        client, db, company_a, structure, _location(db, company_a.company_id, NO_PT_STATE)
    )
    fallback = _staff_at(client, db, company_a, structure, None)
    for emp in (extra, none, fallback):
        _fill(db, company_a, emp, year, month)
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    run_id = run.json()["id"]
    assert _pt(_item(client, company_a, run_id, extra)) == EXTRA_PT
    assert _pt(_item(client, company_a, run_id, none)) is None
    assert _pt(_item(client, company_a, run_id, fallback)) == Decimal("200.00")  # Gujarat


def test_S6_state_without_slabs_stops_the_run(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    _by_location(client, company_a)
    emp = _staff_at(
        client, db, company_a, structure, _location(db, company_a.company_id, UNLISTED_SLABS_STATE)
    )
    _fill(db, company_a, emp, year, month)
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 409, run.text
    assert UNLISTED_SLABS_STATE in run.json()["error"]["message"]


# --------------------------------------------------------------------- S7


def test_S7_pay_date(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    run = _post_run(client, company_a.hr_headers, year, month).json()
    last_weekday = max(d for d in _days_of(year, month) if d.isoweekday() < 6)
    assert run["pay_date"] == last_weekday.isoformat()
    assert client.delete(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).status_code in (
        200,
        204,
    )

    _settings(client, company_a, pay_day_rule="day_of_next_month", pay_day_of_month=7)
    again = _post_run(client, company_a.hr_headers, year, month).json()
    nxt = date(year + (month == 12), month % 12 + 1, 7)
    assert again["pay_date"] == nxt.isoformat()
    bad = client.put(
        SETTINGS,
        headers=company_a.hr_headers,
        json={"values": {"payroll.pay_day_of_month": 31}},
    )
    assert bad.status_code == 422


# --------------------------------------------------------------------- S8


def test_S8_attendance_cutoff(client, db: Session, company_a):
    m_year, m_month = _month_back(2)
    n_year, n_month = _month_back(1)
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    late = max(
        d for d in _days_of(m_year, m_month) if d.isoweekday() < 6 and d.day > 20
    )  # a weekday after the cut-off
    _fill(db, company_a, emp["id"], m_year, m_month, skip={late})
    _fill(db, company_a, emp["id"], n_year, n_month)

    first = _post_run(client, company_a.hr_headers, m_year, m_month).json()
    assert Decimal(str(_item(client, company_a, first["id"], emp["id"])["lop_days"])) == 1
    client.delete(f"{RUNS}/{first['id']}", headers=company_a.hr_headers)

    _settings(client, company_a, attendance_cutoff_day=20, lop_correction_months=0)
    run = _post_run(client, company_a.hr_headers, m_year, m_month).json()
    assert Decimal(str(_item(client, company_a, run["id"], emp["id"])["lop_days"])) == 0
    approver, _ = _extra_user(db, company_a.company_id, UserRole.hr_admin)
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=approver).status_code == 200

    lines = client.post(
        f"{ADJ}/work-out", headers=company_a.hr_headers, json={"year": n_year, "month": n_month}
    )
    assert lines.status_code == 200, lines.text
    corrections = [r for r in lines.json() if r["auto_source"] == "lop_correction"]
    assert len(corrections) == 1 and corrections[0]["kind"] == "deduction"
    assert Decimal(str(corrections[0]["lop_delta"])) == 1


# --------------------------------------------------------------------- S9


def test_S9_payslip_name_and_taxable_gross(client, db: Session, company_a):
    year, month = _month_back()
    comps = _components()
    comps[0]["payslip_name"] = "Basic salary"
    comps.insert(
        1,
        {
            "code": "FOOD",
            "name": "Meal card",
            "type": "earning",
            "calculation_type": "fixed",
            "value": "2000.00",
            "is_taxable": False,
            "display_order": 2,
        },
    )
    structure = client.post(
        STRUCT, headers=company_a.hr_headers, json={"name": "Named", "components": comps}
    ).json()["id"]
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    run = _post_run(client, company_a.hr_headers, year, month).json()
    item = _item(client, company_a, run["id"], emp["id"])
    names = {e["code"]: e["name"] for e in item["earnings_json"]}
    assert names["BASIC"] == "Basic salary"
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    from app.modules.payroll.models import PayrollItem

    row = db.get(PayrollItem, uuid.UUID(item["id"]))
    assert row is not None
    assert row.taxable_gross == row.gross_salary - Decimal("2000.00")
