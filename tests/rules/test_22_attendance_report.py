"""Package 22 Part B (O42-O48) — the HR attendance report.

A1  Every employee down, the month across, one cell per day with the state code the pay
    run's resolver gives; hours per cell; row totals (present, absent, leave, LOP, hours,
    overtime) and the present count under each day all come from the server.
A2  O47: for a finalized (approved) month, the LOP the report shows for a person equals the
    LOP on that person's pay-run item; a later change shows as a difference, not silently.
A3  Rows are paged; the column totals and the row count cover every row, not the page.
A4  Filters: department, location, shift, employment type and manager.
A5  The day behind a cell: state, punches, corrections and leave, and an ordered trail of
    who asked and who decided.
A6  Scope: HR sees the company, a manager the team, an employee nothing; someone outside
    the caller's report, or in another company, is a 404 (never a 403).
A7  Export as on screen (grid) and one line per person and day (breakdown), formula-safe,
    HR only, audited.
A8  Bad input (month, page size) is a 422.
A9  Size: a 500-person company resolves in one request with the right totals.
"""

from __future__ import annotations

import csv
import io
import time as clock
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.hr.models import Employee, EmploymentType
from app.modules.identity.models import UserRole
from app.modules.platform.models import AuditLog
from app.modules.time_leave.models import (
    Attendance,
    AttendancePunch,
    AttendanceRegularizationRequest,
    AttendanceSource,
    AttendanceStatus,
    PunchDirection,
    PunchSource,
    RegularizationStatus,
)
from tests.conftest import TenantContext
from tests.rules.test_4_1_shifts import _create_employee, _link_user_to_employee
from tests.rules.test_5_4_payroll_runs import (
    _days_of,
    _extra_user,
    _fill,
    _make_run,
    _mark,
    _month_back,
    _staff,
    _structure,
)

REPORT = "/api/v1/attendance/report"
RUNS = "/api/v1/payroll/runs"
D = Decimal


def _report(client, headers, year: int, month: int, **params) -> dict:
    resp = client.get(REPORT, headers=headers, params={"year": year, "month": month, **params})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _row(report: dict, emp_id: str) -> dict:
    return next(r for r in report["rows"] if r["employee_id"] == emp_id)


def _cell(row: dict, day: date) -> dict:
    return next(c for c in row["cells"] if c["date"] == day.isoformat())


def _set(db: Session, ctx: TenantContext, emp_id: str, **values) -> None:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.execute(update(Employee).where(Employee.id == uuid.UUID(emp_id)).values(**values))
    db.commit()


def _team(client, db: Session, ctx: TenantContext) -> tuple[dict, dict]:
    """A manager employee (with a manager login) and one report under them."""
    manager = _create_employee(client, ctx.hr_headers, first_name="Mira", last_name="Lead")
    headers, _ = _link_user_to_employee(db, ctx.company_id, manager["id"], UserRole.manager)
    member = _create_employee(
        client,
        ctx.hr_headers,
        first_name="Asha",
        last_name="Rao",
        reporting_manager_id=manager["id"],
    )
    return {"id": manager["id"], "h": headers}, member


def _month_of(db: Session, ctx: TenantContext, emp_id: str, year: int, month: int):
    """Present every day except two absences and a half day; 7.5 hours on one day."""
    weekdays = [d for d in _days_of(year, month) if d.isoweekday() < 6]
    absent = {weekdays[2], weekdays[6]}
    half = weekdays[4]
    worked = weekdays[1]
    _fill(db, ctx, emp_id, year, month, skip=absent | {half})
    _mark(db, ctx, emp_id, half, AttendanceStatus.half_day)
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.execute(
        update(Attendance)
        .where(Attendance.employee_id == uuid.UUID(emp_id), Attendance.date == worked)
        .values(worked_hours=D("7.50"))
    )
    db.commit()
    return sorted(absent), half, worked


# --- A1 ---------------------------------------------------------------------------------


