"""Package 2.2 — existing settings moved into the registry.

M1  The data migration copies only values that differ from the default, for the five
    moved fields (four attendance columns and the three notice periods).
M2  The attendance-settings route reads and writes the registry; the old columns are
    no longer written. Its response and audit row keep their shape.
M3  The notice-period route reads and writes the registry; a new employee takes the
    registry value; the old JSON column is no longer written.
M4  Attendance, leave, payroll and projects read through the registry: full-day hours
    changed on the settings screen change a project's standard monthly hours.
M5  The typed settings stay in their columns and are written there: weekend days,
    payroll basis, and the leave year (January is a calendar year, any other month a
    financial-style year starting then).
M6  Rules across settings hold on the generic route too: half day > full day is 422.
M7  Each setting asks its own permission key: a manager sees locale settings but not
    attendance, leave-year or payroll settings.
M8  A company with no settings row reads as before: no snapshot, January leave year.
"""

import importlib.util
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import (
    Company,
    CompanySettings,
    CompanySettingValue,
    LeaveYearType,
    PayrollWorkingDaysBasis,
    UserRole,
)
from app.modules.identity.service import CompanySettingsReader, SettingsService
from tests.conftest import TenantContext, _make_user_headers

URL = "/api/v1/companies/me/settings"
ATT = "/api/v1/companies/attendance-settings"
NOTICE = "/api/v1/companies/notice-period-defaults"

_MIGRATION = Path(__file__).resolve().parents[2] / (
    "alembic/versions/d7a3c5e8f1b2_move_settings_into_registry.py"
)


@pytest.fixture
def owner_a(db: Session, company_a: TenantContext) -> dict[str, str]:
    headers = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    return headers


def _registry(db: Session, company_id: uuid.UUID) -> dict[str, object]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    rows = db.scalars(
        select(CompanySettingValue).where(CompanySettingValue.company_id == company_id)
    )
    return {r.key: r.value for r in rows}


def _settings_row(db: Session, company_id: uuid.UUID) -> CompanySettings:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    db.expire_all()
    return db.scalars(select(CompanySettings).where(CompanySettings.company_id == company_id)).one()


