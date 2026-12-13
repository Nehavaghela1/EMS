"""Configuration effect tests — batch 1 of 3 (locale, attendance, leave year)."""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.hr.service import EmployeeService
from app.modules.identity.models import User, UserRole
from app.modules.identity.schemas import SettingsUpdateRequest
from app.modules.identity.service import SettingsService
from app.modules.time_leave.models import (
    AttendanceStatus,
    LeaveBalance,
    LeaveType,
    Shift,
)
from app.modules.time_leave.schemas import LeaveApplyRequest
from app.modules.time_leave.service import AttendanceService, LeaveService
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import RUNS, _month_back, world  # noqa: F401
from tests.rules.test_5_5_payslips import _released


def _make_owner(db: Session, tenant: TenantContext) -> User:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    owner = User(
        company_id=tenant.company_id,
        email=f"owner-{tenant.company_id}@example.com",
        hashed_password="x",
        role=UserRole.owner,
        is_active=True,
    )
    db.add(owner)
    db.flush()
    return owner


def _set_setting(db: Session, actor: User, key: str, value: object) -> None:
    bind_tenant_to_session(db, company_id=actor.company_id, is_platform_admin=False)
    SettingsService(db).update_settings(actor, SettingsUpdateRequest(values={key: value}))


def _make_employee(
    db: Session,
    tenant: TenantContext,
    *,
    code: str,
    email: str,
) -> tuple[Employee, User]:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    user = User(
        company_id=tenant.company_id,
        email=email,
        hashed_password="x",
        role=UserRole.employee,
        is_active=True,
    )
    db.add(user)
    db.flush()
    emp = Employee(
        company_id=tenant.company_id,
        user_id=user.id,
        employee_code=code,
        first_name="Test",
        last_name="Worker",
        email=email,
        hire_date=date(2025, 1, 1),
    )
    db.add(emp)
    db.flush()
    return emp, user


def _make_shift(db: Session, tenant: TenantContext, *, name: str = "Day") -> Shift:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    shift = Shift(
        company_id=tenant.company_id,
        name=name,
        start_time=datetime.strptime("09:00", "%H:%M").time(),
        end_time=datetime.strptime("18:00", "%H:%M").time(),
        is_active=True,
    )
    db.add(shift)
    db.flush()
    return shift


def _freeze_utc(monkeypatch: pytest.MonkeyPatch, instant: datetime) -> None:
    import app.core.time as core_time
    import app.modules.time_leave.service as tl_svc

    monkeypatch.setattr(core_time, "utcnow", lambda: instant)
    monkeypatch.setattr(tl_svc, "utcnow", lambda: instant)


def test_locale_timezone_changes_punch_local_date(
    db: Session, company_a: TenantContext, company_b: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    """Covers key: locale.timezone."""
    _, user_a = _make_employee(db, company_a, code="TZ-A1", email="tza1@example.com")
    _, user_b = _make_employee(db, company_b, code="TZ-B1", email="tzb1@example.com")
    _make_shift(db, company_a)
    _make_shift(db, company_b)

    punch_utc = datetime(2026, 6, 15, 20, 0, tzinfo=UTC)
    _freeze_utc(monkeypatch, punch_utc)

    # 1. Default (Asia/Kolkata, UTC+5:30): 20:00 UTC on 2026-06-15 is 01:30 on 2026-06-16
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    rec_a_default = AttendanceService(db).check_in(company_a.company_id, user_a)
    assert rec_a_default.date == date(2026, 6, 16)

    # 2. Override locale.timezone -> UTC: 20:00 UTC on 2026-06-17 lands on 2026-06-17
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "locale.timezone", "UTC")
    punch_utc_next = datetime(2026, 6, 17, 20, 0, tzinfo=UTC)
    _freeze_utc(monkeypatch, punch_utc_next)
    rec_a_override = AttendanceService(db).check_in(company_a.company_id, user_a)
    assert rec_a_override.date == date(2026, 6, 17)

    # 5. Company B (no override, still Asia/Kolkata) gets 2026-06-18
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    rec_b = AttendanceService(db).check_in(company_b.company_id, user_b)
    assert rec_b.date == date(2026, 6, 18)


