"""RLS isolation for the package 6 asset tables: asset_categories, asset_returns,
asset_damages, asset_photos — and the three older asset tables whose policy package 6
corrected to the standard platform flag."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import (
    Asset,
    AssetAssignment,
    AssetCategory,
    AssetDamage,
    AssetPhoto,
    AssetReturn,
    Employee,
)
from tests.conftest import TenantContext

TABLES = (AssetCategory, AssetReturn, AssetDamage, AssetPhoto)


def _seed(db: Session, cid: uuid.UUID) -> None:
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    emp = Employee(
        company_id=cid,
        employee_code=f"I{uuid.uuid4().hex[:6]}",
        first_name="I",
        last_name="So",
        email=f"{uuid.uuid4().hex[:6]}@iso.test",
        hire_date=date(2024, 1, 1),
    )
    cat = AssetCategory(company_id=cid, name="Phones", code="PH")
    db.add_all([emp, cat])
    db.flush()
    asset = Asset(
        company_id=cid, asset_code="P-1", name="Phone", category="Phones", category_id=cat.id
    )
    db.add(asset)
    db.flush()
    asg = AssetAssignment(
        company_id=cid, asset_id=asset.id, employee_id=emp.id, assigned_on=date(2026, 1, 1)
    )
    db.add(asg)
    db.flush()
    ret = AssetReturn(
        company_id=cid,
        assignment_id=asg.id,
        submitted_by=emp.id,
        submitted_to_head=emp.id,
        submitted_at=utcnow(),
    )
    db.add(ret)
    db.flush()
    db.add_all(
        [
            AssetDamage(
                company_id=cid,
                return_id=ret.id,
                defect_level="minor",
                detail="scratch",
                assessed_value=Decimal("10.00"),
                proposed_recovery=Decimal("10.00"),
            ),
            AssetPhoto(
                company_id=cid,
                return_id=ret.id,
                stage="submission",
                file_url="/files/x/url",
                uploaded_at=utcnow(),
            ),
        ]
    )
    db.commit()


def test_another_tenant_sees_none_of_the_rows(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _seed(db, company_a.company_id)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert all(db.query(t).count() == 1 for t in TABLES)

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert [db.query(t).count() for t in TABLES] == [0, 0, 0, 0]
    assert db.query(Asset).count() == 0
    assert db.query(AssetAssignment).count() == 0


def test_the_platform_flag_reads_every_asset_table(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _seed(db, company_a.company_id)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=True)
    for table in (
        "asset_categories",
        "asset_returns",
        "asset_damages",
        "asset_photos",
        "assets",
        "asset_assignments",
    ):
        n = db.execute(
            text(f"SELECT count(*) FROM {table} WHERE company_id = :c"),
            {"c": company_a.company_id},
        ).scalar()
        assert n and n >= 1, table


def test_a_tenant_cannot_write_a_category_for_another(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(AssetCategory(company_id=company_a.company_id, name="X", code="X"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