def test_M1_the_copy_takes_only_values_that_differ():
    spec = importlib.util.spec_from_file_location("move_settings", _MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    untouched = SimpleNamespace(
        full_day_hours=Decimal("8.00"),
        half_day_hours_threshold=Decimal("4.00"),
        attendance_pay_mode="fixed",
        worked_hours_basis="intervals",
    )
    assert module._values_for(untouched, {"L1": 30, "L2": 30, "L3": 30}) == {}
    assert module._values_for(None, None) == {}

    changed = SimpleNamespace(
        full_day_hours=Decimal("7.5"),
        half_day_hours_threshold=Decimal("4.00"),
        attendance_pay_mode="hourly_prorata",
        worked_hours_basis="span",
    )
    assert module._values_for(changed, {"L1": 30, "L3": 90}) == {
        "attendance.full_day_hours": "7.50",
        "attendance.pay_mode": "hourly_prorata",
        "attendance.worked_hours_basis": "span",
        "hr.notice_period_days_l3": 90,
    }


def test_M2_attendance_route_uses_the_registry(
    client: TestClient, db: Session, company_a: TenantContext
):
    body = {"full_day_hours": "7.5", "attendance_pay_mode": "hourly_prorata"}
    resp = client.put(ATT, headers=company_a.hr_headers, json=body)
    assert resp.status_code == 200, resp.text
    assert resp.json()["full_day_hours"] == "7.50"
    assert resp.json()["attendance_pay_mode"] == "hourly_prorata"

    assert _registry(db, company_a.company_id) == {
        "attendance.full_day_hours": "7.50",
        "attendance.pay_mode": "hourly_prorata",
    }
    row = _settings_row(db, company_a.company_id)
    assert row.full_day_hours == Decimal("8")  # the old column is no longer written

    again = client.get(ATT, headers=company_a.hr_headers).json()
    assert (again["full_day_hours"], again["attendance_pay_mode"]) == ("7.50", "hourly_prorata")

    bad = client.put(ATT, headers=company_a.hr_headers, json={"half_day_hours_threshold": "9"})
    assert bad.status_code == 422, bad.text


def test_M3_notice_periods_use_the_registry(
    client: TestClient, db: Session, company_a: TenantContext
):
    resp = client.put(NOTICE, headers=company_a.hr_headers, json={"L1": 30, "L2": 45, "L3": 90})
    assert resp.status_code == 200, resp.text
    assert _registry(db, company_a.company_id) == {
        "hr.notice_period_days_l2": 45,
        "hr.notice_period_days_l3": 90,
    }
    assert client.get(NOTICE, headers=company_a.hr_headers).json() == {
        "L1": 30,
        "L2": 45,
        "L3": 90,
    }
    company = db.get(Company, company_a.company_id)
    assert company is not None and company.notice_period_defaults is None

    emp = client.post(
        "/api/v1/employees",
        headers=company_a.hr_headers,
        json={
            "first_name": "Notice",
            "email": f"{uuid.uuid4().hex[:8]}@example.com",
            "hire_date": (utcnow().date() - timedelta(days=365)).isoformat(),
            "level": "L3",
        },
    )
    assert emp.status_code == 201, emp.text
    assert emp.json()["notice_period_days"] == 90


def test_M4_consumers_read_through_the_registry(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    from app.modules.projects.service import ProjectService

    on = date(2026, 6, 15)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    before = ProjectService(db).get_standard_monthly_hours(company_a.company_id, on)

    resp = client.put(URL, headers=owner_a, json={"values": {"attendance.full_day_hours": "6"}})
    assert resp.status_code == 200, resp.text

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    after = ProjectService(db).get_standard_monthly_hours(company_a.company_id, on)
    assert after == (before / 8 * 6).quantize(Decimal("0.01"))
    view = CompanySettingsReader(db).get_by_company(company_a.company_id)
    assert view is not None and view.full_day_hours == Decimal("6.00")


def test_M5_typed_settings_stay_in_their_columns(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    values = {
        "attendance.weekend_days": [7],
        "payroll.working_days_basis": "fixed_30",
        "leave.year_start_month": 1,
    }
    resp = client.put(URL, headers=owner_a, json={"values": values})
    assert resp.status_code == 200, resp.text
    assert _registry(db, company_a.company_id) == {}
    row = _settings_row(db, company_a.company_id)
    assert row.weekend_days == [7]
    assert row.payroll_working_days_basis == PayrollWorkingDaysBasis.fixed_30
    assert row.leave_year_type == LeaveYearType.calendar

    resp = client.put(URL, headers=owner_a, json={"values": {"leave.year_start_month": 7}})
    assert resp.status_code == 200, resp.text
    row = _settings_row(db, company_a.company_id)
    assert (row.leave_year_type, row.leave_year_start_month) == (LeaveYearType.financial, 7)
    item = next(s for s in resp.json()["settings"] if s["key"] == "leave.year_start_month")
    assert (item["value"], item["default"], item["is_overridden"]) == (7, 4, True)


@pytest.mark.parametrize(
    "values",
    [
        {"attendance.half_day_hours_threshold": "9"},
        {"attendance.full_day_hours": "3"},
        {"attendance.weekend_days": []},
        {"attendance.weekend_days": [1, 2, 3, 4, 5, 6, 7]},
        {"leave.year_start_month": 13},
        {"leave.year_start_month": 1.5},
        {"payroll.working_days_basis": "fixed_31"},
        {"hr.notice_period_days_l1": 366},
    ],
)
def test_M6_rules_hold_on_the_generic_route(
    client: TestClient, db: Session, company_a: TenantContext, owner_a, values: dict
):
    resp = client.put(URL, headers=owner_a, json={"values": values})
    assert resp.status_code == 422, resp.text
    assert _registry(db, company_a.company_id) == {}


def test_M7_each_setting_asks_its_own_permission(client: TestClient, company_a: TenantContext):
    manager = {
        s["key"] for s in client.get(URL, headers=company_a.manager_headers).json()["settings"]
    }
    assert {"locale.timezone", "locale.date_format", "locale.name_display"} <= manager
    assert "leave.year_start_month" in manager  # leave types: every role may view
    # The settings a manager must not see: attendance, payroll and notice periods.
    # (Other hr.* settings, such as which profile fields need approval (4.3) and the
    # employee code format (6.2), are visible to every role on purpose.)
    assert not any(
        k.startswith(("attendance.", "payroll.", "hr.notice_period")) for k in manager
    )
    refused = client.put(
        URL, headers=company_a.manager_headers, json={"values": {"attendance.full_day_hours": "6"}}
    )
    assert refused.status_code == 422, refused.text  # unseen setting answers as unknown

    hr = {s["key"] for s in client.get(URL, headers=company_a.hr_headers).json()["settings"]}
    assert {
        "attendance.full_day_hours",
        "payroll.working_days_basis",
        "hr.notice_period_days_l1",
    } <= hr


def test_M8_no_settings_row_reads_as_before(db: Session, company_a: TenantContext):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.query(CompanySettings).filter(CompanySettings.company_id == company_a.company_id).delete()
    db.flush()
    assert CompanySettingsReader(db).get_by_company(company_a.company_id) is None
    assert SettingsService(db).value(company_a.company_id, "leave.year_start_month") == 1
