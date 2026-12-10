"""Package 8.3 — one-off earnings and deductions, and paying encashed leave.

A1  A bonus and a recovery added for the month land in that month's run as their own
    lines; the gross grows by the bonus only; the lines are marked included.
A2  Deleting the run puts the lines back to pending; the next run takes them again.
A3  Bad input is refused (422); a month already approved is 409; an included line
    cannot be removed (409); other roles 403.
A4  One-off deductions larger than the month's pay stop the run (409); nothing is kept.
A5  Year-end encashed leave days are paid once: days x a full month's basic / 30,
    counted as paid when the run is approved, and not paid again.

The month is computed from utcnow(); the run is only for a completed month.
"""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import UserRole
from app.modules.time_leave.models import LeaveBalance, LeaveType
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    _extra_user,
    _fill,
    _month_back,
    _post_run,
    _staff,
    _structure,
)

RUNS = "/api/v1/payroll/runs"
URL = "/api/v1/payroll/adjustments"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _two(client, db: Session, ctx: TenantContext, year: int, month: int):
    structure = _structure(client, ctx.hr_headers)
    a = _staff(client, db, ctx, structure)
    b = _staff(client, db, ctx, structure)
    for who in (a, b):
        _fill(db, ctx, who["id"], year, month)
    return a, b


def _add(client, ctx, emp_id, year, month, **fields):
    body = {
        "employee_id": emp_id,
        "year": year,
        "month": month,
        "kind": "earning",
        "category": "bonus",
        "label": "Diwali bonus",
        "amount": "10000.00",
        **fields,
    }
    return client.post(URL, headers=ctx.hr_headers, json=body)


def _items(client: TestClient, ctx: TenantContext, run_id: str) -> dict[str, dict]:
    body = client.get(f"{RUNS}/{run_id}", headers=ctx.hr_headers).json()
    return {i["employee_id"]: i for i in body["items"]}


def _codes(lines: list[dict]) -> dict[str, Decimal]:
    return {line["code"]: Decimal(str(line["amount"])) for line in lines}


def test_A1_lines_land_in_the_run(client, db: Session, company_a):
    year, month = _month_back()
    a, b = _two(client, db, company_a, year, month)
    assert _add(client, company_a, a["id"], year, month).status_code == 201
    rec = _add(
        client,
        company_a,
        a["id"],
        year,
        month,
        kind="deduction",
        category="recovery",
        label="Advance",
        amount="2500.00",
    )
    assert rec.status_code == 201, rec.text
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    items = _items(client, company_a, run.json()["id"])
    with_lines, plain = items[a["id"]], items[b["id"]]
    assert _codes(with_lines["earnings_json"])["ADJ_BONUS"] == Decimal("10000.00")
    assert _codes(with_lines["deductions_json"])["ADJ_RECOVERY"] == Decimal("2500.00")
    assert Decimal(str(with_lines["gross_salary"])) - Decimal(
        str(plain["gross_salary"])
    ) == Decimal("10000.00")
    # PF is not charged on the bonus.
    pf = [c for c in ("EPF_EE",) if c in _codes(plain["deductions_json"])]
    for code in pf:
        assert _codes(with_lines["deductions_json"])[code] == _codes(plain["deductions_json"])[code]
    listed = client.get(f"{URL}?month={month}&year={year}", headers=company_a.hr_headers).json()
    assert {r["status"] for r in listed} == {"included"}
    assert {r["payroll_run_id"] for r in listed} == {run.json()["id"]}


def test_A2_deleting_the_run_gives_them_back(client, db: Session, company_a):
    year, month = _month_back()
    a, _ = _two(client, db, company_a, year, month)
    _add(client, company_a, a["id"], year, month)
    run = _post_run(client, company_a.hr_headers, year, month).json()
    assert client.delete(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).status_code in (
        200,
        204,
    )
    listed = client.get(f"{URL}?month={month}&year={year}", headers=company_a.hr_headers).json()
    assert [(r["status"], r["payroll_run_id"]) for r in listed] == [("pending", None)]
    again = _post_run(client, company_a.hr_headers, year, month).json()
    assert "ADJ_BONUS" in _codes(_items(client, company_a, again["id"])[a["id"]]["earnings_json"])


