"""locale.timezone reaches the sites converted from raw UTC dates (work_prompt_21 Part A).

Each test freezes one instant, 2026-06-15 20:00 UTC, which is already 2026-06-16 in
Asia/Kolkata (the default). A company switched to UTC is still on 2026-06-15. The
frozen instant is fixed on purpose: every date compared here is derived from it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationError
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee, ResignationStatus
from app.modules.hr.schemas import EmployeeEducationCreate
from app.modules.hr.service import EmployeeSectionService
from app.modules.platform.models import Notification
from app.modules.time_leave.models import Holiday
from app.modules.time_leave.service import HolidayService
from tests.conftest import TenantContext
from tests.integration.test_config_effects_attendance import (
    _make_employee,
    _make_owner,
    _set_setting,
)

INSTANT = datetime(2026, 6, 15, 20, 0, tzinfo=UTC)
KOLKATA_DAY = date(2026, 6, 16)
UTC_DAY = date(2026, 6, 15)


def _freeze(monkeypatch: pytest.MonkeyPatch, instant: datetime) -> None:
    import app.core.time as core_time
    import app.modules.hr.service as hr_svc
    import app.modules.time_leave.service as tl_svc
    import app.workers.tasks.hr as hr_tasks

    for module in (core_time, hr_svc, tl_svc, hr_tasks):
        monkeypatch.setattr(module, "utcnow", lambda: instant)


def _task_db(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    import app.workers.tasks.hr as hr_tasks

    wrapped = MagicMock(wraps=db)
    wrapped.close = MagicMock()
    monkeypatch.setattr(hr_tasks, "get_task_db_session", lambda: wrapped)


def test_education_future_date_uses_company_today(
    db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    """hr/schemas.py (4): the not-in-the-future check moved to the service, on the
    company's today."""
    _freeze(monkeypatch, INSTANT)
    emp, _ = _make_employee(db, company_a, code="TZ-EDU", email="tzedu@example.com")
    owner = _make_owner(db, company_a)
    data = EmployeeEducationCreate(
        institution="University", degree="BSc", start_date=KOLKATA_DAY
    ).model_dump(mode="python")

    # Kolkata: 2026-06-16 is today, so it is not in the future.
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    entry = EmployeeSectionService(db).create_entry(
        company_a.company_id, emp.id, "education", dict(data), owner
    )
    assert entry.start_date == KOLKATA_DAY

    # UTC: the same date is tomorrow.
    _set_setting(db, owner, "locale.timezone", "UTC")
    with pytest.raises(ValidationError) as refused:
        EmployeeSectionService(db).create_entry(
            company_a.company_id, emp.id, "education", dict(data), owner
        )
    assert refused.value.details["errors"][0]["msg"] == "Date cannot be in the future."


def test_holidays_default_year_uses_company_today(
    db: Session, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    """time_leave/router.py: no year given lists the company's current year."""
    new_year_eve = datetime(2026, 12, 31, 20, 0, tzinfo=UTC)  # 2027-01-01 01:30 in Kolkata
    _freeze(monkeypatch, new_year_eve)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(Holiday(company_id=company_a.company_id, name="Old", date=date(2026, 12, 25)))
    db.add(Holiday(company_id=company_a.company_id, name="New", date=date(2027, 1, 26)))
    db.flush()

    assert [h.name for h in HolidayService(db).list_holidays(company_a.company_id)] == ["New"]

    owner = _make_owner(db, company_a)
    _set_setting(db, owner, "locale.timezone", "UTC")
    assert [h.name for h in HolidayService(db).list_holidays(company_a.company_id)] == ["Old"]


def _approved_exit(db: Session, tenant: TenantContext, code: str, last_day: date) -> uuid.UUID:
    emp, _ = _make_employee(db, tenant, code=code, email=f"{code.lower()}@example.com")
    emp.resignation_status = ResignationStatus.approved
    emp.last_working_date = last_day
    emp_id = emp.id
    db.commit()
    return emp_id


def test_apply_due_exits_uses_each_company_today(
    db: Session,
    company_a: TenantContext,
    company_b: TenantContext,
    monkeypatch: pytest.MonkeyPatch,
):
    """workers/tasks/hr.py apply_due_exits_task: a last working day of 2026-06-15 has
    passed in Kolkata (2026-06-16) but not in a UTC company (still 2026-06-15)."""
    from app.workers.tasks.hr import apply_due_exits_task

    _freeze(monkeypatch, INSTANT)
    emp_a_id = _approved_exit(db, company_a, "TZ-EXA", UTC_DAY)
    emp_b_id = _approved_exit(db, company_b, "TZ-EXB", UTC_DAY)
    _set_setting(db, _make_owner(db, company_b), "locale.timezone", "UTC")

    _task_db(monkeypatch, db)
    result = apply_due_exits_task()
    assert result == {"applied_count": 1, "error_count": 0}

    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    assert db.get(Employee, emp_a_id).is_active is False
    assert db.get(Employee, emp_b_id).is_active is True


def test_probation_due_soon_uses_each_company_today(
    db: Session,
    company_a: TenantContext,
    company_b: TenantContext,
    monkeypatch: pytest.MonkeyPatch,
):
    """workers/tasks/hr.py notify_probations_due_soon_task: a probation ending
    2026-06-15 is already past in Kolkata, and still today in a UTC company."""
    from app.workers.tasks.hr import notify_probations_due_soon_task

    _freeze(monkeypatch, INSTANT)
    ids = {}
    for tenant, code in ((company_a, "TZ-PRA"), (company_b, "TZ-PRB")):
        emp, _ = _make_employee(db, tenant, code=code, email=f"{code.lower()}@example.com")
        emp.probation_end_date = UTC_DAY
        emp.probation_status = "pending"
        ids[tenant.company_id] = emp.id
        db.commit()
    _make_owner(db, company_a)
    _set_setting(db, _make_owner(db, company_b), "locale.timezone", "UTC")

    _task_db(monkeypatch, db)
    notify_probations_due_soon_task()

    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    notified = {
        n.entity_id
        for n in db.query(Notification).filter(Notification.type == "probation_due_soon").all()
    }
    assert ids[company_a.company_id] not in notified
    assert ids[company_b.company_id] in notified
