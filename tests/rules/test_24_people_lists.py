"""Work prompt 24 — designations, grades and employment types.

P1  A company starts with the lists ticked: 40 designations, grades L1 to L3 in order,
    seven employment types (consultant and apprentice included, each with a pay
    category).
P2  Each list: create, rename, reorder, deactivate. A deactivated row leaves the
    active list.
P3  A rename reaches the employees: a designation's name is their position, a grade's
    code is their level.
P4  A row an employee points at cannot be deleted (409), only deactivated; an unused
    one can be deleted. An employment type in use keeps its pay category (409).
P5  Another company's row answers 404 to change and delete, and never shows in a list.
P6  Owner and HR admin change the lists; manager and employee only read them.
P7  Duplicates are refused (409): the same name ignoring case, the same title in
    another spelling ("Sr. Software Engineer"), the same code.
P8  Employees resolve to list rows: a title in any spelling links to the one
    designation, an unknown title becomes a new designation, an unknown or switched-off
    grade or designation is refused, a type id sets the pay category payroll reads.
P9  Reorder must send every row exactly once (422).
P10 The migration backfill: two spellings of one title become one designation named by
    the most common spelling; a shipped title links to the shipped row; a company with
    no lists gets all three; running it twice adds nothing.
P11 The models and the migration agree on the three tables and the employee columns.

Department parent (same company only, no loops) is package 6.1:
tests/rules/test_6_1_department_tree.py D3 and D4.
"""

import importlib.util
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

from app.core.config import settings
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.db.seed.people_lists import DEFAULT_DESIGNATIONS
from app.modules.hr.models import Designation, Employee, EmploymentTypeOption, Grade
from app.modules.identity.models import Company, CompanyStatus
from tests.conftest import TenantContext

URL = "/api/v1/people-lists"
KINDS = ["designations", "grades", "employment-types"]