def test_A3_checks(client, db: Session, company_a):
    year, month = _month_back()
    a, _ = _two(client, db, company_a, year, month)
    for bad in (
        {"kind": "deduction", "category": "bonus"},
        {"amount": "0"},
        {"amount": "-5"},
        {"label": "   "},
        {"category": "leave_encashment"},
    ):
        assert _add(client, company_a, a["id"], year, month, **bad).status_code == 422, bad
    assert _add(client, company_a, str(uuid.uuid4()), year, month).status_code == 404
    line = _add(client, company_a, a["id"], year, month).json()
    run = _post_run(client, company_a.hr_headers, year, month).json()
    assert client.delete(f"{URL}/{line['id']}", headers=company_a.hr_headers).status_code == 409
    hr2, _ = _extra_user(db, company_a.company_id, UserRole.hr_admin)
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=hr2).status_code == 200
    assert _add(client, company_a, a["id"], year, month).status_code == 409
    for other in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(f"{URL}?month={month}&year={year}", headers=other).status_code == 403


def test_A4_deductions_larger_than_pay_stop_the_run(client, db: Session, company_a):
    year, month = _month_back()
    a, _ = _two(client, db, company_a, year, month)
    _add(
        client,
        company_a,
        a["id"],
        year,
        month,
        kind="deduction",
        category="recovery",
        label="Loan",
        amount="9999999.00",
    )
    refused = _post_run(client, company_a.hr_headers, year, month)
    assert refused.status_code == 409 and "more than the month's pay" in refused.text
    assert client.get(RUNS, headers=company_a.hr_headers).json()["items"] == []
    listed = client.get(f"{URL}?month={month}&year={year}", headers=company_a.hr_headers).json()
    assert [r["status"] for r in listed] == ["pending"]


def test_A5_encashed_leave_is_paid_once(client, db: Session, company_a):
    year, month = _month_back()
    a, _ = _two(client, db, company_a, year, month)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    lt = LeaveType(
        company_id=company_a.company_id,
        name=f"Earned {uuid.uuid4().hex[:4]}",
        code=f"E{uuid.uuid4().hex[:4]}",
        annual_allowance=Decimal("12"),
        year_end_action="encash",
    )
    db.add(lt)
    db.flush()
    balance = LeaveBalance(
        company_id=company_a.company_id,
        employee_id=uuid.UUID(a["id"]),
        leave_type_id=lt.id,
        year=year - 1,
        allocated=Decimal("12"),
        used=Decimal("7"),
        encashed=Decimal("5"),
    )
    db.add(balance)
    db.commit()
    balance_id = balance.id
    run = _post_run(client, company_a.hr_headers, year, month).json()
    item = _items(client, company_a, run["id"])[a["id"]]
    basic = _codes(item["earnings_json"])["BASIC"]  # a full month: no loss of pay
    expected = (Decimal("5") * basic / Decimal("30")).quantize(Decimal("0.01"))
    assert _codes(item["earnings_json"])["ADJ_LEAVE_ENCASHMENT"] == expected
    hr2, _ = _extra_user(db, company_a.company_id, UserRole.hr_admin)
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=hr2).status_code == 200
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.expire_all()
    paid = db.get(LeaveBalance, balance_id)
    assert paid is not None and paid.encashed_paid == Decimal("5")
    # An off-cycle run for the same month pays nothing more.
    off = client.post(
        RUNS,
        json={"month": month, "year": year, "run_type": "off_cycle"},
        headers={**company_a.hr_headers, "Idempotency-Key": f"off-{uuid.uuid4()}"},
    )
    assert off.status_code == 202, off.text
    off_item = _items(client, company_a, off.json()["id"])[a["id"]]
    assert "ADJ_LEAVE_ENCASHMENT" not in _codes(off_item["earnings_json"])
