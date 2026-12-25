# ruff: noqa: F811
"""Payroll package 44: statutory registration numbers.

S1  HR records the employer's numbers on the statutory settings (India: TAN, PF
    establishment code, ESI employer code, plus the TDS circle and the tax deductor);
    each is upper-cased, checked against the country's format and audited by field name
    only.
S2  A number in the wrong format is 422 naming the field, and nothing is saved; a number
    the company's country does not have is refused.
S3  HR records an employee's numbers (India: UAN, PF member ID, ESI IP number); each is
    checked against the country's format, null clears it, audited by field name only.
S4  One number belongs to one employee: the same UAN, PF member ID or ESI IP number on a
    second employee of the company is 409.
S5  The employee reads their own numbers; HR reads anyone's; someone without company-wide
    payroll statements cannot read another employee's; changing them is HR-only.
S6  Another company's employee is 404 for reading and for changing; RLS keeps each
    company's rows apart.
S7  The payslip prints the numbers the employee has when the template shows them (on by
    default) and none when it is switched off.
S8  Every new limited route answers 429 past its limit.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.payroll_packs import employee_id_problem, employer_id_problem
from app.core.rate_limit import limiter
from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (  # noqa: F401
    _fill,
    _filled_world,
    _make_run,
    _seed_statutory,
    _staff,
    _structure,
    world,
)
from tests.rules.test_43_payroll_documents import (  # noqa: F401
    TPL,
    _as_issued_before_the_freeze,
    _detail,
    _my_payslip_id,
    _released,
    capture,
)

CONFIG = "/api/v1/payroll/statutory-config"
IDS = "/api/v1/payroll/statutory-ids"
PAYSLIPS = "/api/v1/payroll/payslips"

EMPLOYER = {
    "tan_number": "pnea12345b",
    "pf_establishment_code": "MHBAN0012345000",
    "esi_employer_code": "31000123450001001",
    "tds_circle": "  Ward 1(2), Pune ",
    "deductor_name": "Priya Shah",
    "deductor_designation": "Finance Manager",
}


def _audits(db: Session, ctx: TenantContext, action: str) -> list[AuditLog]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.company_id == ctx.company_id, AuditLog.action == action)
        )
    )


def _set_ids(client: TestClient, headers: dict[str, str], employee_id: str, **values: Any):
    return client.put(f"{IDS}/{employee_id}", headers=headers, json=values)


def _values(resp_json: dict[str, Any]) -> dict[str, Any]:
    return {f["key"]: f["value"] for f in resp_json["fields"]}


# --- S1 / S2: the employer's numbers ----------------------------------------------------


def test_S1_hr_records_the_employers_numbers(client, db, world) -> None:
    resp = client.put(CONFIG, headers=world["hr1"], json=EMPLOYER)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tan_number"] == "PNEA12345B", "S1: upper-cased"
    assert body["pf_establishment_code"] == "MHBAN0012345000"
    assert body["esi_employer_code"] == "31000123450001001"
    assert body["tds_circle"] == "Ward 1(2), Pune", "S1: trimmed"
    assert body["deductor_name"] == "Priya Shah"
    assert body["deductor_designation"] == "Finance Manager"
    labels = {f["key"]: f["label"] for f in body["employer_id_fields"]}
    assert labels == {
        "tan_number": "TAN",
        "pf_establishment_code": "PF establishment code",
        "esi_employer_code": "ESI employer code",
    }, "S1: the country's numbers and their names come with the settings"
    again = client.get(CONFIG, headers=world["hr1"]).json()
    assert again["tan_number"] == "PNEA12345B", "S1: stored"
    rows = _audits(db, world["ctx"], "STATUTORY_CONFIG_UPDATED")
    assert rows, "S1: audited"
    details = rows[-1].details
    assert "tan_number" in details["fields"]
    assert "PNEA12345B" not in str(details) and "Priya" not in str(details), (
        "S1: the audit names fields, never values"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("tan_number", "PNEA1234B"),
        ("tan_number", "12345PNEAB"),
        ("pf_establishment_code", "MH/BAN/12"),
        ("esi_employer_code", "3100012345000100"),
        ("esi_employer_code", "3100012345000100A"),
        ("tds_circle", "x" * 101),
        ("deductor_name", "x" * 101),
    ],
)
def test_S2_a_wrong_format_is_refused_and_nothing_is_saved(
    client, world, field: str, value: str
) -> None:
    resp = client.put(CONFIG, headers=world["hr1"], json={field: value})
    assert resp.status_code == 422, resp.text
    assert field in resp.text, "S2: the refusal names the field"
    assert client.get(CONFIG, headers=world["hr1"]).json().get(field) in (None, ""), (
        "S2: nothing saved"
    )


def test_S2_a_country_without_the_number_refuses_it() -> None:
    assert employer_id_problem("IN", "tan_number", "PNEA12345B") is None
    assert employer_id_problem("AE", "tan_number", "PNEA12345B"), "S2: the UAE has no TAN: refused"
    assert employee_id_problem("AE", "uan", "100200300400"), "S2: the UAE has no UAN"
    assert employee_id_problem("IN", "uan", "100200300400") is None


def test_S2_the_employer_numbers_can_be_cleared(client, world) -> None:
    client.put(CONFIG, headers=world["hr1"], json=EMPLOYER)
    resp = client.put(CONFIG, headers=world["hr1"], json={"tan_number": None, "tds_circle": ""})
    assert resp.status_code == 200, resp.text
    assert resp.json()["tan_number"] is None
    assert resp.json()["tds_circle"] is None


# --- S3 / S4: the employee's numbers ----------------------------------------------------


def test_S3_hr_records_an_employees_numbers(client, db, world) -> None:
    emp = world["emp"]
    resp = _set_ids(
        client,
        world["hr1"],
        emp["id"],
        uan="100200300400",
        pf_member_id="mhban00123450000001234",
        esi_ip_number="3100123456",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert _values(body) == {
        "uan": "100200300400",
        "pf_member_id": "MHBAN00123450000001234",
        "esi_ip_number": "3100123456",
    }
    assert [f["label"] for f in body["fields"]] == ["UAN", "PF member ID", "ESI IP number"]
    rows = _audits(db, world["ctx"], "EMPLOYEE_STATUTORY_IDS_UPDATED")
    assert rows and rows[-1].details["fields"] == ["esi_ip_number", "pf_member_id", "uan"]
    assert "100200300400" not in str(rows[-1].details), "S3: field names only"

    cleared = _set_ids(client, world["hr1"], emp["id"], esi_ip_number=None)
    assert cleared.status_code == 200, cleared.text
    assert _values(cleared.json())["esi_ip_number"] is None, "S3: null clears"
    assert _values(cleared.json())["uan"] == "100200300400", "S3: others untouched"


@pytest.mark.parametrize(
    "field,value",
    [
        ("uan", "10020030040"),
        ("uan", "1002003004001"),
        ("uan", "10020030040A"),
        ("esi_ip_number", "310012345"),
        ("pf_member_id", "MH/BAN/1"),
    ],
)
def test_S3_a_wrong_employee_number_is_refused(client, world, field: str, value: str) -> None:
    resp = _set_ids(client, world["hr1"], world["emp"]["id"], **{field: value})
    assert resp.status_code == 422, resp.text
    assert field in resp.text
    got = client.get(f"{IDS}/{world['emp']['id']}", headers=world["hr1"]).json()
    assert _values(got)[field] is None, "S3: nothing saved"


def test_S3_an_unknown_field_is_refused(client, world) -> None:
    resp = _set_ids(client, world["hr1"], world["emp"]["id"], aadhaar="123412341234")
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "field,value",
    [
        ("uan", "100200300401"),
        ("pf_member_id", "MHBAN00123450000009999"),
        ("esi_ip_number", "3100999999"),
    ],
)
def test_S4_one_number_belongs_to_one_employee(client, world, field: str, value: str) -> None:
    first = _set_ids(client, world["hr1"], world["emp"]["id"], **{field: value})
    assert first.status_code == 200, first.text
    second = _set_ids(client, world["hr1"], world["manager"]["id"], **{field: value})
    assert second.status_code == 409, second.text
    assert value not in second.text, "S4: the refusal never echoes the number"
    again = _set_ids(client, world["hr1"], world["emp"]["id"], **{field: value})
    assert again.status_code == 200, "S4: saving an employee's own number again is fine"


# --- S5 / S6: who reads and changes them -------------------------------------------------


def test_S5_the_employee_reads_their_own_and_hr_anyones(client, world) -> None:
    _set_ids(client, world["hr1"], world["emp"]["id"], uan="100200300400")
    mine = client.get(f"{IDS}/me", headers=world["emp"]["h"])
    assert mine.status_code == 200, mine.text
    assert _values(mine.json())["uan"] == "100200300400"
    assert mine.json()["employee_id"] == world["emp"]["id"]
    hr = client.get(f"{IDS}/{world['emp']['id']}", headers=world["hr1"])
    assert hr.status_code == 200 and _values(hr.json())["uan"] == "100200300400"


@pytest.mark.parametrize("who", ["emp", "manager"])
def test_S5_others_cannot_read_or_change_anothers(client, world, who: str) -> None:
    other = world["manager" if who == "emp" else "emp"]["id"]
    headers = world[who]["h"]
    assert client.get(f"{IDS}/{other}", headers=headers).status_code in (403, 404)
    resp = _set_ids(client, headers, other, uan="100200300400")
    assert resp.status_code == 403, resp.text
    own = _set_ids(client, headers, world[who]["id"], uan="100200300400")
    assert own.status_code == 403, "S5: an employee cannot change their own numbers"


def test_S6_another_companys_employee_is_404(client, db, world, company_b) -> None:
    structure_b = _structure(client, company_b.hr_headers)
    emp_b = _staff(client, db, company_b, structure_b)
    assert client.get(f"{IDS}/{emp_b['id']}", headers=world["hr1"]).status_code == 404
    resp = _set_ids(client, world["hr1"], emp_b["id"], uan="100200300499")
    assert resp.status_code == 404, resp.text
    assert client.get(f"{IDS}/{uuid.uuid4()}", headers=world["hr1"]).status_code == 404
    # The same number may be used in another company: uniqueness is per company.
    _set_ids(client, company_b.hr_headers, emp_b["id"], uan="100200300499")
    ok = _set_ids(client, world["hr1"], world["emp"]["id"], uan="100200300499")
    assert ok.status_code == 200, ok.text


# --- S7: the payslip ---------------------------------------------------------------------


def test_S7_the_payslip_prints_the_numbers_when_shown(client, db, world, capture) -> None:
    _set_ids(
        client,
        world["hr1"],
        world["emp"]["id"],
        uan="100200300400",
        esi_ip_number="3100123456",
    )
    _filled_world(db, world)
    _released(client, world, world["year"], world["month"])
    item_id = _my_payslip_id(client, world, world["year"], world["month"])

    client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=world["emp"]["h"])
    details = _detail(capture.last["doc"])
    assert details["UAN"] == "100200300400", "S7: shown by default"
    assert details["ESI IP number"] == "3100123456"
    assert "PF member ID" not in details, "S7: a number the employee lacks is left out"

    _as_issued_before_the_freeze(db, world["ctx"], item_id)
    client.put(f"{TPL}/payslip/standard", headers=world["hr1"], json={"show_statutory_ids": False})
    client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=world["emp"]["h"])
    details = _detail(capture.last["doc"])
    assert "UAN" not in details and "ESI IP number" not in details


# --- S8: rate limits ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "method,path,limit",
    [("GET", "/me", 60), ("GET", "/{id}", 60), ("PUT", "/{id}", 30)],
)
def test_S8_rate_limited(client, world, limits_on, method: str, path: str, limit: int) -> None:
    url = IDS + path.replace("{id}", world["emp"]["id"])
    headers = world["emp"]["h"] if path == "/me" else world["hr1"]
    kwargs: dict[str, Any] = {"headers": headers}
    if method == "PUT":
        kwargs["json"] = {}
    limiter.reset()
    codes = [client.request(method, url, **kwargs).status_code for _ in range(limit + 1)]
    assert 429 not in codes[:limit], f"S8: {method} {path} limited too early: {codes}"
    assert codes[limit] == 429, f"S8: {method} {path} must answer 429 after {limit}"


def test_S6_rls_keeps_each_companys_numbers_apart(client, db, world, company_b) -> None:
    """Rule 2: the new tenant table is isolated at the database too."""
    from app.modules.payroll.models import EmployeeStatutoryIds

    resp = _set_ids(client, world["hr1"], world["emp"]["id"], uan="100200300455")
    assert resp.status_code == 200, resp.text
    bind_tenant_to_session(db, company_id=world["ctx"].company_id, is_platform_admin=False)
    db.expire_all()
    assert len(list(db.scalars(select(EmployeeStatutoryIds)))) == 1
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.expire_all()
    assert list(db.scalars(select(EmployeeStatutoryIds))) == [], "S6: RLS hides A's rows"
