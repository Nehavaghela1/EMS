"""Package 3.1 — the groups engine.

G1  Conditions select active employees: one condition, "all" (every condition holds)
    and "any" (one is enough); not_in also matches people with no value.
G2  Named people: include adds someone the conditions miss; exclude removes someone
    they match; a group with no conditions holds only its included people.
G3  Inactive and deleted employees are never members.
G4  The engine: is_member and member_ids agree with the members list.
G5  Bad definitions are refused with 422 and nothing is saved: unknown field or
    operator, an id from another company, a value that is not an id, an unknown
    employment type, a person named twice, empty values, too many conditions.
G6  Names are unique per company, ignoring case (409); a deleted group frees its name.
G7  Who may do what: owner and HR admin manage groups; a manager may read them and
    their members but not change them; an employee may not read them; super_admin
    is refused.
G8  Another company's group answers 404 everywhere, and its members never leak.
G9  Every change is audited with counts, never with personal data.
G10 A group the product keeps (system_key) cannot be changed or deleted (409).
G11 Preview shows who an unsaved definition matches, without saving anything.
G12 The models and the migration agree on the three group tables (what CI's
    `alembic check` checks).
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

from app.core.config import settings
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee, EmployeeGroup, EmployeeGroupCondition, GroupMatch
from app.modules.hr.service import GroupService
from app.modules.identity.models import UserRole
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext, _make_tenant, _make_user_headers

URL = "/api/v1/groups"


def _dept(client: TestClient, tenant: TenantContext, name: str) -> str:
    resp = client.post(
        "/api/v1/departments",
        headers=tenant.hr_headers,
        json={"name": f"{name}-{uuid.uuid4().hex[:4]}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _emp(client: TestClient, tenant: TenantContext, **fields) -> str:
    body = {
        "first_name": fields.pop("first_name", "Emp"),
        "email": f"{uuid.uuid4().hex[:10]}@example.com",
        "hire_date": utcnow().date().isoformat(),
        **fields,
    }
    resp = client.post("/api/v1/employees", headers=tenant.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.fixture
def org(client: TestClient, company_a: TenantContext) -> dict:
    sales, eng = _dept(client, company_a, "Sales"), _dept(client, company_a, "Eng")
    return {
        "sales": sales,
        "eng": eng,
        "s_full": _emp(client, company_a, first_name="Asha", department_id=sales),
        "s_intern": _emp(
            client, company_a, first_name="Bina", department_id=sales, employment_type="intern"
        ),
        "e_full_l2": _emp(client, company_a, first_name="Chet", department_id=eng, level="L2"),
        "no_dept": _emp(client, company_a, first_name="Dev"),
    }


def _cond(field: str, values: list[str], operator: str = "in") -> dict:
    return {"field": field, "operator": operator, "values": values}


def _create(client: TestClient, headers: dict, **body) -> dict:
    body = {"name": f"Group {uuid.uuid4().hex[:6]}", **body}
    resp = client.post(URL, headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _members(client: TestClient, headers: dict, group_id: str) -> set[str]:
    resp = client.get(f"{URL}/{group_id}/members?limit=100", headers=headers)
    assert resp.status_code == 200, resp.text
    return {m["id"] for m in resp.json()["items"]}


def test_G1_conditions_select_active_employees(client, company_a, org):
    h = company_a.hr_headers
    sales = _create(client, h, conditions=[_cond("department", [org["sales"]])])
    assert _members(client, h, sales["id"]) == {org["s_full"], org["s_intern"]}
    assert sales["member_count"] == 2

    both = _create(
        client,
        h,
        match="all",
        conditions=[_cond("department", [org["sales"]]), _cond("employment_type", ["intern"])],
    )
    assert _members(client, h, both["id"]) == {org["s_intern"]}

    either = _create(
        client,
        h,
        match="any",
        conditions=[_cond("employment_type", ["intern"]), _cond("level", ["L2"])],
    )
    assert _members(client, h, either["id"]) == {org["s_intern"], org["e_full_l2"]}

    not_eng = _create(client, h, conditions=[_cond("department", [org["eng"]], "not_in")])
    members = _members(client, h, not_eng["id"])
    assert {org["s_full"], org["s_intern"], org["no_dept"]} <= members
    assert org["e_full_l2"] not in members


def test_G2_named_people_include_and_exclude(client, company_a, org):
    h = company_a.hr_headers
    group = _create(
        client,
        h,
        conditions=[_cond("department", [org["sales"]])],
        members=[
            {"employee_id": org["no_dept"], "mode": "include"},
            {"employee_id": org["s_intern"], "mode": "exclude"},
        ],
    )
    assert _members(client, h, group["id"]) == {org["s_full"], org["no_dept"]}
    assert {(m["employee_id"], m["mode"]) for m in group["members"]} == {
        (org["no_dept"], "include"),
        (org["s_intern"], "exclude"),
    }

    named_only = _create(client, h, members=[{"employee_id": org["e_full_l2"], "mode": "include"}])
    assert _members(client, h, named_only["id"]) == {org["e_full_l2"]}

    empty = _create(client, h)
    assert empty["member_count"] == 0


def test_G3_inactive_and_deleted_employees_are_never_members(client, db, company_a, org):
    h = company_a.hr_headers
    group = _create(
        client,
        h,
        conditions=[_cond("department", [org["sales"]])],
        members=[{"employee_id": org["no_dept"], "mode": "include"}],
    )
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.get(Employee, uuid.UUID(org["s_intern"])).is_active = False
    db.get(Employee, uuid.UUID(org["no_dept"])).deleted_at = utcnow()
    db.commit()
    assert _members(client, h, group["id"]) == {org["s_full"]}


def test_G4_the_engine_agrees_with_the_list(client, db, company_a, org):
    group = _create(client, company_a.hr_headers, conditions=[_cond("level", ["L2"])])
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    service = GroupService(db)
    gid = uuid.UUID(group["id"])
    assert service.member_ids(company_a.company_id, gid) == {uuid.UUID(org["e_full_l2"])}
    assert service.is_member(company_a.company_id, gid, uuid.UUID(org["e_full_l2"])) is True
    assert service.is_member(company_a.company_id, gid, uuid.UUID(org["s_full"])) is False


@pytest.mark.parametrize(
    "body",
    [
        {"conditions": [_cond("salary", ["1"])]},
        {"conditions": [{"field": "level", "operator": "contains", "values": ["L"]}]},
        {"conditions": [_cond("department", ["not-an-id"])]},
        {"conditions": [_cond("department", [str(uuid.uuid4())])]},
        {"conditions": [_cond("employment_type", ["wizard"])]},
        {"conditions": [_cond("level", [])]},
        {"conditions": [_cond("level", ["   "])]},
        {"conditions": [_cond("level", ["L1"])] * 21},
        {"members": [{"employee_id": str(uuid.uuid4()), "mode": "include"}]},
        {"members": [{"employee_id": "SELF", "mode": "include"}] * 2},
        {"name": "   "},
        {"company_id": str(uuid.uuid4())},
    ],
)
def test_G5_bad_definitions_are_refused(client, db, company_a, org, body):
    if body.get("members") and body["members"][0]["employee_id"] == "SELF":
        body = {"members": [{"employee_id": org["s_full"], "mode": "include"}] * 2}
    resp = client.post(URL, headers=company_a.hr_headers, json={"name": "Bad", **body})
    assert resp.status_code == 422, resp.text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert (
        db.scalars(
            select(EmployeeGroup).where(EmployeeGroup.company_id == company_a.company_id)
        ).all()
        == []
    )


def test_G5_an_id_from_another_company_is_refused(client, db, company_a, company_b, org):
    other = _dept(client, company_b, "Other")
    resp = client.post(
        URL,
        headers=company_a.hr_headers,
        json={"name": "Cross", "conditions": [_cond("department", [other])]},
    )
    assert resp.status_code == 422, resp.text
    other_emp = _emp(client, company_b)
    resp = client.post(
        URL,
        headers=company_a.hr_headers,
        json={"name": "Cross2", "members": [{"employee_id": other_emp, "mode": "include"}]},
    )
    assert resp.status_code == 422, resp.text


def test_G6_names_are_unique_ignoring_case(client, company_a):
    h = company_a.hr_headers
    first = _create(client, h, name="Sales Team")
    assert client.post(URL, headers=h, json={"name": "sales team"}).status_code == 409
    second = _create(client, h, name="Other")
    resp = client.put(f"{URL}/{second['id']}", headers=h, json={"name": "SALES TEAM"})
    assert resp.status_code == 409, resp.text
    assert client.delete(f"{URL}/{first['id']}", headers=h).status_code == 204
    assert client.post(URL, headers=h, json={"name": "Sales Team"}).status_code == 201


def test_G7_who_may_do_what(client, db, company_a, org, super_admin_headers):
    owner = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    group = _create(client, owner, conditions=[_cond("department", [org["sales"]])])
    gid = group["id"]

    m = company_a.manager_headers
    assert client.get(URL, headers=m).status_code == 200
    assert client.get(f"{URL}/{gid}", headers=m).status_code == 200
    assert client.get(f"{URL}/{gid}/members", headers=m).status_code == 200
    assert client.post(URL, headers=m, json={"name": "M"}).status_code == 403
    assert client.post(f"{URL}/preview", headers=m, json={}).status_code == 403
    assert client.put(f"{URL}/{gid}", headers=m, json={"name": "M"}).status_code == 403
    assert client.delete(f"{URL}/{gid}", headers=m).status_code == 403

    for headers in (company_a.employee_headers, super_admin_headers):
        assert client.get(URL, headers=headers).status_code == 403
        assert client.get(f"{URL}/{gid}/members", headers=headers).status_code == 403


def test_G8_another_companys_group_is_404(client, company_a, company_b, org):
    group = _create(client, company_a.hr_headers, conditions=[_cond("department", [org["sales"]])])
    gid = group["id"]
    hb = company_b.hr_headers
    assert client.get(f"{URL}/{gid}", headers=hb).status_code == 404
    assert client.get(f"{URL}/{gid}/members", headers=hb).status_code == 404
    assert client.put(f"{URL}/{gid}", headers=hb, json={"name": "x"}).status_code == 404
    assert client.delete(f"{URL}/{gid}", headers=hb).status_code == 404
    assert gid not in {g["id"] for g in client.get(URL, headers=hb).json()}


def test_G9_changes_are_audited_with_counts_only(client, db, company_a, org):
    h = company_a.hr_headers
    group = _create(client, h, name="Audited", conditions=[_cond("department", [org["sales"]])])
    client.put(f"{URL}/{group['id']}", headers=h, json={"name": "Audited 2"})
    client.delete(f"{URL}/{group['id']}", headers=h)
    rows = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.company_id == company_a.company_id, AuditLog.entity_type == "employee_group"
        )
        .order_by(AuditLog.created_at)
    ).all()
    # One test transaction gives every row the same created_at, so look rows up
    # by action instead of trusting the order.
    by_action = {r.action: r for r in rows}
    assert sorted(by_action) == ["GROUP_CREATED", "GROUP_DELETED", "GROUP_UPDATED"]
    assert len(rows) == 3
    assert by_action["GROUP_CREATED"].details == {
        "name": "Audited",
        "match": "all",
        "conditions": 1,
        "named_people": 0,
        "member_count": 2,
    }
    assert by_action["GROUP_UPDATED"].details["member_count"] == 0


def test_G10_a_system_group_cannot_be_changed(client, db, company_a):
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    group = EmployeeGroup(
        company_id=company_a.company_id, name="Kept", match=GroupMatch.all, system_key="test:kept"
    )
    db.add(group)
    db.commit()
    h = company_a.hr_headers
    assert client.get(f"{URL}/{group.id}", headers=h).json()["is_system"] is True
    assert client.put(f"{URL}/{group.id}", headers=h, json={"name": "Mine"}).status_code == 409
    assert client.delete(f"{URL}/{group.id}", headers=h).status_code == 409


def test_G11_preview_saves_nothing(client, db, company_a, org):
    resp = client.post(
        f"{URL}/preview",
        headers=company_a.hr_headers,
        json={"conditions": [_cond("employment_type", ["intern"])]},
    )
    assert resp.status_code == 200, resp.text
    assert {m["id"] for m in resp.json()["items"]} == {org["s_intern"]}
    assert resp.json()["total"] == 1
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert db.scalars(select(EmployeeGroupCondition)).all() == []


def test_G12_models_and_migration_agree_on_group_tables():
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
    mine = [d for d in diffs if "employee_group" in str(d) or "group_" in str(d)]
    assert mine == [], mine


def test_G8_a_group_never_leaks_across_companies_in_the_engine(client, db, company_a, org):
    company_c = _make_tenant(db, name="C", code=f"COC{uuid.uuid4().hex[:5].upper()}")
    db.commit()
    group = _create(client, company_a.hr_headers, conditions=[_cond("department", [org["sales"]])])
    bind_tenant_to_session(db, company_id=company_c.company_id, is_platform_admin=False)
    from app.core.exceptions import NotFoundError

    with pytest.raises(NotFoundError):
        GroupService(db).member_ids(company_c.company_id, uuid.UUID(group["id"]))
