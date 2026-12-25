"""Package 20: list views everywhere.

O29/O30 a view stores its column widths, frozen columns and row density; O33 a company
default view, set by HR, shared with everyone, one per list; O31 the export returns
exactly the view's columns and rows; O34 a sensitive column stays masked in an export
whatever the view calls it. Another company's view is 404 on every route.
"""

import csv
import io
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import UserRole
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_55_saved_views import URL, _body, _ids, _person

EXPORT = f"{URL}/export"


def _csv(resp) -> list[list[str]]:
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    text = resp.content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


# --- O29 / O30: layout stored with the view ---


def test_layout_round_trips_and_defaults(client: TestClient, db: Session, company_a: TenantContext):
    _, h = _person(db, company_a.company_id)
    layout = {"widths": {"first_name": 220, "hire_date": 90}, "frozen": 2, "density": "compact"}
    created = client.post(URL, json=_body(layout=layout), headers=h)
    assert created.status_code == 201, created.text
    assert created.json()["layout"] == layout
    assert created.json()["is_company_default"] is False

    listed = client.get(URL, params={"entity": "employees"}, headers=h).json()
    assert listed[0]["layout"] == layout

    plain = client.post(URL, json=_body(name="Plain"), headers=h).json()
    assert plain["layout"] == {"widths": {}, "frozen": 0, "density": "comfortable"}

    patched = client.patch(
        f"{URL}/{plain['id']}", json={"layout": {"frozen": 1, "density": "compact"}}, headers=h
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["layout"] == {"widths": {}, "frozen": 1, "density": "compact"}
    # A patch without a layout keeps the stored one.
    renamed = client.patch(f"{URL}/{plain['id']}", json={"name": "Renamed"}, headers=h).json()
    assert renamed["layout"]["frozen"] == 1


def test_layout_validation(client: TestClient, db: Session, company_a: TenantContext):
    _, h = _person(db, company_a.company_id)
    bad = [
        {"frozen": 3},
        {"frozen": -1},
        {"density": "tiny"},
        {"widths": {"first_name": 47}},
        {"widths": {"first_name": 801}},
        {"widths": {"bad key!": 100}},
        {"surprise": 1},
    ]
    for layout in bad:
        resp = client.post(URL, json=_body(layout=layout), headers=h)
        assert resp.status_code == 422, (layout, resp.text)
    edge = {"widths": {"first_name": 48, "hire_date": 800}, "frozen": 0}
    assert client.post(URL, json=_body(layout=edge), headers=h).status_code == 201


def test_every_new_list_is_a_known_entity(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _person(db, company_a.company_id)
    for entity in ("payroll_runs", "reimbursements", "projects", "tasks", "audit_log", "shifts"):
        resp = client.post(URL, json=_body(entity=entity, name=entity), headers=h)
        assert resp.status_code == 201, (entity, resp.text)
        assert resp.json()["id"] in _ids(client, h, entity)


# --- O33: company default view ---


def test_hr_sets_a_company_default_everyone_sees(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, hr_h = _person(db, company_a.company_id, role=UserRole.hr_admin)
    _, emp_h = _person(db, company_a.company_id)
    first = client.post(URL, json=_body(visibility="everyone", name="First"), headers=hr_h).json()
    second = client.post(URL, json=_body(visibility="everyone", name="Second"), headers=hr_h)
    second_id = second.json()["id"]

    resp = client.put(f"{URL}/{first['id']}/company-default", headers=hr_h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_company_default"] is True

    seen = {
        v["id"]: v for v in client.get(URL, params={"entity": "employees"}, headers=emp_h).json()
    }
    assert seen[first["id"]]["is_company_default"] is True
    assert seen[first["id"]]["is_mine"] is False

    # One per list: the second takes over.
    assert client.put(f"{URL}/{second_id}/company-default", headers=hr_h).status_code == 200
    seen = {
        v["id"]: v for v in client.get(URL, params={"entity": "employees"}, headers=emp_h).json()
    }
    assert seen[first["id"]]["is_company_default"] is False
    assert seen[second_id]["is_company_default"] is True

    # Setting it again changes nothing and is still 200.
    again = client.put(f"{URL}/{second_id}/company-default", headers=hr_h)
    assert again.status_code == 200 and again.json()["is_company_default"] is True

    cleared = client.delete(f"{URL}/{second_id}/company-default", headers=hr_h)
    assert cleared.status_code == 200
    assert cleared.json()["is_company_default"] is False

    actions = set(
        db.scalars(select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(second_id))).all()
    )
    assert {"SAVED_VIEW_COMPANY_DEFAULT_SET", "SAVED_VIEW_COMPANY_DEFAULT_CLEARED"} <= actions


def test_company_default_on_other_lists_is_independent(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, hr_h = _person(db, company_a.company_id, role=UserRole.hr_admin)
    emp = client.post(URL, json=_body(visibility="everyone"), headers=hr_h).json()["id"]
    leave = client.post(
        URL, json=_body(visibility="everyone", entity="leaves"), headers=hr_h
    ).json()["id"]
    assert client.put(f"{URL}/{emp}/company-default", headers=hr_h).status_code == 200
    assert client.put(f"{URL}/{leave}/company-default", headers=hr_h).status_code == 200
    emp_list = client.get(URL, params={"entity": "employees"}, headers=hr_h).json()
    assert [v["is_company_default"] for v in emp_list if v["id"] == emp] == [True]


def test_only_an_everyone_view_may_be_the_company_default(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, hr_h = _person(db, company_a.company_id, role=UserRole.hr_admin)
    private = client.post(URL, json=_body(), headers=hr_h).json()["id"]
    resp = client.put(f"{URL}/{private}/company-default", headers=hr_h)
    assert resp.status_code == 422

    shared = client.post(URL, json=_body(visibility="everyone"), headers=hr_h).json()["id"]
    assert client.put(f"{URL}/{shared}/company-default", headers=hr_h).status_code == 200
    # It cannot then be narrowed to private while it is the default.
    narrowed = client.patch(f"{URL}/{shared}", json={"visibility": "private"}, headers=hr_h)
    assert narrowed.status_code == 422
    still = client.patch(f"{URL}/{shared}", json={"name": "Renamed"}, headers=hr_h)
    assert still.status_code == 200 and still.json()["is_company_default"] is True

    # Deleting the view removes the company default with it.
    assert client.delete(f"{URL}/{shared}", headers=hr_h).status_code == 204
    replacement = client.post(URL, json=_body(visibility="everyone"), headers=hr_h).json()["id"]
    assert client.put(f"{URL}/{replacement}/company-default", headers=hr_h).status_code == 200


def test_company_default_needs_the_configure_grant(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, hr_h = _person(db, company_a.company_id, role=UserRole.hr_admin)
    shared = client.post(URL, json=_body(visibility="everyone"), headers=hr_h).json()["id"]
    for role in (UserRole.manager, UserRole.employee):
        _, h = _person(db, company_a.company_id, role=role)
        assert client.put(f"{URL}/{shared}/company-default", headers=h).status_code == 403
        assert client.delete(f"{URL}/{shared}/company-default", headers=h).status_code == 403


def test_a_colleagues_private_view_is_404_for_the_company_default(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, hr_h = _person(db, company_a.company_id, role=UserRole.hr_admin)
    _, emp_h = _person(db, company_a.company_id)
    private = client.post(URL, json=_body(), headers=emp_h).json()["id"]
    assert client.put(f"{URL}/{private}/company-default", headers=hr_h).status_code == 404
    assert client.delete(f"{URL}/{private}/company-default", headers=hr_h).status_code == 404
    missing = uuid.uuid4()
    assert client.put(f"{URL}/{missing}/company-default", headers=hr_h).status_code == 404


def test_another_companys_view_is_404_on_every_new_route(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    _, a_hr = _person(db, company_a.company_id, role=UserRole.hr_admin)
    _, b_hr = _person(db, company_b.company_id, role=UserRole.hr_admin)
    view_id = client.post(URL, json=_body(visibility="everyone"), headers=a_hr).json()["id"]
    assert client.put(f"{URL}/{view_id}/company-default", headers=a_hr).status_code == 200

    # Read: a shared, company-default view of A is not in B's list.
    assert view_id not in _ids(client, b_hr)
    assert view_id not in _ids(client, company_b.employee_headers)
    # Write: B can neither set, clear nor export through it.
    assert client.put(f"{URL}/{view_id}/company-default", headers=b_hr).status_code == 404
    assert client.delete(f"{URL}/{view_id}/company-default", headers=b_hr).status_code == 404
    body = {"entity": "employees", "view_id": view_id, "columns": [{"key": "a", "label": "A"}]}
    assert client.post(EXPORT, json=body, headers=b_hr).status_code == 404
    # A's default is untouched.
    a_list = client.get(URL, params={"entity": "employees"}, headers=a_hr).json()
    assert [v["is_company_default"] for v in a_list if v["id"] == view_id] == [True]


# --- O31 / O34: export ---


def test_export_has_exactly_the_views_columns_and_filtered_rows(
    client: TestClient, db: Session, company_a: TenantContext
):
    """Three of ten columns and a filter: the file has those three columns, in the view's
    order, and only the rows the screen sent after its filter."""
    _, h = _person(db, company_a.company_id)
    view = client.post(
        URL,
        json=_body(
            columns=["last_name", "employee_code", "department"],
            criteria=[{"field": "department", "operator": "equals", "value": "Sales"}],
        ),
        headers=h,
    ).json()
    body = {
        "entity": "employees",
        "view_id": view["id"],
        "columns": [
            {"key": "last_name", "label": "Last name"},
            {"key": "employee_code", "label": "Code"},
            {"key": "department", "label": "Department"},
        ],
        "rows": [["Rao", "E1", "Sales"], ["Shah", "E3", "Sales"]],
    }
    rows = _csv(client.post(EXPORT, json=body, headers=h))
    assert rows == [
        ["Last name", "Code", "Department"],
        ["Rao", "E1", "Sales"],
        ["Shah", "E3", "Sales"],
    ]
    assert all(len(r) == 3 for r in rows)

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "SAVED_VIEW_EXPORTED", AuditLog.entity_id == uuid.UUID(view["id"])
        )
    )
    assert audit is not None
    assert audit.details == {"entity": "employees", "columns": 3, "rows": 2, "masked_columns": 0}


def test_export_never_carries_a_column_the_view_did_not_choose(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _person(db, company_a.company_id)
    body = {
        "entity": "assets",
        "columns": [{"key": "name", "label": "Name"}, {"key": "tag", "label": "Tag"}],
        "rows": [["Laptop", "A-1", "SECRET-EXTRA", "more"], ["Phone"]],
    }
    rows = _csv(client.post(EXPORT, json=body, headers=h))
    assert rows == [["Name", "Tag"], ["Laptop", "A-1"], ["Phone", ""]]


def test_a_masked_column_stays_masked_in_an_export(
    client: TestClient, db: Session, company_a: TenantContext
):
    """O34: a view that puts bank, PAN and Aadhaar in its columns gets them masked in the
    file, whatever the screen sent, and the audit row records no value."""
    _, h = _person(db, company_a.company_id, role=UserRole.hr_admin)
    view = client.post(
        URL,
        json=_body(columns=["first_name", "bank_account_number", "pan", "aadhaar"]),
        headers=h,
    ).json()
    body = {
        "entity": "employees",
        "view_id": view["id"],
        "columns": [
            {"key": "first_name", "label": "First name"},
            {"key": "bank_account_number", "label": "Account"},
            {"key": "pan", "label": "PAN"},
            {"key": "identity", "label": "Aadhaar number"},
            {"key": "ifsc", "label": "Branch code"},
        ],
        "rows": [["Asha", "123456789012", "ABCDE1234F", "1234 5678 9012", "HDFC0001234"]],
    }
    rows = _csv(client.post(EXPORT, json=body, headers=h))
    assert rows[1][0] == "Asha"
    assert rows[1][1] == "********9012"
    assert rows[1][2] == "******234F"
    assert rows[1][3] == "**********9012"
    assert rows[1][4] == "*******1234"
    flat = "".join(rows[1])
    for secret in ("12345678", "ABCDE", "5678 ", "HDFC"):
        assert secret not in flat

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "SAVED_VIEW_EXPORTED", AuditLog.entity_id == uuid.UUID(view["id"])
        )
    )
    assert audit is not None
    assert audit.details["masked_columns"] == 4
    assert "123456789012" not in str(audit.details)


def test_export_makes_cells_spreadsheet_safe(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _person(db, company_a.company_id)
    body = {
        "entity": "projects",
        "columns": [{"key": "name", "label": "=Name"}],
        "rows": [['=HYPERLINK("x")'], ["@SUM(A1)"], ["plain"]],
    }
    rows = _csv(client.post(EXPORT, json=body, headers=h))
    assert rows == [["'=Name"], ['\'=HYPERLINK("x")'], ["'@SUM(A1)"], ["plain"]]


def test_export_validation_and_view_rules(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _person(db, company_a.company_id)
    _, other_h = _person(db, company_a.company_id)
    col = [{"key": "a", "label": "A"}]
    bad = [
        {"entity": "not_a_list", "columns": col},
        {"entity": "employees", "columns": []},
        {
            "entity": "employees",
            "columns": [{"key": "a", "label": "A"}, {"key": "a", "label": "B"}],
        },
        {"entity": "employees", "columns": [{"key": "bad key", "label": "A"}]},
        {"entity": "employees", "columns": col, "rows": [["x" * 2001]]},
        {"entity": "employees", "columns": col, "surprise": True},
    ]
    for body in bad:
        assert client.post(EXPORT, json=body, headers=h).status_code == 422, body

    # A colleague's private view is not a way in; nor is a view of another list.
    private = client.post(URL, json=_body(), headers=other_h).json()["id"]
    body = {"entity": "employees", "view_id": private, "columns": col}
    assert client.post(EXPORT, json=body, headers=h).status_code == 404
    mine = client.post(URL, json=_body(entity="leaves"), headers=h).json()["id"]
    body = {"entity": "employees", "view_id": mine, "columns": col}
    assert client.post(EXPORT, json=body, headers=h).status_code == 404
    # No view at all (the standard view) is fine.
    resp = client.post(EXPORT, json={"entity": "employees", "columns": col}, headers=h)
    assert _csv(resp) == [["A"]]


def test_export_is_rate_limited(
    client: TestClient, db: Session, company_a: TenantContext, limits_on
):
    _, h = _person(db, company_a.company_id)
    body = {"entity": "employees", "columns": [{"key": "a", "label": "A"}]}
    codes = [client.post(EXPORT, json=body, headers=h).status_code for _ in range(21)]
    assert codes[:20] == [200] * 20
    assert codes[20] == 429


def test_company_default_is_rate_limited(
    client: TestClient, db: Session, company_a: TenantContext, limits_on
):
    _, h = _person(db, company_a.company_id, role=UserRole.hr_admin)
    view = client.post(URL, json=_body(visibility="everyone"), headers=h).json()["id"]
    codes = [client.put(f"{URL}/{view}/company-default", headers=h).status_code for _ in range(31)]
    assert codes[:30] == [200] * 30
    assert codes[30] == 429
    codes = [
        client.delete(f"{URL}/{view}/company-default", headers=h).status_code for _ in range(31)
    ]
    assert codes[30] == 429
