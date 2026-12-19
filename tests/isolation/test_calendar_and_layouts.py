"""RLS isolation for calendar_events and dashboard_layouts (package UI-03)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import CalendarEvent, DashboardLayout
from tests.conftest import TenantContext


def _user(db: Session, company: TenantContext) -> User:
    bind_tenant_to_session(db, company_id=company.company_id, is_platform_admin=False)
    user = User(
        company_id=company.company_id,
        email=f"cal-iso@{company.company_id}.test",
        hashed_password="x",
        role=UserRole.employee,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def test_a_tenant_cannot_read_another_tenants_calendar_or_layouts(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    user = _user(db, company_a)
    event = CalendarEvent(
        company_id=company_a.company_id,
        owner_user_id=user.id,
        title="Private",
        event_date=utcnow().date(),
        kind="note",
    )
    layout = DashboardLayout(
        company_id=company_a.company_id,
        user_id=user.id,
        dashboard_type="employee",
        cards_json=[{"id": "goals", "visible": True}],
    )
    db.add_all([event, layout])
    db.commit()
    event_id, layout_id = event.id, layout.id

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.query(CalendarEvent).filter(CalendarEvent.id == event_id).count() == 1
    assert db.query(DashboardLayout).filter(DashboardLayout.id == layout_id).count() == 1

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(CalendarEvent).count() == 0
    assert db.query(DashboardLayout).count() == 0


@pytest.mark.parametrize("table", ["calendar", "layout"])
def test_a_tenant_cannot_write_into_another_tenant(
    db: Session, company_a: TenantContext, company_b: TenantContext, table: str
):
    user = _user(db, company_a)
    db.commit()
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    if table == "calendar":
        db.add(
            CalendarEvent(
                company_id=company_a.company_id,
                owner_user_id=user.id,
                title="x",
                event_date=utcnow().date(),
                kind="note",
            )
        )
    else:
        db.add(
            DashboardLayout(
                company_id=company_a.company_id,
                user_id=user.id,
                dashboard_type="employee",
                cards_json=[],
            )
        )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