def test_A1_cells_and_totals_come_from_the_resolver(client, db: Session, company_a) -> None:
    year, month = _month_back(1)
    days = _days_of(year, month)
    manager, member = _team(client, db, company_a)
    absent, half, worked = _month_of(db, company_a, member["id"], year, month)

    report = _report(client, company_a.hr_headers, year, month, manager_id=manager["id"])
    assert [r["employee_id"] for r in report["rows"]] == [member["id"]]
    row = report["rows"][0]
    assert len(row["cells"]) == len(days)
    assert [_cell(row, d)["code"] for d in absent] == ["A", "A"]
    assert (_cell(row, half)["state"], _cell(row, half)["code"]) == ("half_day", "HD")
    assert _cell(row, worked)["hours"] == "7.50"
    assert {e["state"]: e["code"] for e in report["legend"]}["not_employed"] == "-"
    totals = {k: D(str(v)) for k, v in row["totals"].items()}
    assert totals == {
        "present": D(len(days) - 3) + D("0.5"),
        "absent": D(2),
        "leave": D(0),
        "lop": D("2.5"),
        "hours": D("7.50"),
        "overtime_hours": D("0.00"),
    }
    column = {c["date"]: D(str(c["present"])) for c in report["column_totals"]}
    assert column[absent[0].isoformat()] == 0
    assert column[half.isoformat()] == D("0.5")
    assert column[worked.isoformat()] == 1
    assert report["finalized_run"] is False and row["run_lop_days"] is None


# --- A2: O47 ----------------------------------------------------------------------------


@pytest.fixture
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


@pytest.mark.usefixtures("_rates")
def test_A2_O47_report_lop_equals_the_finalized_run(client, db: Session, company_a) -> None:
    year, month = _month_back(1)
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    absent, half, _ = _month_of(db, company_a, emp["id"], year, month)
    run = _make_run(client, company_a.hr_headers, year, month)
    approver, _ = _extra_user(db, company_a.company_id, UserRole.hr_admin)
    approved = client.post(f"{RUNS}/{run['id']}/approve", headers=approver)
    assert approved.status_code == 200, approved.text
    item = next(
        i
        for i in client.get(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).json()["items"]
        if i["employee_id"] == emp["id"]
    )

    row = _row(_report(client, company_a.hr_headers, year, month), emp["id"])
    # The numbers for the handoff: two absent days and a half day = 2.5 LOP both ways.
    assert D(str(item["lop_days"])) == D("2.5")
    assert D(str(row["totals"]["lop"])) == D("2.5")
    assert D(str(row["run_lop_days"])) == D(str(item["lop_days"]))
    assert row["lop_differs"] is False

    # A present day later deleted: the report recomputes, the paid run does not move,
    # and the row says so rather than hiding it.
    later = next(
        d for d in _days_of(year, month) if d.isoweekday() < 6 and d not in absent and d != half
    )
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    row_obj = db.scalar(
        select(Attendance).where(
            Attendance.employee_id == uuid.UUID(emp["id"]), Attendance.date == later
        )
    )
    assert row_obj is not None
    db.delete(row_obj)
    db.commit()
    row = _row(_report(client, company_a.hr_headers, year, month), emp["id"])
    assert D(str(row["totals"]["lop"])) == D("3.5")
    assert D(str(row["run_lop_days"])) == D("2.5")
    assert row["lop_differs"] is True


# --- A3 ---------------------------------------------------------------------------------


def test_A3_paging_keeps_the_column_totals_of_every_row(client, db: Session, company_a) -> None:
    year, month = _month_back(1)
    manager, first = _team(client, db, company_a)
    second = _create_employee(
        client,
        company_a.hr_headers,
        first_name="Zoya",
        last_name="Khan",
        reporting_manager_id=manager["id"],
    )
    day = next(d for d in _days_of(year, month) if d.isoweekday() < 6)
    _mark(db, company_a, first["id"], day, AttendanceStatus.present)
    _mark(db, company_a, second["id"], day, AttendanceStatus.present)

    pages = [
        _report(
            client, company_a.hr_headers, year, month, manager_id=manager["id"], limit=1, page=p
        )
        for p in (1, 2)
    ]
    assert [p["total"] for p in pages] == [2, 2]
    assert [p["pages"] for p in pages] == [2, 2]
    assert [[r["employee_name"] for r in p["rows"]] for p in pages] == [["Asha Rao"], ["Zoya Khan"]]
    for p in pages:
        column = {c["date"]: D(str(c["present"])) for c in p["column_totals"]}
        assert column[day.isoformat()] == 2


# --- A4 ---------------------------------------------------------------------------------


