"""RLS isolation for the seven appraisal-template tables (package 4).

A direct query as another tenant must return zero rows from every one of them,
and a write tagged with another tenant's company_id must be refused.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.performance.models import (
    AppraisalTemplate,
    AppraisalTemplateReviewerLevel,
    AppraisalTemplateSection,
    AppraisalTemplateWeight,
    MultiRaterType,
    PerformanceCycle,
    RatingBand,
    ReviewRater,
)
from tests.conftest import TenantContext

SEVEN = (
    AppraisalTemplate,
    AppraisalTemplateSection,
    AppraisalTemplateReviewerLevel,
    MultiRaterType,
    ReviewRater,
    RatingBand,
    AppraisalTemplateWeight,
)


def _employee(db: Session, company: TenantContext, code: str) -> Employee:
    user = User(
        company_id=company.company_id,
        email=f"{code}@{company.company_id}.test",
        hashed_password="x",
        role=UserRole.employee,
        is_active=True,
    )
    db.add(user)
    db.flush()
    emp = Employee(
        company_id=company.company_id,
        user_id=user.id,
        employee_code=code,
        first_name="Iso",
        last_name=code,
        email=user.email,
        hire_date=datetime.now(UTC).date(),
    )
    db.add(emp)
    db.flush()
    return emp


def _seed(db: Session, company: TenantContext) -> AppraisalTemplate:
    cid = company.company_id
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    t = AppraisalTemplate(company_id=cid, name="Iso template")
    db.add(t)
    db.flush()
    db.add(
        AppraisalTemplateSection(
            company_id=cid, template_id=t.id, review_type="self", method="goals"
        )
    )
    db.add(AppraisalTemplateReviewerLevel(company_id=cid, template_id=t.id, level_order=1))
    db.add(
        RatingBand(
            company_id=cid,
            template_id=t.id,
            name="All",
            min_score=Decimal("0"),
            max_score=Decimal("5"),
        )
    )
    db.add(
        AppraisalTemplateWeight(
            company_id=cid, template_id=t.id, method="goals", weight=Decimal("100")
        )
    )
    rtype = MultiRaterType(company_id=cid, name="Peers")
    db.add(rtype)
    cycle = PerformanceCycle(
        company_id=cid,
        name="Iso cycle",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        template_id=t.id,
    )
    db.add(cycle)
    db.flush()
    a = _employee(db, company, "ISO-A")
    b = _employee(db, company, "ISO-B")
    db.add(
        ReviewRater(
            company_id=cid,
            cycle_id=cycle.id,
            employee_id=a.id,
            rater_id=b.id,
            rater_type_id=rtype.id,
        )
    )
    db.commit()
    return t


def test_another_tenant_sees_zero_rows_in_all_seven_tables(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _seed(db, company_a)

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    for model in SEVEN:
        assert db.query(model).count() == 1, model.__tablename__

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    for model in SEVEN:
        assert db.query(model).count() == 0, model.__tablename__


def test_the_platform_bypass_flag_reads_all_seven(db: Session, company_a: TenantContext):
    """The policy uses the same 'on' flag the app sets (app/db/rls.py)."""
    _seed(db, company_a)
    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    for model in SEVEN:
        assert db.query(model).count() >= 1, model.__tablename__


def test_a_tenant_cannot_write_into_another_tenants_template(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    t = _seed(db, company_a)
    template_id = t.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        AppraisalTemplateWeight(
            company_id=company_a.company_id,
            template_id=template_id,
            method="kra",
            weight=Decimal("10"),
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
