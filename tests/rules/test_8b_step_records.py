"""Package 8b F6 — each step's sub-steps list live records (spec 8.10, PAYRUN_SPEC P21–P39).

GET /payroll/runs/{id}/steps/{step_key}/records reads the source tables directly
(L48): nothing is copied into the run, so a record saved after the run was made
shows at once. Rows name the employee and never carry bank or tax-id values.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.payroll.models import (
    EmployeeStatutoryOverride,
    PayrollAdjustment,
    PayrollHold,
)
from app.modules.time_leave.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Leave,
    LeaveStatus,
    LeaveType,
)
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import _fill, _month_back, _post_run, _staff, _structure

RUNS = "/api/v1/payroll/runs"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


@pytest.fixture
def world(client: TestClient, db: Session, company_a: TenantContext):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    a = _staff(client, db, company_a, structure)
    _fill(db, company_a, a["id"], year, month)
    run = _post_run(client, company_a.hr_headers, year, month)
    assert run.status_code == 202, run.text
    return {"ctx": company_a, "year": year, "month": month, "a": a, "run": run.json()}


def _records(client: TestClient, w: dict, step: str, headers=None) -> dict:
    res = client.get(
        f"{RUNS}/{w['run']['id']}/steps/{step}/records", headers=headers or w["ctx"].hr_headers
    )
    assert res.status_code == 200, res.text
    return res.json()["sub_steps"]


def _bind(db: Session, ctx: TenantContext) -> None:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)


def _leave(db: Session, w: dict, start: date, days: int, status: LeaveStatus) -> None:
    ctx = w["ctx"]
    _bind(db, ctx)
    kind = LeaveType(
        company_id=ctx.company_id,
        name=f"Casual-{uuid.uuid4().hex[:4]}",
        code=f"C{uuid.uuid4().hex[:4].upper()}",
        annual_allowance=12,
        is_paid=True,
        is_active=True,
    )
    db.add(kind)
    db.flush()
    db.add(
        Leave(
            company_id=ctx.company_id,
            employee_id=uuid.UUID(w["a"]["id"]),
            leave_type_id=kind.id,
            start_date=start,
            end_date=start + timedelta(days=days - 1),
            total_days=days,
            is_half_day=False,
            reason="Family",
            status=status,
        )
    )
    db.commit()


def test_step1_lists_this_months_leave_absent_days_and_lop_rows(
    client: TestClient, db: Session, world: dict
):
    w, ctx = world, world["ctx"]
    first = date(w["year"], w["month"], 1)
    _leave(db, w, first + timedelta(days=2), 2, LeaveStatus.pending)
    _leave(db, w, first - timedelta(days=20), 1, LeaveStatus.approved)  # another month
    _leave(db, w, first + timedelta(days=5), 1, LeaveStatus.rejected)  # not listed
    _leave(db, w, first + timedelta(days=45), 1, LeaveStatus.approved)  # next month
    _bind(db, ctx)
    absent_day = first + timedelta(days=40)  # next month: not this run's
    db.add(
        Attendance(
            company_id=ctx.company_id,
            employee_id=uuid.UUID(w["a"]["id"]),
            date=absent_day,
            status=AttendanceStatus.absent,
            source=AttendanceSource.web,
        )
    )
    # Two absent working days this month: the resolver's Actual LOP is 2 (O47).
    absent_here = [
        row
        for row in db.query(Attendance)
        .filter_by(company_id=ctx.company_id, employee_id=uuid.UUID(w["a"]["id"]))
        .filter(Attendance.date >= first, Attendance.date < first + timedelta(days=28))
        .order_by(Attendance.date)
        .all()
        if row.status == AttendanceStatus.present and row.date.isoweekday() < 6
    ][:2]
    for row in absent_here:
        row.status = AttendanceStatus.absent
    db.commit()
    lop = client.put(
        "/api/v1/payroll/lop-summaries",
        headers=ctx.hr_headers,
        json={
            "period_year": w["year"],
            "period_month": w["month"],
            "employee_id": w["a"]["id"],
            # A client-sent Actual LOP is ignored: the server computes it.
            "actual_lop_days": "9.0",
            "lop_adjustment_days": "-1.0",
            "comment": "Came back",
        },
    )
    assert lop.status_code in (200, 201), lop.text
    assert Decimal(str(lop.json()["actual_lop_days"])) == Decimal("2")

    subs = _records(client, w, "leaves_attendance")

    assert [(r["start_date"], r["total_days"], r["status"]) for r in subs["leave_applied"]] == [
        ((first + timedelta(days=2)).isoformat(), "2.0", "pending")
    ]
    row = subs["leave_applied"][0]
    assert row["leave_type"].startswith("Casual-")
    assert row["employee_name"] and row["employee_code"]
    assert [r["date"] for r in subs["no_attendance"]] == [
        row.date.isoformat() for row in absent_here
    ]
    assert [
        (r["actual_lop_days"], r["final_lop_days"], r["comment"]) for r in subs["lop_summary"]
    ] == [("2.00", "1.00", "Came back")]
    assert subs["lop_reversal"] == []


def test_step1_lists_an_absent_day_of_the_month(client: TestClient, db: Session, world: dict):
    w, ctx = world, world["ctx"]
    _bind(db, ctx)
    day = date(w["year"], w["month"], 3)
    row = (
        db.query(Attendance)
        .filter_by(company_id=ctx.company_id, employee_id=uuid.UUID(w["a"]["id"]), date=day)
        .one()
    )
    row.status = AttendanceStatus.absent
    db.commit()

    rows = _records(client, w, "leaves_attendance")["no_attendance"]
    assert [(r["date"], r["action"]) for r in rows] == [(day.isoformat(), "No action taken")]


def test_step2_lists_joiners_with_missing_records_and_unsettled_leavers(
    client: TestClient, db: Session, world: dict
):
    w, ctx = world, world["ctx"]
    joiner = _staff(client, db, ctx, None, hire=date(w["year"], w["month"], 10).isoformat())
    from app.modules.hr.models import Employee

    _bind(db, ctx)
    leaver = db.get(Employee, uuid.UUID(w["a"]["id"]))
    leaver.last_working_date = date(w["year"], w["month"], 20)
    settled = db.get(Employee, uuid.UUID(joiner["id"]))
    settled.last_working_date = date(w["year"], w["month"], 25)
    settled.fnf_settled_at = utcnow()
    db.commit()

    subs = _records(client, w, "new_joinees_exits")

    joined = {r["employee_id"]: r for r in subs["new_joinees"]}
    assert joined[joiner["id"]]["missing_documents"] == ["Bank account"]
    assert joined[joiner["id"]]["in_run"] is False
    exits = {r["employee_id"]: r for r in subs["exits"]}
    assert set(exits) == {w["a"]["id"], joiner["id"]}
    assert exits[w["a"]["id"]]["in_run"] is True
    assert Decimal(exits[w["a"]["id"]]["salary_this_month"]) > 0
    lands = {r["employee_id"]: r["lands_in"] for r in subs["full_and_final"]}
    assert lands == {w["a"]["id"]: f"{w['year']}-{w['month']:02d}"}


def _adjust(db: Session, w: dict, **kw) -> None:
    ctx = w["ctx"]
    _bind(db, ctx)
    fields = {
        "company_id": ctx.company_id,
        "employee_id": uuid.UUID(w["a"]["id"]),
        "month": date(w["year"], w["month"], 1),
        "taxable": True,
        "status": "pending",
    }
    fields.update(kw)
    db.add(PayrollAdjustment(**fields))
    db.commit()


def test_step3_shows_plan_bonuses_and_pay_page_bonuses_and_overtime(
    client: TestClient, db: Session, world: dict
):
    w, ctx = world, world["ctx"]
    plan = client.post(
        "/api/v1/payroll/bonuses",
        headers=ctx.hr_headers,
        json={
            "employee_id": w["a"]["id"],
            "payout_date": date(w["year"], w["month"], 15).isoformat(),
            "bonus_type": "Festival",
            "amount": "5000.00",
        },
    )
    assert plan.status_code == 201, plan.text
    _adjust(db, w, kind="earning", category="bonus", label="Spot award", amount=Decimal("700"))
    _adjust(
        db,
        w,
        kind="earning",
        category="other_earning",
        label="Overtime 4h",
        amount=Decimal("1200"),
        auto_source="overtime",
        days=Decimal("4"),
    )

    subs = _records(client, w, "bonus_revisions_overtime")

    assert sorted((r["source"], r["bonus_type"], r["amount"]) for r in subs["bonus"]) == [
        ("pay_page", "Spot award", "700.00"),
        ("plan", "Festival", "5000.00"),
    ]
    assert [(r["label"], r["amount"]) for r in subs["overtime"]] == [("Overtime 4h", "1200.00")]
    assert subs["shift_allowance"] == []
    assert subs["salary_revision"] == []


def test_step4_and_5_list_adhoc_lines_holds_and_arrears(
    client: TestClient, db: Session, world: dict
):
    w, ctx = world, world["ctx"]
    _adjust(
        db, w, kind="earning", category="other_earning", label="Incentive", amount=Decimal("900")
    )
    _adjust(
        db, w, kind="deduction", category="other_deduction", label="Canteen", amount=Decimal("300")
    )
    _adjust(
        db,
        w,
        kind="earning",
        category="other_earning",
        label="Raise arrears",
        amount=Decimal("2500"),
        auto_source="raise_arrears",
    )
    _bind(db, ctx)
    db.add(
        PayrollHold(
            company_id=ctx.company_id,
            employee_id=uuid.UUID(w["a"]["id"]),
            month=date(w["year"], w["month"], 1),
            reason="Absconding",
        )
    )
    db.commit()

    step4 = _records(client, w, "reimbursement_adhoc")
    assert [r["label"] for r in step4["adhoc_payments"]] == ["Incentive"]
    assert [r["label"] for r in step4["adhoc_deductions"]] == ["Canteen"]

    step5 = _records(client, w, "holds_arrears")
    assert [(r["reason"], r["released"]) for r in step5["payout_hold"]] == [("Absconding", False)]
    assert [(r["label"], r["arises_from"]) for r in step5["arrears"]] == [
        ("Raise arrears", "Back-dated salary revision")
    ]
    assert step5["processing_hold"] == []


def test_step6_lists_an_override_under_its_component(client: TestClient, db: Session, world: dict):
    w, ctx = world, world["ctx"]
    _bind(db, ctx)
    db.add(
        EmployeeStatutoryOverride(
            company_id=ctx.company_id,
            employee_id=uuid.UUID(w["a"]["id"]),
            pf_enabled=False,
            note="Opted out at joining",
        )
    )
    db.commit()

    subs = _records(client, w, "statutory_overrides")

    assert [(r["override"], r["comment"]) for r in subs["EPF"]] == [("Off", "Opted out at joining")]
    assert subs["EPF"][0]["regular_amount"] is not None
    assert subs["ESI"] == [] and subs["PT"] == []


def test_rows_never_carry_bank_or_tax_id_values(client: TestClient, db: Session, world: dict):
    for step in (
        "leaves_attendance",
        "new_joinees_exits",
        "bonus_revisions_overtime",
        "reimbursement_adhoc",
        "holds_arrears",
        "statutory_overrides",
    ):
        text = str(_records(client, world, step)).lower()
        for word in ("account_number", "ifsc", "tax_id", "pan"):
            assert word not in text, (step, word)


def test_unknown_step_and_another_companys_run_are_404(
    client: TestClient, world: dict, company_b: TenantContext
):
    url = f"{RUNS}/{world['run']['id']}/steps"
    assert client.get(f"{url}/nope/records", headers=world["ctx"].hr_headers).status_code == 404
    other = client.get(f"{url}/leaves_attendance/records", headers=company_b.hr_headers)
    assert other.status_code == 404
