"""Package 8.1 — the payroll run gate.

G1  The readiness check lists every check with its severity; a company with nothing
    open is ready.
G2  A pending leave in the month blocks a run (409 naming the check) and is listed with
    the employee; set to warn, the same run goes ahead.
G3  The month's attendance settlement is asked for only when the company has attendance
    policies; settling clears it.
G4  Warnings (an exit without full and final, an employee without a salary) are listed
    but never block; a check set to off is not looked at.
G5  HR level only.

The month is computed from utcnow() (a run is only for a completed month).
"""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.hr.models import Employee, ResignationStatus
from app.modules.time_leave.models import Leave, LeaveStatus, LeaveType
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _days_of,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

URL = "/api/v1/payroll/runs/readiness"
SETTINGS = "/api/v1/companies/me/settings"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _readiness(client: TestClient, ctx: TenantContext, year: int, month: int) -> dict:
    resp = client.get(f"{URL}?month={month}&year={year}", headers=ctx.hr_headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _check(body: dict, key: str) -> dict:
    return next(c for c in body["checks"] if c["key"] == key)


def _gate(client: TestClient, ctx: TenantContext, **values: str) -> None:
    resp = client.put(
        SETTINGS,
        headers=ctx.hr_headers,
        json={"values": {f"payroll.gate_{k}": v for k, v in values.items()}},
    )
    assert resp.status_code == 200, resp.text


def _pending_leave(db: Session, ctx: TenantContext, emp_id: str, year: int, month: int) -> None:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    lt = LeaveType(
        company_id=ctx.company_id,
        name=f"Casual {uuid.uuid4().hex[:4]}",
        code=f"C{uuid.uuid4().hex[:4]}",
        annual_allowance=Decimal("12"),
    )
    db.add(lt)
    db.flush()
    day = _days_of(year, month)[10]
    db.add(
        Leave(
            company_id=ctx.company_id,
            employee_id=uuid.UUID(emp_id),
            leave_type_id=lt.id,
            start_date=day,
            end_date=day,
            total_days=Decimal("1"),
            reason="x",
            status=LeaveStatus.pending,
        )
    )
    db.commit()


def test_G1_every_check_listed(client, company_a):
    year, month = _month_back()
    body = _readiness(client, company_a, year, month)
    assert body["ready"] is True
    severities = {c["key"]: c["severity"] for c in body["checks"]}
    assert severities == {
        "pending_leaves": "block",
        "pending_regularizations": "block",
        "attendance_not_settled": "block",
        "unresolved_attendance": "warn",
        "pending_reimbursements": "warn",
        "exits_without_fnf": "warn",
        "missing_salary": "warn",
        "auto_lines": "warn",
        "missing_bank_details": "warn",
        "previous_run_open": "warn",
        "statutory_rates_missing": "warn",
    }


def test_G2_a_pending_leave_blocks_the_run(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    _pending_leave(db, company_a, emp["id"], year, month)
    body = _readiness(client, company_a, year, month)
    leaves = _check(body, "pending_leaves")
    assert body["ready"] is False and leaves["count"] == 1
    assert leaves["items"][0]["employee_id"] == emp["id"]
    refused = _post_run(client, company_a.hr_headers, year, month)
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["details"]["checks"] == ["pending_leaves"]
    _gate(client, company_a, pending_leaves="warn")
    assert _readiness(client, company_a, year, month)["ready"] is True
    assert _post_run(client, company_a.hr_headers, year, month).status_code == 202


def test_G3_settlement_only_with_policies(client, db: Session, company_a):
    year, month = _month_back()
    assert (
        _check(_readiness(client, company_a, year, month), "attendance_not_settled")["count"] == 0
    )
    made = client.post(
        "/api/v1/attendance-policies",
        headers=company_a.hr_headers,
        json={"name": "Office", "missed_punch_penalty_days": "1"},
    )
    assert made.status_code == 201, made.text
    body = _readiness(client, company_a, year, month)
    assert body["ready"] is False
    assert _check(body, "attendance_not_settled")["count"] == 1
    settled = client.post(
        "/api/v1/attendance-policies/settle",
        headers=company_a.hr_headers,
        json={"year": year, "month": month},
    )
    assert settled.status_code == 200, settled.text
    assert _readiness(client, company_a, year, month)["ready"] is True


def test_G4_warnings_never_block_and_off_is_not_checked(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    leaver = _staff(client, db, company_a, structure)
    no_pay = _staff(client, db, company_a, None)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row = db.get(Employee, uuid.UUID(leaver["id"]))
    assert row is not None
    row.resignation_status = ResignationStatus.approved
    row.last_working_date = _days_of(year, month)[-1] - timedelta(days=2)
    db.commit()
    body = _readiness(client, company_a, year, month)
    assert body["ready"] is True
    assert [i["employee_id"] for i in _check(body, "exits_without_fnf")["items"]] == [leaver["id"]]
    assert no_pay["id"] in [i["employee_id"] for i in _check(body, "missing_salary")["items"]]
    _gate(client, company_a, missing_salary="off")
    off = _check(_readiness(client, company_a, year, month), "missing_salary")
    assert (off["severity"], off["count"]) == ("off", 0)


def test_G5_hr_level_only(client, company_a):
    year, month = _month_back()
    for headers in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(f"{URL}?month={month}&year={year}", headers=headers).status_code == 403