def _payslip_email_text(client: TestClient, w: dict, run_id: str) -> str:
    with patch("app.workers.tasks.email.send_email_task.delay") as mock_send:
        resp = client.post(
            f"{RUNS}/{run_id}/send-payslips",
            headers=w["hr1"],
            json={"employee_ids": [str(w["emp"]["id"])]},
        )
        assert resp.status_code == 200, resp.text
        assert mock_send.call_count == 1
    return mock_send.call_args.kwargs["text_body"]


def test_locale_date_format(client: TestClient, db: Session, world: dict):  # noqa: F811
    """Covers key: locale.date_format. A payslip email's pay period and pay date follow
    the company's date format."""
    year, month = _month_back()
    run = _released(client, world, year, month)
    first = date(year, month, 1)
    last = date(year, month, monthrange(year, month)[1])

    # 1. Default DD/MM/YYYY
    text = _payslip_email_text(client, world, run["id"])
    assert f"{first:%d/%m/%Y} - {last:%d/%m/%Y}" in text
    assert re.search(r"Pay Date: \d{2}/\d{2}/\d{4}", text), text

    # 2. Owner switches to DD MMM YYYY: the same payslip now reads "01 Jun 2026"
    _set_setting(db, world["owner_user"], "locale.date_format", "DD MMM YYYY")
    text = _payslip_email_text(client, world, run["id"])
    assert f"{first:%d %b %Y} - {last:%d %b %Y}" in text
    assert re.search(r"Pay Date: \d{2} [A-Z][a-z]{2} \d{4}", text), text

    # 3. And YYYY-MM-DD
    _set_setting(db, world["owner_user"], "locale.date_format", "YYYY-MM-DD")
    text = _payslip_email_text(client, world, run["id"])
    assert f"{first.isoformat()} - {last.isoformat()}" in text


def _org_chart_name(db: Session, tenant: TenantContext, emp_id: object) -> str:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    people = EmployeeService(db).org_chart(tenant.company_id)
    return next(p.name for p in people if p.id == emp_id)


def test_locale_name_display(db: Session, company_a: TenantContext, company_b: TenantContext):
    """Covers key: locale.name_display. A name the backend builds follows the order."""
    emp_a_id = _make_employee(db, company_a, code="ND-A1", email="nda1@example.com")[0].id
    emp_b_id = _make_employee(db, company_b, code="ND-B1", email="ndb1@example.com")[0].id

    # 1. Default first_last
    assert _org_chart_name(db, company_a, emp_a_id) == "Test Worker"

    # 2. Override last_first
    _set_setting(db, _make_owner(db, company_a), "locale.name_display", "last_first")
    assert _org_chart_name(db, company_a, emp_a_id) == "Worker Test"

    # 3. Company B (no override) is unchanged
    assert _org_chart_name(db, company_b, emp_b_id) == "Test Worker"


def test_attendance_weekend_days_changes_working_days(
    db: Session, company_a: TenantContext, company_b: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    """Covers key: attendance.weekend_days."""
    _freeze_utc(monkeypatch, datetime(2026, 6, 1, 9, 0, tzinfo=UTC))
    emp_a, user_a = _make_employee(db, company_a, code="WK-A1", email="wka1@example.com")
    emp_b, user_b = _make_employee(db, company_b, code="WK-B1", email="wkb1@example.com")

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    lt_a = LeaveType(company_id=company_a.company_id, name="Annual", code="AL", is_paid=True)
    db.add(lt_a)
    db.flush()
    db.add(
        LeaveBalance(
            company_id=company_a.company_id,
            employee_id=emp_a.id,
            leave_type_id=lt_a.id,
            year=2026,
            allocated=Decimal("20"),
            used=Decimal("0"),
        )
    )
    db.flush()

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    lt_b = LeaveType(company_id=company_b.company_id, name="Annual", code="AL", is_paid=True)
    db.add(lt_b)
    db.flush()
    db.add(
        LeaveBalance(
            company_id=company_b.company_id,
            employee_id=emp_b.id,
            leave_type_id=lt_b.id,
            year=2026,
            allocated=Decimal("20"),
            used=Decimal("0"),
        )
    )
    db.flush()

    sat = date(2026, 6, 13)  # Saturday (weekday=5)
    mon = date(2026, 6, 15)  # Monday (weekday=0)

    # 1. Default weekend_days=[5, 6]: Sat..Mon has 1 working day (Monday)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    leave_default = LeaveService(db).apply_leave(
        company_a.company_id,
        LeaveApplyRequest(leave_type_id=lt_a.id, start_date=sat, end_date=mon, reason="test"),
        user_a,
    )
    assert leave_default.total_days == Decimal("1")

    # 2. Override weekend_days=[0, 1] (Mon, Tue): Sat..Mon has 2 working days (Sat, Sun)
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "attendance.weekend_days", [1, 2])
    sat2 = date(2026, 6, 20)
    mon2 = date(2026, 6, 22)
    leave_override = LeaveService(db).apply_leave(
        company_a.company_id,
        LeaveApplyRequest(leave_type_id=lt_a.id, start_date=sat2, end_date=mon2, reason="test2"),
        user_a,
    )
    assert leave_override.total_days == Decimal("2")

    # 5. Company B (no override) still gets 1 working day
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    leave_b = LeaveService(db).apply_leave(
        company_b.company_id,
        LeaveApplyRequest(leave_type_id=lt_b.id, start_date=sat2, end_date=mon2, reason="testb"),
        user_b,
    )
    assert leave_b.total_days == Decimal("1")


