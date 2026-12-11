"""RLS isolation for work_calendars (phase 7, package 7.2)."""

import uuid

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import CompanyLocation
from app.modules.time_leave.models import WorkCalendar
from tests.conftest import TenantContext


def _calendar(db: Session, tenant: TenantContext) -> tuple[uuid.UUID, uuid.UUID]:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    loc = CompanyLocation(
        company_id=tenant.company_id,
        name=f"L {uuid.uuid4().hex[:4]}",
        code=f"L{uuid.uuid4().hex[:4].upper()}",
        country="IN",
        is_active=True,
    )
    db.add(loc)
    db.flush()
    cal = WorkCalendar(
        company_id=tenant.company_id,
        name="C",
        location_id=loc.id,
        weekend_days=[7],
        saturday_off_weeks=[],
        half_day_weekdays=[],
    )
    db.add(cal)
    db.commit()
    return loc.id, cal.id


def test_a_tenant_cannot_read_another_tenants_calendar(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, cal_id = _calendar(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(WorkCalendar).filter_by(id=cal_id).all() == []


def test_a_tenant_cannot_write_another_tenants_calendar(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    loc_id, _ = _calendar(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        WorkCalendar(
            company_id=company_a.company_id,
            name="X",
            location_id=loc_id,
            weekend_days=[6],
            saturday_off_weeks=[],
            half_day_weekdays=[],
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
