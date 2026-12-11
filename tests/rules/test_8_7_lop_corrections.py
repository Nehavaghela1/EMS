"""Package 8.7 — loss-of-pay corrections after a month is paid (ws_phase8_answers.md, 1).

K1  A day of loss of pay later corrected to present in a paid month becomes an arrears
    line on the next run: one day at a full month's gross / working days. The run gate
    shows it first; the paid month itself is not recalculated.
K2  More loss of pay found later becomes a recovery line (a deduction).
K3  HR can overwrite the amount (the run pays that amount) or dismiss the line (it is
    never made again).
K4  A correction taken into a run is not made again for the month after.
K5  With the setting at 0, nothing is looked at.

Months are computed from utcnow(): M is two months back, N one month back.
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import UserRole
from app.modules.time_leave.models import Attendance, AttendanceStatus
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _days_of,
    _extra_user,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

RUNS = "/api/v1/payroll/runs"
ADJ = "/api/v1/payroll/adjustments"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _paid_month(client, db: Session, ctx: TenantContext, *, skip_day: bool):
    """An employee whose month M is paid (approved), with one absent day if `skip_day`."""
    m_year, m_month = _month_back(2)
    n_year, n_month = _month_back(1)
    structure = _structure(client, ctx.hr_headers)
    emp = _staff(client, db, ctx, structure)
    # Weekdays only: a weekend day is never loss of pay.
    days_m = [d for d in _days_of(m_year, m_month) if d.isoweekday() < 6]
    _fill(db, ctx, emp["id"], m_year, m_month, skip={days_m[9]} if skip_day else frozenset())
    _fill(db, ctx, emp["id"], n_year, n_month)
    run = _post_run(client, ctx.hr_headers, m_year, m_month).json()
    approver, _ = _extra_user(db, ctx.company_id, UserRole.hr_admin)
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=approver).status_code == 200
    item = client.get(f"{RUNS}/{run['id']}", headers=ctx.hr_headers).json()["items"][0]
    return emp, item, days_m, (m_year, m_month), (n_year, n_month), approver


def _set_day(db: Session, ctx: TenantContext, emp_id: str, day, present: bool) -> None:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.execute(
        delete(Attendance).where(
            Attendance.employee_id == uuid.UUID(emp_id), Attendance.date == day
        )
    )
    if present:
        db.add(
            Attendance(
                company_id=ctx.company_id,
                employee_id=uuid.UUID(emp_id),
                date=day,
                status=AttendanceStatus.present,
            )
        )
    db.commit()


def _work_out(client, ctx, year, month) -> list[dict]:
    resp = client.post(
        f"{ADJ}/work-out", headers=ctx.hr_headers, json={"year": year, "month": month}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _codes(lines: list[dict]) -> dict[str, Decimal]:
    return {line["code"]: Decimal(str(line["amount"])) for line in lines}


def test_K1_arrears_for_a_day_corrected_to_present(client, db: Session, company_a):
    emp, item, days_m, (my, mm), (ny, nm), _ = _paid_month(client, db, company_a, skip_day=True)
    assert Decimal(str(item["lop_days"])) == Decimal("1")
    _set_day(db, company_a, emp["id"], days_m[9], present=True)
    gate = client.get(f"{RUNS}/readiness?month={nm}&year={ny}", headers=company_a.hr_headers).json()
    auto = next(c for c in gate["checks"] if c["key"] == "auto_lines")
    assert auto["count"] == 1 and "-1" in auto["items"][0]["detail"]
    lines = _work_out(client, company_a, ny, nm)
    assert [(r["category"], r["lop_delta"]) for r in lines] == [("arrears", "-1.0")]
    # One day at the rate that month paid: salary paid / days paid.
    paid_days = Decimal(str(item["working_days"])) - Decimal(str(item["lop_days"]))
    expected = (Decimal(str(item["gross_salary"])) / paid_days).quantize(Decimal("0.01"))
    assert Decimal(lines[0]["amount"]) == expected
    run = _post_run(client, company_a.hr_headers, ny, nm).json()
    paid = client.get(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).json()["items"][0]
    assert _codes(paid["earnings_json"])["ADJ_ARREARS"] == Decimal(lines[0]["amount"])
    # The paid month is not recalculated.
    again = client.get(f"{RUNS}?page=1", headers=company_a.hr_headers).json()["items"]
    assert any(r["month"] == mm and r["status"] == "approved" for r in again)


def test_K2_more_loss_of_pay_becomes_a_recovery(client, db: Session, company_a):
    emp, item, days_m, _, (ny, nm), _ = _paid_month(client, db, company_a, skip_day=False)
    _set_day(db, company_a, emp["id"], days_m[5], present=False)
    lines = _work_out(client, company_a, ny, nm)
    assert [(r["kind"], r["category"], r["lop_delta"]) for r in lines] == [
        ("deduction", "recovery", "1.0")
    ]


def test_K3_overwrite_and_dismiss(client, db: Session, company_a):
    emp, _, days_m, _, (ny, nm), _ = _paid_month(client, db, company_a, skip_day=True)
    _set_day(db, company_a, emp["id"], days_m[9], present=True)
    line = _work_out(client, company_a, ny, nm)[0]
    put = client.put(f"{ADJ}/{line['id']}", headers=company_a.hr_headers, json={"amount": "123.45"})
    assert put.status_code == 200 and put.json()["amount_overridden"] is True
    assert _work_out(client, company_a, ny, nm)[0]["amount"] == "123.45"  # kept
    assert client.delete(f"{ADJ}/{line['id']}", headers=company_a.hr_headers).status_code == 204
    after = _work_out(client, company_a, ny, nm)
    assert [r["status"] for r in after] == ["dismissed"]  # not made again
    run = _post_run(client, company_a.hr_headers, ny, nm).json()
    paid = client.get(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).json()["items"][0]
    assert "ADJ_ARREARS" not in _codes(paid["earnings_json"])


def test_K4_a_correction_is_made_once(client, db: Session, company_a):
    emp, _, days_m, _, (ny, nm), approver = _paid_month(client, db, company_a, skip_day=True)
    _set_day(db, company_a, emp["id"], days_m[9], present=True)
    run = _post_run(client, company_a.hr_headers, ny, nm).json()
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=approver).status_code == 200
    # Looking again (as the next month's run would) finds nothing more to correct.
    from app.modules.payroll.service import PayrollRunService

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    nxt_year, nxt_month = (ny + 1, 1) if nm == 12 else (ny, nm + 1)
    found = PayrollRunService(db).work_out_auto_lines(
        company_a.company_id, nxt_year, nxt_month, write=False
    )
    assert found == []


def test_K5_switched_off(client, db: Session, company_a):
    emp, _, days_m, _, (ny, nm), _ = _paid_month(client, db, company_a, skip_day=True)
    _set_day(db, company_a, emp["id"], days_m[9], present=True)
    client.put(
        "/api/v1/companies/me/settings",
        headers=company_a.hr_headers,
        json={"values": {"payroll.lop_correction_months": 0}},
    )
    assert _work_out(client, company_a, ny, nm) == []