def test_A4_filters(client, db: Session, company_a) -> None:
    year, month = _month_back(1)
    h = company_a.hr_headers
    manager, member = _team(client, db, company_a)
    other = _create_employee(client, h, first_name="Ravi", reporting_manager_id=manager["id"])
    dept = client.post(
        "/api/v1/departments", headers=h, json={"name": f"Ops {uuid.uuid4().hex[:5]}"}
    )
    assert dept.status_code == 201, dept.text
    _set(db, company_a, member["id"], department_id=uuid.UUID(dept.json()["id"]))
    _set(db, company_a, other["id"], employment_type=EmploymentType.contract)
    shift = client.post(
        "/api/v1/shifts",
        headers=h,
        json={"name": f"N {uuid.uuid4().hex[:5]}", "start_time": "22:00", "end_time": "06:00"},
    )
    assert shift.status_code == 201, shift.text
    assigned = client.post(
        f"/api/v1/shifts/{shift.json()['id']}/assign",
        headers=h,
        json={"employee_id": other["id"], "effective_from": date(year, month, 1).isoformat()},
    )
    assert assigned.status_code == 201, assigned.text

    def ids(**params) -> set[str]:
        report = _report(client, h, year, month, manager_id=manager["id"], **params)
        return {r["employee_id"] for r in report["rows"]}

    assert ids() == {member["id"], other["id"]}
    assert ids(department_id=dept.json()["id"]) == {member["id"]}
    assert ids(employment_type="contract") == {other["id"]}
    assert ids(shift_id=shift.json()["id"]) == {other["id"]}
    assert ids(location_id=str(uuid.uuid4())) == set()


# --- A5 ---------------------------------------------------------------------------------


def test_A5_the_day_behind_a_cell(client, db: Session, company_a) -> None:
    year, month = _month_back(1)
    h = company_a.hr_headers
    _, member = _team(client, db, company_a)
    approver_emp = _create_employee(client, h, first_name="Hema", last_name="Approver")
    _, approver = _link_user_to_employee(
        db, company_a.company_id, approver_emp["id"], UserRole.hr_admin
    )
    day = next(d for d in _days_of(year, month) if d.isoweekday() < 6)
    _mark(db, company_a, member["id"], day, AttendanceStatus.present)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    record = db.scalar(
        select(Attendance).where(
            Attendance.employee_id == uuid.UUID(member["id"]), Attendance.date == day
        )
    )
    assert record is not None
    morning = datetime(day.year, day.month, day.day, 4, 0, tzinfo=UTC)
    db.add(
        AttendancePunch(
            company_id=company_a.company_id,
            employee_id=record.employee_id,
            attendance_id=record.id,
            punched_at=morning,
            direction=PunchDirection.in_,
            source=PunchSource.web,
        )
    )
    db.add(
        AttendanceRegularizationRequest(
            company_id=company_a.company_id,
            employee_id=record.employee_id,
            attendance_id=record.id,
            requested_check_in=morning,
            requested_check_out=morning + timedelta(hours=9),
            reason="Forgot to punch out",
            created_at=morning + timedelta(hours=10),
            status=RegularizationStatus.approved,
            approved_by=approver.id,
            approved_at=morning + timedelta(days=1),
        )
    )
    db.commit()

    resp = client.get(
        f"{REPORT}/day", headers=h, params={"employee_id": member["id"], "date": day.isoformat()}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["state"], body["code"]) == ("present", "P")
    assert [p["direction"] for p in body["punches"]] == ["in"]
    assert body["corrections"][0]["decided_by"] == "Hema Approver"
    assert [(t["event"], t["by"]) for t in body["trail"]] == [
        ("Correction asked", "Asha Rao"),
        ("Correction approved", "Hema Approver"),
    ]


# --- A6 ---------------------------------------------------------------------------------


def test_A6_scope_and_other_companies(client, db: Session, company_a, company_b) -> None:
    year, month = _month_back(1)
    manager, member = _team(client, db, company_a)
    outsider = _create_employee(client, company_a.hr_headers, first_name="Out")
    day = date(year, month, 1).isoformat()

    seen = {r["employee_id"] for r in _report(client, manager["h"], year, month, limit=200)["rows"]}
    assert member["id"] in seen and outsider["id"] not in seen
    assert (
        client.get(
            f"{REPORT}/day",
            headers=manager["h"],
            params={"employee_id": outsider["id"], "date": day},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"{REPORT}/day", headers=manager["h"], params={"employee_id": member["id"], "date": day}
        ).status_code
        == 200
    )
    assert (
        client.get(
            REPORT, headers=company_a.employee_headers, params={"year": year, "month": month}
        ).status_code
        == 403
    )
    other = _report(client, company_b.hr_headers, year, month, limit=200)
    assert member["id"] not in {r["employee_id"] for r in other["rows"]}
    assert (
        client.get(
            f"{REPORT}/day",
            headers=company_b.hr_headers,
            params={"employee_id": member["id"], "date": day},
        ).status_code
        == 404
    )


