"""The employee list filters by designation, grade and employment type (saved views
criteria use them). Each filter returns only matching employees; an id from another
company returns an empty list, never other data."""

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Designation, Employee, EmploymentTypeOption, Grade
from tests.conftest import TenantContext

URL = "/api/v1/employees"


def _two(db: Session, model: type, company_id: uuid.UUID) -> list[uuid.UUID]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    ids = list(
        db.scalars(
            select(model.id).where(model.company_id == company_id).order_by(model.name).limit(2)  # type: ignore[attr-defined]
        )
    )
    assert len(ids) == 2
    return ids


def _employee(db: Session, company_id: uuid.UUID, **fields: uuid.UUID) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    code = f"LF{uuid.uuid4().hex[:8].upper()}"
    emp = Employee(
        company_id=company_id,
        employee_code=code,
        first_name="Filter",
        last_name=code,
        email=f"{code.lower()}@example.test",
        hire_date=datetime.now(UTC).date(),
        **fields,
    )
    db.add(emp)
    db.commit()
    return emp.id


def _listed(client: TestClient, headers: dict[str, str], **params: str) -> set[str]:
    resp = client.get(URL, params={**params, "limit": "100"}, headers=headers)
    assert resp.status_code == 200, resp.text
    return {e["id"] for e in resp.json()["items"]}


def test_designation_grade_and_employment_type_filters(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    cases = [
        ("designation_id", Designation),
        ("grade_id", Grade),
        ("employment_type_id", EmploymentTypeOption),
    ]
    for param, model in cases:
        first, second = _two(db, model, company_a.company_id)
        other_company_id = _two(db, model, company_b.company_id)[0]
        match = _employee(db, company_a.company_id, **{param: first})
        miss = _employee(db, company_a.company_id, **{param: second})
        b_emp = _employee(db, company_b.company_id, **{param: other_company_id})

        got = _listed(client, company_a.hr_headers, **{param: str(first)})
        assert str(match) in got, param
        assert str(miss) not in got, param
        bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
        for emp_id in got:
            emp = db.get(Employee, uuid.UUID(emp_id))
            assert emp is not None and getattr(emp, param) == first, param

        # Another company's id: an empty list, not that company's employees.
        assert _listed(client, company_a.hr_headers, **{param: str(other_company_id)}) == set()
        assert str(b_emp) not in _listed(client, company_a.hr_headers)