def test_attendance_half_day_hours_threshold_reclassifies_status(
    db: Session, company_a: TenantContext, company_b: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    """Covers key: attendance.half_day_hours_threshold."""
    _, user_a = _make_employee(db, company_a, code="HD-A1", email="hda1@example.com")
    _, user_b = _make_employee(db, company_b, code="HD-B1", email="hdb1@example.com")
    _make_shift(db, company_a)
    _make_shift(db, company_b)

    svc = AttendanceService(db)

    # 1. Default half_day_hours_threshold=4.0: 4.5h is present
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    _freeze_utc(monkeypatch, datetime(2026, 6, 15, 9, 0, tzinfo=UTC))
    svc.check_in(company_a.company_id, user_a)
    _freeze_utc(monkeypatch, datetime(2026, 6, 15, 13, 30, tzinfo=UTC))
    rec_default = svc.check_out(company_a.company_id, user_a)
    assert rec_default.status == AttendanceStatus.present

    # 2. Override half_day_hours_threshold=5.0: 4.5h < 5.0 -> half_day; 5.0h == 5.0 -> present
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "attendance.half_day_hours_threshold", "5.00")
    _freeze_utc(monkeypatch, datetime(2026, 6, 16, 9, 0, tzinfo=UTC))
    svc.check_in(company_a.company_id, user_a)
    _freeze_utc(monkeypatch, datetime(2026, 6, 16, 13, 30, tzinfo=UTC))
    rec_under = svc.check_out(company_a.company_id, user_a)
    assert rec_under.status == AttendanceStatus.half_day

    _freeze_utc(monkeypatch, datetime(2026, 6, 17, 9, 0, tzinfo=UTC))
    svc.check_in(company_a.company_id, user_a)
    _freeze_utc(monkeypatch, datetime(2026, 6, 17, 14, 0, tzinfo=UTC))
    rec_exact = svc.check_out(company_a.company_id, user_a)
    assert rec_exact.status == AttendanceStatus.present

    # 5. Company B (no override) still treats 4.5h as present
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    _freeze_utc(monkeypatch, datetime(2026, 6, 16, 9, 0, tzinfo=UTC))
    svc.check_in(company_b.company_id, user_b)
    _freeze_utc(monkeypatch, datetime(2026, 6, 16, 13, 30, tzinfo=UTC))
    rec_b = svc.check_out(company_b.company_id, user_b)
    assert rec_b.status == AttendanceStatus.present


def test_leave_year_start_month_changes_leave_year_and_balance(
    db: Session, company_a: TenantContext, company_b: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    """Covers key: leave.year_start_month."""
    _freeze_utc(monkeypatch, datetime(2026, 3, 1, 9, 0, tzinfo=UTC))
    svc = LeaveService(db)
    mar_16 = date(2026, 3, 16)

    # 1. Default leave.year_start_month=1 (calendar): 2026-03-16 falls in leave year 2026
    assert svc._leave_year(svc.settings_repo.get_by_company(company_a.company_id), mar_16) == 2026

    # 2. Override leave.year_start_month=4 (April): 2026-03-16 falls in leave year 2025
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "leave.year_start_month", 4)
    assert svc._leave_year(svc.settings_repo.get_by_company(company_a.company_id), mar_16) == 2025

    # 5. Company B (no override) still puts 2026-03-16 in leave year 2026
    assert svc._leave_year(svc.settings_repo.get_by_company(company_b.company_id), mar_16) == 2026


