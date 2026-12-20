"""RLS isolation for the package 10 tables: roster, reviewers, forms, entries, hikes."""

import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.performance.models import (
    AppraisalForm,
    AppraisalFormEntry,
    CycleHike,
    CycleMember,
    CycleReviewer,
    PerformanceCycle,
)
from tests.conftest import TenantContext


def _setup(db: Session, company_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """A cycle, an employee and a form of this company; ids only."""
    user_id = db.execute(
        text("SELECT id FROM users WHERE company_id = :c LIMIT 1"), {"c": str(company_id)}
    ).scalar_one()
    emp = Employee(
        company_id=company_id,
        employee_code=f"ISO{uuid.uuid4().hex[:5]}",
        first_name="Iso",
        email=f"iso-{uuid.uuid4().hex[:8]}@example.com",
        hire_date=date(2020, 1, 1),
    )
    cycle = PerformanceCycle(
        company_id=company_id,
        name="Iso cycle",
        start_date=date(2020, 1, 1),
        end_date=date(2020, 12, 31),
        config={"modules": {}},
    )
    db.add_all([emp, cycle])
    db.flush()
    form = AppraisalForm(
        company_id=company_id,
        cycle_id=cycle.id,
        employee_id=emp.id,
        form_type="self",
        author_employee_id=emp.id,
        status="draft",
    )
    db.add(form)
    db.flush()
    return {"cycle": cycle.id, "emp": emp.id, "form": form.id, "user": user_id}


ROWS: dict[str, Callable[[uuid.UUID, dict[str, uuid.UUID]], object]] = {
    "member": lambda c, ids: CycleMember(
        company_id=c, cycle_id=ids["cycle"], employee_id=ids["emp"], source="manual"
    ),
    "reviewer": lambda c, ids: CycleReviewer(
        company_id=c,
        cycle_id=ids["cycle"],
        employee_id=ids["emp"],
        level_order=1,
        reviewer_employee_id=ids["emp"],
        assigned_by="rule",
    ),
    "entry": lambda c, ids: AppraisalFormEntry(
        company_id=c, form_id=ids["form"], method="kra", item_key="k", item_label="K"
    ),
    "hike": lambda c, ids: CycleHike(
        company_id=c,
        cycle_id=ids["cycle"],
        employee_id=ids["emp"],
        current_ctc=Decimal("100.00"),
        hike_percent=Decimal("10.00"),
        new_ctc=Decimal("110.00"),
        status="proposed",
    ),
}


@pytest.mark.parametrize("kind", sorted(ROWS))
def test_a_tenant_cannot_read_another_tenants_row(
    db: Session, company_a: TenantContext, company_b: TenantContext, kind: str
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    ids = _setup(db, company_a.company_id)
    row = ROWS[kind](company_a.company_id, ids)
    db.add(row)
    db.commit()
    model = type(row)
    row_id = row.id  # type: ignore[attr-defined]
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(model).filter(model.id == row_id).all() == []  # type: ignore[attr-defined]
    assert db.query(AppraisalForm).filter(AppraisalForm.id == ids["form"]).all() == []


@pytest.mark.parametrize("kind", sorted(ROWS))
def test_a_tenant_cannot_write_another_tenants_row(
    db: Session, company_a: TenantContext, company_b: TenantContext, kind: str
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    ids = _setup(db, company_a.company_id)
    db.commit()
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(ROWS[kind](company_a.company_id, ids))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()


def test_a_tenant_cannot_write_a_form_for_another_tenant(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    ids = _setup(db, company_a.company_id)
    db.commit()
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        AppraisalForm(
            company_id=company_a.company_id,
            cycle_id=ids["cycle"],
            employee_id=ids["emp"],
            form_type="manager",
            author_employee_id=ids["emp"],
            level_order=1,
            status="draft",
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
