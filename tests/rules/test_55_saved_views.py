"""Saved views (Zoho "Create View"): a user's own column set and filter for one list screen,
kept private, shared with everyone, or shared with chosen people, departments, roles or
locations. Who may read a view is decided by the service, never by the client.
"""

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Department, Employee
from app.modules.identity.models import (
    CompanyLocation,
    PermissionLevel,
    PermissionScope,
    RolePermission,
    User,
    UserRole,
)
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext

URL = "/api/v1/saved-views"


def _person(
    db: Session,
    company_id: uuid.UUID,
    *,
    role: UserRole = UserRole.employee,
    department_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
) -> tuple[User, dict[str, str]]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    code = f"SV{uuid.uuid4().hex[:8].upper()}"
    user = User(
        company_id=company_id,
        email=f"{code.lower()}@example.test",
        hashed_password="x",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(
        Employee(
            company_id=company_id,
            user_id=user.id,
            employee_code=code,
            first_name="View",
            last_name=code,
            email=user.email,
            hire_date=datetime.now(UTC).date(),
            department_id=department_id,
            location_id=location_id,
        )
    )
    db.commit()
    token = create_access_token(sub=str(user.id), company_id=str(company_id), role=role.value)
    return user, {"Authorization": f"Bearer {token}"}


def _department(db: Session, company_id: uuid.UUID, name: str) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    dept = Department(id=uuid.uuid4(), company_id=company_id, name=name)
    db.add(dept)
    db.commit()
    return dept.id


def _location(db: Session, company_id: uuid.UUID, name: str) -> uuid.UUID:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    loc = CompanyLocation(
        id=uuid.uuid4(), company_id=company_id, name=name, code=name[:10].upper(), country="IN"
    )
    db.add(loc)
    db.commit()
    return loc.id


def _body(**over: object) -> dict:
    body: dict = {
        "entity": "employees",
        "name": "My view",
        "is_default": False,
        "visibility": "private",
        "columns": ["employee_code", "first_name", "department", "hire_date"],
        "criteria": [
            {"field": "department", "operator": "equals", "value": "Engineering"},
            {"field": "email", "operator": "is_not_empty", "value": ""},
        ],
        "shares": [],
    }
    body.update(over)
    return body


def _ids(client: TestClient, headers: dict[str, str], entity: str = "employees") -> set[str]:
    resp = client.get(URL, params={"entity": entity}, headers=headers)
    assert resp.status_code == 200, resp.text
    return {v["id"] for v in resp.json()}


def test_create_then_read_back_round_trips_columns_and_criteria(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _person(db, company_a.company_id)
    columns = ["hire_date", "employee_code", "department", "first_name"]
    criteria = [
        {"field": "first_name", "operator": "starts_with", "value": "Ra"},
        {"field": "hire_date", "operator": "greater_than", "value": "2024-01-01"},
        {"field": "email", "operator": "is_empty", "value": ""},
    ]
    created = client.post(URL, json=_body(columns=columns, criteria=criteria), headers=h)
    assert created.status_code == 201, created.text
    out = created.json()
    assert out["is_mine"] is True
    assert out["shares"] == []

    listed = client.get(URL, params={"entity": "employees"}, headers=h).json()
    assert len(listed) == 1
    view = listed[0]
    assert view["id"] == out["id"]
    assert view["columns"] == columns
    assert view["criteria"] == criteria
    assert view["entity"] == "employees"
    assert view["visibility"] == "private"
    assert set(view) >= {"created_by", "created_at", "updated_at", "is_default", "name"}
    # Other entities do not show it.
    assert _ids(client, h, "leaves") == set()

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.entity_id == uuid.UUID(out["id"]), AuditLog.action == "SAVED_VIEW_CREATED"
        )
    )
    assert audit is not None