def _list(client: TestClient, tenant: TenantContext, kind: str, **params: Any) -> list[dict]:
    resp = client.get(f"{URL}/{kind}", headers=tenant.hr_headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _row(client: TestClient, tenant: TenantContext, kind: str, name: str) -> dict:
    return next(r for r in _list(client, tenant, kind) if r["name"] == name)


def _new_body(kind: str, name: str) -> dict:
    if kind == "grades":
        return {"name": name, "code": name[:3].upper() + "9"}
    if kind == "employment-types":
        return {"name": name, "category": "contract"}
    return {"name": name}


def _emp(client: TestClient, tenant: TenantContext, **fields: Any) -> dict:
    body = {
        "first_name": "Emp",
        "email": f"{uuid.uuid4().hex[:10]}@example.com",
        "hire_date": utcnow().date().isoformat(),
        **fields,
    }
    resp = client.post("/api/v1/employees", headers=tenant.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_P1_lists_ship_ticked(client, company_a):
    designations = _list(client, company_a, "designations")
    assert [d["name"] for d in designations] == list(DEFAULT_DESIGNATIONS)
    assert len(designations) == 40 and all(d["is_active"] for d in designations)

    grades = _list(client, company_a, "grades")
    assert [(g["code"], g["display_order"]) for g in grades] == [("L1", 0), ("L2", 1), ("L3", 2)]

    types = {t["code"]: t["category"] for t in _list(client, company_a, "employment-types")}
    assert types == {
        "full_time": "full_time",
        "part_time": "part_time",
        "contract": "contract",
        "intern": "intern",
        "freelancer": "freelancer",
        "consultant": "contract",
        "apprentice": "intern",
    }


@pytest.mark.parametrize("kind", KINDS)
def test_P2_create_rename_reorder_deactivate(client, company_a, kind):
    created = client.post(
        f"{URL}/{kind}", headers=company_a.hr_headers, json=_new_body(kind, "Zeta")
    )
    assert created.status_code == 201, created.text
    row = created.json()
    before = _list(client, company_a, kind)
    assert before[-1]["id"] == row["id"]  # added at the bottom
    assert row["display_order"] == max(r["display_order"] for r in before)

    renamed = client.patch(
        f"{URL}/{kind}/{row['id']}", headers=company_a.hr_headers, json={"name": "Omega"}
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Omega"

    ids = [r["id"] for r in reversed(before)]
    reordered = client.put(f"{URL}/{kind}/order", headers=company_a.hr_headers, json={"ids": ids})
    assert reordered.status_code == 200, reordered.text
    assert [r["id"] for r in reordered.json()] == ids
    assert reordered.json()[0]["display_order"] == 0

    off = client.patch(
        f"{URL}/{kind}/{row['id']}", headers=company_a.hr_headers, json={"is_active": False}
    )
    assert off.status_code == 200 and off.json()["is_active"] is False
    active = _list(client, company_a, kind, include_inactive=False)
    assert row["id"] not in {r["id"] for r in active}
    assert row["id"] in {r["id"] for r in _list(client, company_a, kind)}


def test_P3_a_rename_reaches_the_employees(client, company_a):
    emp = _emp(client, company_a, position="Software Engineer", level="L2")
    designation = _row(client, company_a, "designations", "Software Engineer")
    grade = _row(client, company_a, "grades", "Mid level")
    assert emp["designation_id"] == designation["id"] and emp["grade_id"] == grade["id"]

    client.patch(
        f"{URL}/designations/{designation['id']}",
        headers=company_a.hr_headers,
        json={"name": "Software Developer"},
    )
    client.patch(f"{URL}/grades/{grade['id']}", headers=company_a.hr_headers, json={"code": "M2"})
    after = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()
    assert after["position"] == "Software Developer"
    assert after["level"] == "M2"


def test_P4_in_use_cannot_be_deleted_only_deactivated(client, company_a):
    emp = _emp(client, company_a, employment_type="intern")
    intern = _row(client, company_a, "employment-types", "Intern")
    assert emp["employment_type_id"] == intern["id"]
    assert intern["in_use"] == 1

    refused = client.delete(f"{URL}/employment-types/{intern['id']}", headers=company_a.hr_headers)
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["in_use"] == 1

    locked = client.patch(
        f"{URL}/employment-types/{intern['id']}",
        headers=company_a.hr_headers,
        json={"category": "full_time"},
    )
    assert locked.status_code == 409

    off = client.patch(
        f"{URL}/employment-types/{intern['id']}",
        headers=company_a.hr_headers,
        json={"is_active": False},
    )
    assert off.status_code == 200
    kept = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()
    assert kept["employment_type"] == "intern"
    assert kept["employment_type_id"] == intern["id"]

    unused = _row(client, company_a, "employment-types", "Apprentice")
    gone = client.delete(f"{URL}/employment-types/{unused['id']}", headers=company_a.hr_headers)
    assert gone.status_code == 204
    assert "Apprentice" not in {t["name"] for t in _list(client, company_a, "employment-types")}


@pytest.mark.parametrize("kind", KINDS)
def test_P5_another_companys_row_is_404(client, company_a, company_b, kind):
    mine = client.post(
        f"{URL}/{kind}", headers=company_a.hr_headers, json=_new_body(kind, "Private")
    ).json()
    patched = client.patch(
        f"{URL}/{kind}/{mine['id']}", headers=company_b.hr_headers, json={"name": "Stolen"}
    )
    assert patched.status_code == 404
    deleted = client.delete(f"{URL}/{kind}/{mine['id']}", headers=company_b.hr_headers)
    assert deleted.status_code == 404
    assert mine["id"] not in {r["id"] for r in _list(client, company_b, kind)}
    assert _row(client, company_a, kind, "Private")["id"] == mine["id"]


def test_P5_another_companys_row_cannot_be_given_to_an_employee(client, company_a, company_b):
    theirs = _row(client, company_b, "designations", "Accountant")
    resp = client.post(
        "/api/v1/employees",
        headers=company_a.hr_headers,
        json={
            "first_name": "X",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": utcnow().date().isoformat(),
            "designation_id": theirs["id"],
        },
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["details"]["field"] == "designation_id"


def test_P6_only_hr_level_changes_the_lists(client, company_a):
    assert client.get(f"{URL}/grades", headers=company_a.manager_headers).status_code == 200
    assert client.get(f"{URL}/grades", headers=company_a.employee_headers).status_code == 200
    for headers in (company_a.manager_headers, company_a.employee_headers):
        resp = client.post(f"{URL}/designations", headers=headers, json={"name": "Nope"})
        assert resp.status_code == 403
    some = _list(client, company_a, "designations")[0]
    resp = client.delete(f"{URL}/designations/{some['id']}", headers=company_a.manager_headers)
    assert resp.status_code == 403


def test_P7_duplicates_are_refused(client, company_a):
    h = company_a.hr_headers
    assert (
        client.post(f"{URL}/designations", headers=h, json={"name": "accountant"}).status_code
        == 409
    )
    spelled = client.post(f"{URL}/designations", headers=h, json={"name": "Sr. Software Engineer"})
    assert spelled.status_code == 409
    assert "Senior Software Engineer" in spelled.json()["error"]["message"]
    code = client.post(f"{URL}/grades", headers=h, json={"name": "Another", "code": "l1"})
    assert code.status_code == 409
    no_code = client.post(f"{URL}/grades", headers=h, json={"name": "Codeless"})
    assert no_code.status_code == 422
    no_category = client.post(f"{URL}/employment-types", headers=h, json={"name": "Gig"})
    assert no_category.status_code == 422
    wrong_field = client.post(
        f"{URL}/grades", headers=h, json={"name": "G", "code": "G1", "category": "contract"}
    )
    assert wrong_field.status_code == 422


def test_P8_employees_resolve_to_list_rows(client, company_a):
    senior = _row(client, company_a, "designations", "Senior Software Engineer")
    a = _emp(client, company_a, position="sr software engineer")
    b = _emp(client, company_a, position="Senior Software-Engineer")
    assert a["designation_id"] == b["designation_id"] == senior["id"]
    assert a["position"] == b["position"] == "Senior Software Engineer"

    new = _emp(client, company_a, position="Chief Fun Officer")
    created = _row(client, company_a, "designations", "Chief Fun Officer")
    assert new["designation_id"] == created["id"]

    bad_grade = client.post(
        "/api/v1/employees",
        headers=company_a.hr_headers,
        json={
            "first_name": "X",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": utcnow().date().isoformat(),
            "level": "L9",
        },
    )
    assert bad_grade.status_code == 422

    client.patch(
        f"{URL}/designations/{created['id']}",
        headers=company_a.hr_headers,
        json={"is_active": False},
    )
    switched_off = client.put(
        f"/api/v1/employees/{a['id']}",
        headers=company_a.hr_headers,
        json={"position": "chief fun officer"},
    )
    assert switched_off.status_code == 422

    consultant = _row(client, company_a, "employment-types", "Consultant")
    moved = client.put(
        f"/api/v1/employees/{a['id']}",
        headers=company_a.hr_headers,
        json={"employment_type_id": consultant["id"]},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["employment_type"] == "contract"  # what payroll reads
    assert moved.json()["employment_type_id"] == consultant["id"]


def test_P9_reorder_must_send_every_row(client, company_a):
    ids = [r["id"] for r in _list(client, company_a, "grades")]
    short = client.put(f"{URL}/grades/order", headers=company_a.hr_headers, json={"ids": ids[:-1]})
    assert short.status_code == 422
    twice = client.put(
        f"{URL}/grades/order", headers=company_a.hr_headers, json={"ids": [*ids, ids[0]]}
    )
    assert twice.status_code == 422


# --- the migration backfill ------------------------------------------------------


def _migration() -> Any:
    path = next(Path("alembic/versions").glob("c4d8e2f6a1b3_*.py"))
    spec = importlib.util.spec_from_file_location("people_lists_mig", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _unlink(db, employee_id: str, position: str) -> None:
    e = db.get(Employee, uuid.UUID(employee_id))
    e.position = position
    e.designation_id = None
    db.flush()


def test_P10_backfill_merges_spellings_and_links_shipped_titles(client, db, company_a):
    spellings = ["Sr. Widget Lead", "Senior Widget Lead", "Senior Widget Lead", "sr widget lead"]
    emps = [_emp(client, company_a)["id"] for _ in spellings]
    shipped = _emp(client, company_a)["id"]
    for emp_id, text in zip(emps, spellings, strict=True):
        _unlink(db, emp_id, text)
    _unlink(db, shipped, "Software Engg")

    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    stats = _migration().backfill(db.connection())

    rows = db.scalars(
        select(Designation).where(
            Designation.company_id == company_a.company_id,
            Designation.name.ilike("%widget%"),
        )
    ).all()
    assert [r.name for r in rows] == ["Senior Widget Lead"]  # the most common spelling
    linked = {db.get(Employee, uuid.UUID(i)).designation_id for i in emps}
    assert linked == {rows[0].id}
    assert {db.get(Employee, uuid.UUID(i)).position for i in emps} == {"Senior Widget Lead"}
    assert {
        "into": "Senior Widget Lead",
        "spellings": ["Senior Widget Lead", "Sr. Widget Lead", "sr widget lead"],
    } in stats["merged_groups"]

    software = db.scalar(
        select(Designation).where(
            Designation.company_id == company_a.company_id,
            Designation.name == "Software Engineer",
        )
    )
    assert db.get(Employee, uuid.UUID(shipped)).designation_id == software.id


def test_P10_backfill_seeds_a_company_without_lists_and_runs_twice_safely(db):
    company = Company(
        name="Old Co",
        code=f"OLD{uuid.uuid4().hex[:5].upper()}",
        email=f"{uuid.uuid4().hex[:6]}@example.test",
        status=CompanyStatus.active,
    )
    db.add(company)
    db.flush()
    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    mig = _migration()
    mig.backfill(db.connection())
    mig.backfill(db.connection())

    def count(model: Any) -> int:
        return len(db.scalars(select(model.id).where(model.company_id == company.id)).all())

    assert (count(Designation), count(Grade), count(EmploymentTypeOption)) == (40, 3, 7)


def test_P11_models_and_migration_agree():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db.base import Base

    assert settings.TEST_MIGRATION_URL is not None
    engine = create_engine(settings.TEST_MIGRATION_URL)
    try:
        with engine.connect() as conn:
            diffs = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    finally:
        engine.dispose()
    watched = ("designation", "grade", "employment_type")
    mine = [d for d in diffs if any(w in str(d) for w in watched)]
    assert mine == [], mine