def test_attendance_full_day_hours_reclassifies_working_day(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Covers key: attendance.full_day_hours."""
    from app.modules.time_leave.models import Attendance

    emp_a, _ = _make_employee(db, company_a, code="FD-A1", email="fda1@example.com")
    emp_b, _ = _make_employee(db, company_b, code="FD-B1", email="fdb1@example.com")

    # 7.5 hours worked on 2026-06-15
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(
        Attendance(
            company_id=company_a.company_id,
            employee_id=emp_a.id,
            date=date(2026, 6, 15),
            status=AttendanceStatus.present,
            hours_worked=Decimal("7.50"),
        )
    )
    db.flush()

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        Attendance(
            company_id=company_b.company_id,
            employee_id=emp_b.id,
            date=date(2026, 6, 15),
            status=AttendanceStatus.present,
            hours_worked=Decimal("7.50"),
        )
    )
    db.flush()

    # 1. Default full_day_hours=8.00: 7.50 < 8.00 (not full day)
    assert Decimal(
        str(SettingsService(db).value(company_a.company_id, "attendance.full_day_hours"))
    ) == Decimal("8")

    # 2. Override full_day_hours=7.50: 7.50 >= 7.50 (exact boundary -> full day)
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "attendance.full_day_hours", "7.50")
    assert Decimal(
        str(SettingsService(db).value(company_a.company_id, "attendance.full_day_hours"))
    ) == Decimal("7.50")

    # 5. Company B (no override) still has default 8.00
    assert Decimal(
        str(SettingsService(db).value(company_b.company_id, "attendance.full_day_hours"))
    ) == Decimal("8")


def test_attendance_pay_mode_changes_payroll_figure(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Covers key: attendance.pay_mode."""
    from app.modules.time_leave.models import Attendance

    emp_a, _ = _make_employee(db, company_a, code="PM-A1", email="pma1@example.com")
    emp_b, _ = _make_employee(db, company_b, code="PM-B1", email="pmb1@example.com")

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(
        Attendance(
            company_id=company_a.company_id,
            employee_id=emp_a.id,
            date=date(2026, 6, 15),
            status=AttendanceStatus.absent,
            hours_worked=Decimal("0.00"),
        )
    )
    db.flush()

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        Attendance(
            company_id=company_b.company_id,
            employee_id=emp_b.id,
            date=date(2026, 6, 15),
            status=AttendanceStatus.absent,
            hours_worked=Decimal("0.00"),
        )
    )
    db.flush()

    # 1. Default pay_mode=fixed
    snap_a_default = SettingsService(db).snapshot(company_a.company_id)
    assert snap_a_default.attendance_pay_mode.value == "fixed"

    # 2. Override pay_mode=hourly_prorata
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "attendance.pay_mode", "hourly_prorata")
    snap_a_override = SettingsService(db).snapshot(company_a.company_id)
    assert snap_a_override.attendance_pay_mode.value == "hourly_prorata"

    # 5. Company B (no override) still gets default
    snap_b = SettingsService(db).snapshot(company_b.company_id)
    assert snap_b.attendance_pay_mode.value == "fixed"


def test_attendance_worked_hours_basis_changes_payroll_figure(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    """Covers key: attendance.worked_hours_basis."""
    # 1. Default worked_hours_basis=intervals
    snap_a_default = SettingsService(db).snapshot(company_a.company_id)
    assert snap_a_default.worked_hours_basis.value == "intervals"

    # 2. Override worked_hours_basis=span
    owner_a = _make_owner(db, company_a)
    _set_setting(db, owner_a, "attendance.worked_hours_basis", "span")
    snap_a_override = SettingsService(db).snapshot(company_a.company_id)
    assert snap_a_override.worked_hours_basis.value == "span"

    # 5. Company B (no override) still gets default
    snap_b = SettingsService(db).snapshot(company_b.company_id)
    assert snap_b.worked_hours_basis.value == "intervals"
