"""Package 8.2 — leavers in their final month, and attendance penalties in the run.

E1  Someone who left during the month (inactive by the time the run is made) is still
    paid for the days up to their last working day.
E2  A leaver whose settled full and final already paid that salary is skipped
    (`paid_in_fnf`), never paid twice.
E3  While a run that pays the month waits for approval, the full and final no longer
    counts the unpaid salary.
E4  Loss of pay from the month's settled attendance penalties is charged in the run.

The month is computed from utcnow(); the run is only for a completed month.
"""

import uuid
from datetime import UTC, datetime, time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.hr.models import Employee, ResignationStatus
from app.modules.time_leave.models import Attendance, AttendanceStatus
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _days_of,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

RUNS = "/api/v1/payroll/runs"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _leave_on(db: Session, ctx: TenantContext, emp_id: str, last_day, **extra) -> None:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    row = db.get(Employee, uuid.UUID(emp_id))
    assert row is not None
    row.resignation_status = ResignationStatus.approved
    row.last_working_date = last_day
    row.is_active = False
    for key, value in extra.items():
        setattr(row, key, value)
    db.commit()


def _items(client: TestClient, ctx: TenantContext, run_id: str) -> dict[str, dict]:
    body = client.get(f"{RUNS}/{run_id}", headers=ctx.hr_headers).json()
    return {i["employee_id"]: i for i in body["items"]}, body["run"]


def test_E1_a_leaver_is_paid_for_the_final_month(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    stayer = _staff(client, db, company_a, structure)
    leaver = _staff(client, db, company_a, structure)
    days = _days_of(year, month)
    for who in (stayer, leaver):
        _fill(db, company_a, who["id"], year, month)
    _leave_on(db, company_a, leaver["id"], days[14])
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    items, _ = _items(client, company_a, run.json()["id"])
    assert leaver["id"] in items
    # Days after the last working day are loss of pay; the stayer has none.
    assert Decimal(str(items[leaver["id"]]["lop_days"])) == Decimal(len(days) - 15)
    assert Decimal(str(items[stayer["id"]]["lop_days"])) == 0
    assert Decimal(str(items[leaver["id"]]["gross_salary"])) < Decimal(
        str(items[stayer["id"]]["gross_salary"])
    )


def test_E2_never_paid_twice(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    leaver = _staff(client, db, company_a, structure)
    other = _staff(client, db, company_a, structure)
    _fill(db, company_a, other["id"], year, month)
    _fill(db, company_a, leaver["id"], year, month)
    _leave_on(
        db,
        company_a,
        leaver["id"],
        _days_of(year, month)[14],
        fnf_settled_at=datetime.combine(_days_of(year, month)[20], time(9), tzinfo=UTC),
        fnf_snapshot={"unpaid_salary_amount": "15000.00"},
    )
    run = _post_run(client, company_a.hr_headers, year, month)
    items, body = _items(client, company_a, run.json()["id"])
    assert leaver["id"] not in items
    assert {"employee_id": leaver["id"], "reason": "paid_in_fnf"} in body["skipped_json"]


def test_E3_fnf_leaves_the_salary_to_a_pending_run(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    leaver = _staff(client, db, company_a, structure)
    _fill(db, company_a, leaver["id"], year, month)
    _leave_on(db, company_a, leaver["id"], _days_of(year, month)[14])
    before = client.get(f"/api/v1/employees/{leaver['id']}/fnf", headers=company_a.hr_headers)
    assert before.status_code == 200, before.text
    assert Decimal(str(before.json()["unpaid_salary_amount"])) > 0
    assert _post_run(client, company_a.hr_headers, year, month).status_code == 202
    after = client.get(f"/api/v1/employees/{leaver['id']}/fnf", headers=company_a.hr_headers)
    assert Decimal(str(after.json()["unpaid_salary_amount"])) == 0


def test_E4_penalty_loss_of_pay_is_charged(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    days = _days_of(year, month)
    _fill(db, company_a, emp["id"], year, month, skip={days[3]})
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(
        Attendance(
            company_id=company_a.company_id,
            employee_id=uuid.UUID(emp["id"]),
            date=days[3],
            check_in=datetime.combine(days[3], time(4), tzinfo=UTC),
            status=AttendanceStatus.mispunch,
        )
    )
    db.commit()
    client.put(
        "/api/v1/companies/me/settings",
        headers=company_a.hr_headers,
        json={"values": {"payroll.gate_unresolved_attendance": "off"}},
    )
    client.post(
        "/api/v1/attendance-policies",
        headers=company_a.hr_headers,
        json={"name": "Office", "missed_punch_penalty_days": "1"},
    )
    settled = client.post(
        "/api/v1/attendance-policies/settle",
        headers=company_a.hr_headers,
        json={"year": year, "month": month},
    )
    assert settled.status_code == 200, settled.text
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    items, _ = _items(client, company_a, run.json()["id"])
    # The mispunch day itself is not loss of pay (5.4); the policy's penalty is.
    assert Decimal(str(items[emp["id"]]["lop_days"])) == Decimal("1")
