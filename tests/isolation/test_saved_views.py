"""RLS isolation for saved_views and saved_view_shares (saved views)."""

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import SavedView, SavedViewShare, SavedViewVisibility
from tests.conftest import TenantContext


def _view(db: Session, company: TenantContext) -> SavedView:
    bind_tenant_to_session(db, company_id=company.company_id, is_platform_admin=False)
    user = User(
        company_id=company.company_id,
        email=f"sv-iso@{company.company_id}.test",
        hashed_password="x",
        role=UserRole.employee,
        is_active=True,
    )
    db.add(user)
    db.flush()
    view = SavedView(
        company_id=company.company_id,
        entity="employees",
        name="A view",
        is_default=False,
        visibility=SavedViewVisibility.specific,
        columns_json=["first_name"],
        criteria_json=[],
        created_by=user.id,
    )
    db.add(view)
    db.flush()
    db.add(SavedViewShare(company_id=company.company_id, view_id=view.id, role="manager"))
    db.commit()
    return view


def test_a_tenant_cannot_read_another_tenants_saved_views_or_shares(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    view = _view(db, company_a)
    view_id = view.id
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.query(SavedViewShare).filter(SavedViewShare.view_id == view_id).count() == 1

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(SavedView).filter(SavedView.id == view_id).all() == []
    assert db.query(SavedView).count() == 0
    assert db.query(SavedViewShare).filter(SavedViewShare.view_id == view_id).all() == []
    assert db.query(SavedViewShare).count() == 0


def test_a_tenant_cannot_write_another_tenants_share(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    view = _view(db, company_a)
    view_id = view.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(SavedViewShare(company_id=company_a.company_id, view_id=view_id, role="employee"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
