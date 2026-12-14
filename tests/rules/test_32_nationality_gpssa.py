"""Work prompt 32 — nationality on the employee, and GPSSA for the UAE.

N1  Nationality saves, reads back, and a value not in the country list is refused (422).
N2  An employee reads their own nationality; someone whose reach does not cover that
    employee cannot (404, the same as a missing one); another company gets 404.
N3  The employee import takes a good code and fails a bad one on that row only.
G1  An AE company with GPSSA on gives a national a GPSSA line, priced from the seeded row.
G2  The same company gives an employee of another nationality no GPSSA line.
G3  GPSSA on and an employee with no nationality: the run is refused, naming the field and
    the employee, and nothing of the run is kept (Part B.5: a missing nationality is never
    read as "not a national").
G4  GPSSA never reaches an India company, even with a stored switch saying on, and India's
    figures are unchanged to the paisa (the WP27 pins).
G5  GPSSA on with no rate row in force: the same clear 409 EPF gives, naming the scheme and
    the date.
C1  The statutory settings of an AE company offer the GPSSA switch and nothing Indian.
"""

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.payroll.models import PayrollRun, StatutoryConfig, StatutoryRate
from tests.date_helpers import default_company_today
from tests.rules.test_5_4_payroll_runs import _filled_world, _make_run, _post_run
from tests.rules.test_5_4_payroll_runs import _seed_statutory as _seed_statutory
from tests.rules.test_5_4_payroll_runs import world as world
from tests.rules.test_27_second_country import (
    INDIAN_CODES,
    PINNED_INDIA,
    PINNED_INDIA_LINES,
    STATUTORY,
    _codes,
    _items,
)
from tests.rules.test_27_second_country import ae as ae

EMPLOYEES = "/api/v1/employees"


def _nationality(client, headers: dict[str, str], emp_id: str):
    return client.get(f"{EMPLOYEES}/{emp_id}/nationality", headers=headers)


def _set_nationality(client, headers: dict[str, str], emp_id: str, code: str | None):
    return client.put(f"{EMPLOYEES}/{emp_id}", headers=headers, json={"nationality": code})