def test_private_view_is_invisible_and_untouchable_for_a_colleague(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, owner_h = _person(db, company_a.company_id)
    _, other_h = _person(db, company_a.company_id)
    view_id = client.post(URL, json=_body(), headers=owner_h).json()["id"]

    assert view_id not in _ids(client, other_h)
    assert client.patch(f"{URL}/{view_id}", json={"name": "x"}, headers=other_h).status_code == 404
    assert client.delete(f"{URL}/{view_id}", headers=other_h).status_code == 404
    assert view_id in _ids(client, owner_h)


def test_everyone_view_is_readable_but_not_editable_by_a_colleague(
    client: TestClient, db: Session, company_a: TenantContext
):
    owner, owner_h = _person(db, company_a.company_id)
    _, other_h = _person(db, company_a.company_id)
    body = _body(visibility="everyone")
    view_id = client.post(URL, json=body, headers=owner_h).json()["id"]

    listed = client.get(URL, params={"entity": "employees"}, headers=other_h).json()
    seen = [v for v in listed if v["id"] == view_id]
    assert len(seen) == 1
    assert seen[0]["is_mine"] is False
    assert seen[0]["created_by"] == str(owner.id)
    assert seen[0]["shares"] == []
    assert client.patch(f"{URL}/{view_id}", json={"name": "x"}, headers=other_h).status_code == 404
    assert client.delete(f"{URL}/{view_id}", headers=other_h).status_code == 404

    # The creator can change and delete it.
    patched = client.patch(f"{URL}/{view_id}", json={"name": "  Renamed  "}, headers=owner_h)
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Renamed"
    assert client.delete(f"{URL}/{view_id}", headers=owner_h).status_code == 204
    assert view_id not in _ids(client, owner_h)


def test_specific_view_by_department(client: TestClient, db: Session, company_a: TenantContext):
    dept_a = _department(db, company_a.company_id, "Dept A")
    dept_b = _department(db, company_a.company_id, "Dept B")
    _, owner_h = _person(db, company_a.company_id)
    _, in_a = _person(db, company_a.company_id, department_id=dept_a)
    _, in_b = _person(db, company_a.company_id, department_id=dept_b)

    resp = client.post(
        URL,
        json=_body(visibility="specific", shares=[{"department_id": str(dept_a)}]),
        headers=owner_h,
    )
    assert resp.status_code == 201, resp.text
    view_id = resp.json()["id"]
    assert resp.json()["shares"] == [
        {"user_id": None, "department_id": str(dept_a), "role": None, "location_id": None}
    ]

    assert view_id in _ids(client, in_a)
    assert view_id not in _ids(client, in_b)
    # The member of A sees it, but not who else it is shared with.
    seen = [v for v in client.get(URL, params={"entity": "employees"}, headers=in_a).json()]
    assert [v["shares"] for v in seen if v["id"] == view_id] == [[]]
    assert client.delete(f"{URL}/{view_id}", headers=in_a).status_code == 404


def test_specific_view_by_role_user_and_location(
    client: TestClient, db: Session, company_a: TenantContext
):
    loc = _location(db, company_a.company_id, "Pune")
    _, owner_h = _person(db, company_a.company_id)
    named, named_h = _person(db, company_a.company_id)
    _, manager_h = _person(db, company_a.company_id, role=UserRole.manager)
    _, at_loc_h = _person(db, company_a.company_id, location_id=loc)
    _, nobody_h = _person(db, company_a.company_id)

    by_role = client.post(
        URL, json=_body(visibility="specific", shares=[{"role": "manager"}]), headers=owner_h
    ).json()["id"]
    by_user = client.post(
        URL,
        json=_body(visibility="specific", shares=[{"user_id": str(named.id)}]),
        headers=owner_h,
    ).json()["id"]
    by_loc = client.post(
        URL,
        json=_body(visibility="specific", shares=[{"location_id": str(loc)}]),
        headers=owner_h,
    ).json()["id"]

    assert _ids(client, manager_h) & {by_role, by_user, by_loc} == {by_role}
    assert _ids(client, named_h) & {by_role, by_user, by_loc} == {by_user}
    assert _ids(client, at_loc_h) & {by_role, by_user, by_loc} == {by_loc}
    assert _ids(client, nobody_h) & {by_role, by_user, by_loc} == set()


def test_another_companys_view_is_404_and_absent(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, a_h = _person(db, company_a.company_id)
    _, b_h = _person(db, company_b.company_id)
    view_id = client.post(URL, json=_body(visibility="everyone"), headers=a_h).json()["id"]

    assert view_id not in _ids(client, b_h)
    assert view_id not in _ids(client, company_b.hr_headers)
    assert client.patch(f"{URL}/{view_id}", json={"name": "x"}, headers=b_h).status_code == 404
    assert client.delete(f"{URL}/{view_id}", headers=b_h).status_code == 404


def test_validation_errors(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, h = _person(db, company_a.company_id)
    dept_b = _department(db, company_b.company_id, "Other co dept")
    dept_a = _department(db, company_a.company_id, "Own dept")
    bad = [
        _body(entity="not_a_list"),
        _body(name="   "),
        _body(name="x" * 101),
        _body(columns=[]),
        _body(columns=["a", "a"]),
        _body(columns=["bad column!"]),
        _body(criteria=[{"field": "first_name", "operator": "like", "value": "x"}]),
        _body(criteria=[{"field": "first_name", "operator": "equals", "value": "x" * 201}]),
        _body(criteria=[{"field": "f", "operator": "equals", "value": "v"}] * 21),
        _body(visibility="specific", shares=[]),
        _body(visibility="everyone", shares=[{"department_id": str(dept_a)}]),
        _body(
            visibility="specific",
            shares=[{"department_id": str(dept_a), "role": "manager"}],
        ),
        _body(visibility="specific", shares=[{}]),
        _body(visibility="specific", shares=[{"role": "super_admin"}]),
        _body(visibility="specific", shares=[{"department_id": str(dept_b)}]),
        _body(visibility="specific", shares=[{"user_id": str(uuid.uuid4())}]),
        _body(visibility="specific", shares=[{"location_id": str(uuid.uuid4())}]),
    ]
    for body in bad:
        resp = client.post(URL, json=body, headers=h)
        assert resp.status_code == 422, (body, resp.status_code, resp.text)
    assert client.get(URL, params={"entity": "not_a_list"}, headers=h).status_code == 422

    view_id = client.post(URL, json=_body(), headers=h).json()["id"]
    # entity cannot change; a specific visibility needs shares.
    assert client.patch(f"{URL}/{view_id}", json={"entity": "leaves"}, headers=h).status_code == 422
    assert (
        client.patch(f"{URL}/{view_id}", json={"visibility": "specific"}, headers=h).status_code
        == 422
    )


def test_patch_to_everyone_drops_old_shares(
    client: TestClient, db: Session, company_a: TenantContext
):
    dept = _department(db, company_a.company_id, "Share dept")
    _, h = _person(db, company_a.company_id)
    view_id = client.post(
        URL,
        json=_body(visibility="specific", shares=[{"department_id": str(dept)}]),
        headers=h,
    ).json()["id"]
    resp = client.patch(f"{URL}/{view_id}", json={"visibility": "everyone"}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["visibility"] == "everyone"
    assert resp.json()["shares"] == []


def test_setting_a_second_default_clears_the_first(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _person(db, company_a.company_id)
    first = client.post(URL, json=_body(name="One", is_default=True), headers=h).json()["id"]
    other_entity = client.post(
        URL, json=_body(entity="leaves", name="Leaves", is_default=True), headers=h
    ).json()["id"]
    second = client.post(URL, json=_body(name="Two", is_default=True), headers=h).json()["id"]

    views = {v["id"]: v for v in client.get(URL, params={"entity": "employees"}, headers=h).json()}
    assert views[first]["is_default"] is False
    assert views[second]["is_default"] is True
    leaves = client.get(URL, params={"entity": "leaves"}, headers=h).json()
    assert [v["is_default"] for v in leaves if v["id"] == other_entity] == [True]

    # And by PATCH: the first becomes default again, the second is cleared.
    assert client.patch(f"{URL}/{first}", json={"is_default": True}, headers=h).status_code == 200
    views = {v["id"]: v for v in client.get(URL, params={"entity": "employees"}, headers=h).json()}
    assert views[first]["is_default"] is True
    assert views[second]["is_default"] is False


def test_a_role_reduced_to_view_cannot_save_but_can_read_shared(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, owner_h = _person(db, company_a.company_id, role=UserRole.manager)
    _, emp_h = _person(db, company_a.company_id)
    shared = client.post(URL, json=_body(visibility="everyone"), headers=owner_h).json()["id"]
    own = client.post(URL, json=_body(), headers=emp_h).json()["id"]
    db.add(
        RolePermission(
            company_id=company_a.company_id,
            role=UserRole.employee.value,
            permission_key="platform.saved_views",
            level=PermissionLevel.view.value,
            scope=PermissionScope.own.value,
        )
    )
    db.commit()

    assert client.post(URL, json=_body(), headers=emp_h).status_code == 403
    assert client.patch(f"{URL}/{own}", json={"name": "x"}, headers=emp_h).status_code == 403
    assert client.delete(f"{URL}/{own}", headers=emp_h).status_code == 403
    assert {shared, own} <= _ids(client, emp_h)


def test_create_is_rate_limited(
    client: TestClient, db: Session, company_a: TenantContext, limits_on
):
    _, h = _person(db, company_a.company_id)
    codes = [client.post(URL, json=_body(name=f"v{i}"), headers=h).status_code for i in range(31)]
    assert codes[:30] == [201] * 30
    assert codes[30] == 429


def test_models_and_migration_agree():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    from app.core.config import settings
    from app.db.base import Base

    assert settings.TEST_MIGRATION_URL is not None
    engine = create_engine(settings.TEST_MIGRATION_URL)
    try:
        with engine.connect() as conn:
            diffs = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    finally:
        engine.dispose()
    mine = [d for d in diffs if "saved_view" in str(d)]
    assert mine == [], mine
