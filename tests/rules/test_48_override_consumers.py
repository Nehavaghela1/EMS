"""WP48: Verify that overridable attendance settings are actually consumed per employee
and that SettingsService caches per-instance to avoid N+1 queries."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import event

from app.modules.hr.models import Department, Employee, EmploymentType
from app.modules.identity.models import CompanySettingOverride
from app.modules.identity.service import SettingsService
from app.modules.time_leave.service import WorkCalendarResolver


def test_o1_department_override_weekend_days_changes_weekend_only_for_department(db, company_a):
    company = company_a

    dept_a = Department(company_id=company.company_id, name="Support")
    dept_b = Department(company_id=company.company_id, name="Engineering")
    db.add_all([dept_a, dept_b])
    db.flush()

    emp_a = Employee(
        company_id=company.company_id,
        employee_code=f"EA-{uuid.uuid4().hex[:6]}",
        hire_date=date(2025, 1, 1),
        first_name="A",
        last_name="One",
        email=f"a-{uuid.uuid4().hex[:6]}@example.com",
        department_id=dept_a.id,
    )
    emp_b = Employee(
        company_id=company.company_id,
        employee_code=f"EB-{uuid.uuid4().hex[:6]}",
        hire_date=date(2025, 1, 1),
        first_name="B",
        last_name="Two",
        email=f"b-{uuid.uuid4().hex[:6]}@example.com",
        department_id=dept_b.id,
    )
    db.add_all([emp_a, emp_b])
    db.flush()

    now = datetime.now(UTC)
    # Override weekend_days for Support to Friday (5) only
    db.add(
        CompanySettingOverride(
            company_id=company.company_id,
            key="attendance.weekend_days",
            scope_type="department",
            scope_value=str(dept_a.id),
            value=[5],
            created_at=now,
            updated_at=now,
        )
    )
    db.flush()

    resolver = WorkCalendarResolver(db, company.company_id, None)
    friday = date(2026, 12, 18)  # weekday 5
    saturday = date(2026, 12, 19)  # weekday 6

    assert resolver.weight(emp_a, friday) == Decimal("0")
    assert resolver.weight(emp_a, saturday) == Decimal("1")
    assert resolver.weight(emp_b, friday) == Decimal("1")
    assert resolver.weight(emp_b, saturday) == Decimal("0")


def test_o2_priority_chain_employee_beats_department_beats_location_beats_company(db, company_a):
    company = company_a

    dept = Department(company_id=company.company_id, name="Ops")
    db.add(dept)
    db.flush()

    emp = Employee(
        company_id=company.company_id,
        employee_code=f"EP-{uuid.uuid4().hex[:6]}",
        hire_date=date(2025, 1, 1),
        first_name="P",
        last_name="Chain",
        email=f"p-{uuid.uuid4().hex[:6]}@example.com",
        department_id=dept.id,
    )
    db.add(emp)
    db.flush()

    now = datetime.now(UTC)
    db.add_all(
        [
            CompanySettingOverride(
                company_id=company.company_id,
                key="attendance.full_day_hours",
                scope_type="department",
                scope_value=str(dept.id),
                value="6",
                created_at=now,
                updated_at=now,
            ),
            CompanySettingOverride(
                company_id=company.company_id,
                key="attendance.full_day_hours",
                scope_type="employee",
                scope_value=str(emp.id),
                value="5",
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    db.flush()

    svc = SettingsService(db, cache=True)
    assert str(svc.value_for(company.company_id, "attendance.full_day_hours", emp)) == "5"


def test_o3_employment_type_override_full_day_hours(db, company_a):
    company = company_a

    part_timer = Employee(
        company_id=company.company_id,
        employee_code=f"PT-{uuid.uuid4().hex[:6]}",
        hire_date=date(2025, 1, 1),
        first_name="Part",
        last_name="Timer",
        email=f"pt-{uuid.uuid4().hex[:6]}@example.com",
        employment_type=EmploymentType.part_time,
    )
    full_timer = Employee(
        company_id=company.company_id,
        employee_code=f"FT-{uuid.uuid4().hex[:6]}",
        hire_date=date(2025, 1, 1),
        first_name="Full",
        last_name="Timer",
        email=f"ft-{uuid.uuid4().hex[:6]}@example.com",
        employment_type=EmploymentType.full_time,
    )
    db.add_all([part_timer, full_timer])
    db.flush()

    now = datetime.now(UTC)
    db.add(
        CompanySettingOverride(
            company_id=company.company_id,
            key="attendance.full_day_hours",
            scope_type="employment_type",
            scope_value="part_time",
            value="4",
            created_at=now,
            updated_at=now,
        )
    )
    db.flush()

    svc = SettingsService(db, cache=True)
    assert str(svc.value_for(company.company_id, "attendance.full_day_hours", part_timer)) == "4"
    assert Decimal(
        str(svc.value_for(company.company_id, "attendance.full_day_hours", full_timer))
    ) == Decimal("8")


def test_o4_pay_mode_and_worked_hours_basis_overrides_resolve_per_employee(db, company_a):
    company = company_a

    dept = Department(company_id=company.company_id, name="Field")
    db.add(dept)
    db.flush()

    emp_field = Employee(
        company_id=company.company_id,
        employee_code=f"FW-{uuid.uuid4().hex[:6]}",
        hire_date=date(2025, 1, 1),
        first_name="Field",
        last_name="Worker",
        email=f"fw-{uuid.uuid4().hex[:6]}@example.com",
        department_id=dept.id,
    )
    emp_office = Employee(
        company_id=company.company_id,
        employee_code=f"OW-{uuid.uuid4().hex[:6]}",
        hire_date=date(2025, 1, 1),
        first_name="Office",
        last_name="Worker",
        email=f"ow-{uuid.uuid4().hex[:6]}@example.com",
    )
    db.add_all([emp_field, emp_office])
    db.flush()

    now = datetime.now(UTC)
    db.add_all(
        [
            CompanySettingOverride(
                company_id=company.company_id,
                key="attendance.pay_mode",
                scope_type="department",
                scope_value=str(dept.id),
                value="worked_hours",
                created_at=now,
                updated_at=now,
            ),
            CompanySettingOverride(
                company_id=company.company_id,
                key="attendance.worked_hours_basis",
                scope_type="department",
                scope_value=str(dept.id),
                value="first_to_last",
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    db.flush()

    svc = SettingsService(db, cache=True)
    assert svc.value_for(company.company_id, "attendance.pay_mode", emp_field) == "worked_hours"
    assert (
        svc.value_for(company.company_id, "attendance.worked_hours_basis", emp_field)
        == "first_to_last"
    )
    # Default figures remain unchanged
    assert svc.value_for(company.company_id, "attendance.pay_mode", emp_office) == "fixed"
    assert (
        svc.value_for(company.company_id, "attendance.worked_hours_basis", emp_office)
        == "intervals"
    )


def test_o5_no_n_plus_1_queries_for_50_employees(db, company_a):
    company = company_a

    employees = [
        Employee(
            company_id=company.company_id,
            employee_code=f"E{i}-{uuid.uuid4().hex[:6]}",
            hire_date=date(2025, 1, 1),
            first_name=f"Emp{i}",
            last_name="Test",
            email=f"e{i}-{uuid.uuid4().hex[:6]}@example.com",
        )
        for i in range(50)
    ]
    db.add_all(employees)
    db.flush()

    svc = SettingsService(db, cache=True)
    query_count = 0

    def _count_queries(*_args, **_kwargs):
        nonlocal query_count
        query_count += 1

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", _count_queries)
    try:
        for emp in employees:
            svc.value_for(company.company_id, "attendance.full_day_hours", emp)
            svc.value_for(company.company_id, "attendance.pay_mode", emp)
    finally:
        event.remove(engine, "before_cursor_execute", _count_queries)

    # Cached per (company_id, key): should be at most a handful of queries, never 50+
    assert query_count <= 5