def _gpssa_on(client, w: dict[str, Any]) -> None:
    resp = client.put(STATUTORY, headers=w["hr1"], json={"scheme_switches": {"gpssa": True}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["scheme_switches"] == {"gpssa": True}


def _gpssa_row(db: Session, on: date) -> StatutoryRate:
    row = db.scalar(
        select(StatutoryRate).where(
            StatutoryRate.country == "AE",
            StatutoryRate.scheme == "gpssa",
            StatutoryRate.effective_from <= on,
            StatutoryRate.deleted_at.is_(None),
        )
    )
    assert row is not None, "the seed must hold a GPSSA row for the UAE"
    return row


def _lines(item) -> dict[str, Decimal]:
    return {
        str(line["code"]): Decimal(str(line["amount"]))
        for line in [*(item.deductions_json or []), *(item.employer_contributions_json or [])]
    }


# ------------------------------------------------------------------- N


def test_N1_nationality_saves_reads_back_and_refuses_a_value_not_in_the_list(client, db, world):
    emp_id = world["emp"]["id"]
    assert _nationality(client, world["hr1"], emp_id).json()["nationality"] is None
    ok = _set_nationality(client, world["hr1"], emp_id, "ae")
    assert ok.status_code == 200, ok.text
    assert "nationality" not in ok.json()  # never added to a response others can read
    back = _nationality(client, world["hr1"], emp_id)
    assert back.status_code == 200, back.text
    assert back.json()["nationality"] == "AE"
    assert back.json()["nationality_name"] == "United Arab Emirates"
    # Any country in the list, not only the ones with regional data.
    assert _set_nationality(client, world["hr1"], emp_id, "PK").status_code == 200
    assert _nationality(client, world["hr1"], emp_id).json()["nationality"] == "PK"

    for bad in ("XX", "UAE", "Emirati", "1"):
        refused = _set_nationality(client, world["hr1"], emp_id, bad)
        assert refused.status_code == 422, (bad, refused.text)
        assert bad not in refused.json()["error"]["message"]
    assert _nationality(client, world["hr1"], emp_id).json()["nationality"] == "PK"

    # The options come from the same list the backend checks against.
    options = client.get(f"{EMPLOYEES}/nationality-options", headers=world["hr1"]).json()
    codes = {o["code"] for o in options}
    assert {"AE", "IN", "PK", "PH", "GB"} <= codes and "XX" not in codes

    # Cleared again.
    assert _set_nationality(client, world["hr1"], emp_id, None).status_code == 200
    assert _nationality(client, world["hr1"], emp_id).json()["nationality"] is None


def test_N1b_the_audit_row_holds_no_nationality(client, db, world):
    from app.modules.platform.models import AuditLog

    emp_id = world["emp"]["id"]
    assert _set_nationality(client, world["hr1"], emp_id, "AE").status_code == 200
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    rows = db.scalars(
        select(AuditLog).where(
            AuditLog.entity_id == uuid.UUID(emp_id), AuditLog.action == "EMPLOYEE_UPDATED"
        )
    ).all()
    assert rows
    for row in rows:
        assert "AE" not in str(row.details), row.details


def test_N2_own_reads_others_out_of_reach_get_404(client, db, world, company_b):
    emp, other = world["emp"], world["manager"]  # `manager` is not emp's manager
    assert _set_nationality(client, world["hr1"], emp["id"], "AE").status_code == 200

    own = _nationality(client, emp["h"], emp["id"])
    assert own.status_code == 200, own.text
    assert own.json()["nationality"] == "AE"

    peer = _nationality(client, other["h"], emp["id"])
    assert peer.status_code == 404, peer.text
    assert "AE" not in peer.text

    foreign = _nationality(client, company_b.hr_headers, emp["id"])
    assert foreign.status_code == 404, foreign.text
    missing = _nationality(client, world["hr1"], str(uuid.uuid4()))
    assert missing.status_code == 404
    assert foreign.json()["error"]["message"] == missing.json()["error"]["message"]

    # A non-HR caller cannot set it, even on themselves.
    self_set = _set_nationality(client, emp["h"], emp["id"], "IN")
    assert self_set.status_code == 403, self_set.text


def test_N3_import_takes_a_good_code_and_fails_a_bad_row_alone(client, db, world):
    forms = client.get("/api/v1/imports/forms", headers=world["hr1"]).json()
    columns = {c["name"]: c for c in next(f for f in forms if f["key"] == "employees")["columns"]}
    assert columns["nationality"]["required"] is False
    assert columns["nationality"]["example"]

    today = default_company_today().isoformat()
    good, bad, plain = (f"{uuid.uuid4().hex[:10]}@example.com" for _ in range(3))
    body = (
        "first_name,email,hire_date,nationality\n"
        f"Good,{good},{today},ae\n"
        f"Bad,{bad},{today},Narnia\n"
        f"Plain,{plain},{today},\n"
    )
    resp = client.post(
        "/api/v1/imports/employees",
        headers=world["hr1"],
        files={"file": ("e.csv", body.encode(), "text/csv")},
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["imported"] == 2, result
    assert [f["row"] for f in result["failed"]] == [3], result
    message = " ".join(result["failed"][0]["errors"])
    assert "nationality" in message.lower() and "Narnia" not in message

    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    stored = dict(
        db.execute(
            select(Employee.email, Employee.nationality).where(Employee.email.in_([good, plain]))
        ).all()
    )
    assert stored == {good: "AE", plain: None}
    assert db.scalar(select(Employee.id).where(Employee.email == bad)) is None


# ------------------------------------------------------------------- G


def test_C1_an_AE_company_is_offered_the_gpssa_switch_and_nothing_indian(client, db, ae):
    body = client.get(STATUTORY, headers=ae["hr1"]).json()
    assert body["offered_schemes"] == ["eosb", "gpssa"]
    assert body["scheme_switches"] == {"gpssa": False}  # the company switches it on
    assert "GPSSA" in body["scheme_labels"]["gpssa"]
    for switch in ("pf_enabled", "esi_enabled", "pt_enabled", "lwf_enabled", "tds_enabled"):
        assert body[switch] is False
    refused = client.put(STATUTORY, headers=ae["hr1"], json={"scheme_switches": {"epf": True}})
    assert refused.status_code == 422, refused.text
    assert "United Arab Emirates" in refused.json()["error"]["message"]


def test_G1_a_national_gets_a_gpssa_line_priced_from_the_seeded_row(client, db, ae):
    _gpssa_on(client, ae)
    for who in ("emp", "manager"):
        assert _set_nationality(client, ae["hr1"], ae[who]["id"], "AE").status_code == 200
    _filled_world(db, ae)
    run = _make_run(client, ae["hr1"], ae["year"], ae["month"])
    row = _gpssa_row(db, date(ae["year"], ae["month"], 1))
    items = _items(db, ae["ctx"], run["id"])
    assert len(items) == 2
    for item in items:
        assert not (_codes(item) & INDIAN_CODES)
        wage = min(item.gross_salary, row.wage_ceiling)
        cent = Decimal("0.01")
        ee = (wage * row.employee_rate / 100).quantize(cent, rounding=ROUND_HALF_UP)
        er = (wage * row.employer_rate / 100).quantize(cent, rounding=ROUND_HALF_UP)
        lines = _lines(item)
        assert lines["GPSSA_EE"] == ee > 0, lines
        assert lines["GPSSA_ER"] == er > 0, lines
        assert item.total_deductions == ee
        assert item.net_salary == item.gross_salary - ee


def test_G2_another_nationality_gets_no_gpssa_line(client, db, ae):
    _gpssa_on(client, ae)
    assert _set_nationality(client, ae["hr1"], ae["emp"]["id"], "IN").status_code == 200
    assert _set_nationality(client, ae["hr1"], ae["manager"]["id"], "AE").status_code == 200
    _filled_world(db, ae)
    run = _make_run(client, ae["hr1"], ae["year"], ae["month"])
    by_emp = {str(i.employee_id): i for i in _items(db, ae["ctx"], run["id"])}
    expat, national = by_emp[ae["emp"]["id"]], by_emp[ae["manager"]["id"]]
    assert not ({"GPSSA_EE", "GPSSA_ER"} & _codes(expat)), _codes(expat)
    assert expat.total_deductions == Decimal("0.00")
    assert {"GPSSA_EE", "GPSSA_ER"} <= _codes(national)


def test_G3_a_missing_nationality_refuses_the_run_by_name(client, db, ae):
    _gpssa_on(client, ae)
    assert _set_nationality(client, ae["hr1"], ae["manager"]["id"], "AE").status_code == 200
    _filled_world(db, ae)
    resp = _post_run(client, ae["hr1"], ae["year"], ae["month"])
    assert resp.status_code == 422, resp.text
    message = resp.json()["error"]["message"]
    assert "nationality" in message.lower() and "GPSSA" in message
    bind_tenant_to_session(db, company_id=ae["ctx"].company_id, is_platform_admin=False)
    code = db.scalar(
        select(Employee.employee_code).where(Employee.id == uuid.UUID(ae["emp"]["id"]))
    )
    assert code and code in message
    manager_code = db.scalar(
        select(Employee.employee_code).where(Employee.id == uuid.UUID(ae["manager"]["id"]))
    )
    assert manager_code not in message
    assert (
        db.scalar(select(PayrollRun.id).where(PayrollRun.company_id == ae["ctx"].company_id))
        is None
    )

    # With GPSSA off the same employees run as before.
    off = client.put(STATUTORY, headers=ae["hr1"], json={"scheme_switches": {"gpssa": False}})
    assert off.status_code == 200
    assert _post_run(client, ae["hr1"], ae["year"], ae["month"]).status_code == 202


def test_G4_gpssa_never_reaches_india_and_india_is_unchanged(client, db, world):
    refused = client.put(STATUTORY, headers=world["hr1"], json={"scheme_switches": {"gpssa": True}})
    assert refused.status_code == 422, refused.text
    assert "India" in refused.json()["error"]["message"]
    client.get(STATUTORY, headers=world["hr1"])  # the row exists
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    db.execute(
        update(StatutoryConfig)
        .where(StatutoryConfig.company_id == world["ctx"].company_id)
        .values(scheme_switches={"gpssa": True})
    )
    db.commit()
    for who in ("emp", "manager"):
        assert _set_nationality(client, world["hr1"], world[who]["id"], "IN").status_code == 200
    assert client.get(STATUTORY, headers=world["hr1"]).json()["scheme_switches"] == {}

    _filled_world(db, world)
    run = _make_run(client, world["hr1"], world["year"], world["month"])
    items = _items(db, world["ctx"], run["id"])
    for item in items:
        assert not ({"GPSSA_EE", "GPSSA_ER"} & _codes(item))
    item = next(i for i in items if str(i.employee_id) == world["emp"]["id"])
    assert (item.gross_salary, item.total_deductions, item.net_salary) == PINNED_INDIA
    lines = (
        sorted((d["code"], d["amount"]) for d in item.deductions_json),
        sorted((d["code"], d["amount"]) for d in (item.employer_contributions_json or [])),
    )
    assert lines == PINNED_INDIA_LINES, lines


def test_G5_no_gpssa_row_in_force_gives_the_epf_style_409(client, db, ae):
    _gpssa_on(client, ae)
    for who in ("emp", "manager"):
        assert _set_nationality(client, ae["hr1"], ae[who]["id"], "AE").status_code == 200
    first = date(ae["year"], ae["month"], 1)
    db.execute(
        update(StatutoryRate)
        .where(StatutoryRate.country == "AE", StatutoryRate.scheme == "gpssa")
        .values(deleted_at=StatutoryRate.created_at)
    )
    db.commit()
    _filled_world(db, ae)
    resp = _post_run(client, ae["hr1"], ae["year"], ae["month"])
    assert resp.status_code == 409, resp.text
    message = resp.json()["error"]["message"]
    assert message.startswith("No GPSSA rate is in force on"), message
    assert str(first) in message