# --- A7 ---------------------------------------------------------------------------------


def test_A7_export_grid_and_breakdown(client, db: Session, company_a) -> None:
    year, month = _month_back(1)
    days = _days_of(year, month)
    manager, member = _team(client, db, company_a)
    _month_of(db, company_a, member["id"], year, month)
    _set(db, company_a, member["id"], first_name="=SUM(A1)")
    params = {"year": year, "month": month, "manager_id": manager["id"]}

    grid = client.get(f"{REPORT}/export", headers=company_a.hr_headers, params=params)
    assert grid.status_code == 200, grid.text
    assert grid.headers["content-type"].startswith("text/csv")
    lines = list(csv.reader(io.StringIO(grid.text)))
    assert lines[0][:2] == ["Employee", "Code"] and lines[0][-6:] == [
        "Present",
        "Absent",
        "Leave",
        "LOP days",
        "Hours",
        "Overtime hours",
    ]
    assert lines[1][0].startswith("'=SUM(A1)")
    assert lines[1][-3] == "2.5"
    assert lines[-1][0] == "Present each day" and len(lines[-1]) == 2 + len(days)

    breakdown = client.get(
        f"{REPORT}/export", headers=company_a.hr_headers, params={**params, "layout": "breakdown"}
    )
    assert breakdown.status_code == 200, breakdown.text
    assert len(list(csv.reader(io.StringIO(breakdown.text)))) == 1 + len(days)
    assert client.get(f"{REPORT}/export", headers=manager["h"], params=params).status_code == 403
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    layouts = db.scalars(
        select(AuditLog.details).where(
            AuditLog.company_id == company_a.company_id,
            AuditLog.action == "ATTENDANCE_REPORT_EXPORTED",
        )
    ).all()
    assert sorted(d["layout"] for d in layouts) == ["breakdown", "grid"]


# --- A8 ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "params",
    [
        {"month": 13, "year": 2026},
        {"month": 1, "year": 1999},
        {"month": 1, "year": 2026, "limit": 0},
        {"month": 1, "year": 2026, "limit": 201},
        {"month": 1, "year": 2026, "page": 0},
    ],
)
def test_A8_bad_input_is_422(client, company_a, params) -> None:
    assert client.get(REPORT, headers=company_a.hr_headers, params=params).status_code == 422


def test_A8_bad_export_layout_is_422(client, company_a) -> None:
    resp = client.get(
        f"{REPORT}/export",
        headers=company_a.hr_headers,
        params={"year": 2026, "month": 1, "layout": "pdf"},
    )
    assert resp.status_code == 422


# --- A9 ---------------------------------------------------------------------------------

SIZE = 500


def test_A9_a_500_person_company_in_one_request(client, db: Session, company_a) -> None:
    year, month = _month_back(1)
    days = _days_of(year, month)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    people = [
        Employee(
            company_id=company_a.company_id,
            employee_code=f"BULK{n:04d}",
            first_name=f"Bulk{n:04d}",
            email=f"bulk{n:04d}-{uuid.uuid4().hex[:6]}@report.example",
            hire_date=date(2024, 1, 1),
        )
        for n in range(SIZE)
    ]
    db.add_all(people)
    db.flush()
    day = next(d for d in days if d.isoweekday() < 6)
    db.add_all(
        Attendance(
            company_id=company_a.company_id,
            employee_id=e.id,
            date=d,
            status=AttendanceStatus.present,
            source=AttendanceSource.web,
        )
        for e in people
        for d in days
        if not (d == day and e is people[0])
    )
    db.commit()

    started = clock.perf_counter()
    report = _report(client, company_a.hr_headers, year, month, limit=50)
    elapsed = clock.perf_counter() - started
    assert report["total"] >= SIZE
    column = {c["date"]: D(str(c["present"])) for c in report["column_totals"]}
    assert column[days[-1].isoformat()] >= SIZE
    assert column[day.isoformat()] == column[days[-1].isoformat()] - 1
    # Generous: a slow CI runner; locally this is a few seconds (PACKAGE_LOG).
    assert elapsed < 60, f"{SIZE} people took {elapsed:.1f}s"
    print(f"\nA9: {SIZE} people x {len(days)} days resolved in {elapsed:.2f}s")
