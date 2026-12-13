"""Package 6.6 — the bulk import and export engine.

I1  The download template is exactly the form's columns.
I2  An import checks every row with the same rules as adding it by hand: failed rows are
    reported with their line number and reasons, and every other row is imported.
I3  A file whose columns don't match the template, an empty file, or too many rows is
    refused whole (422); a file over 1 MB is 413.
I4  Employees: department, location and manager are given by code or name and must
    exist; a repeated email in the file fails that row.
I5  Holidays import and export round-trip, and exported cells are safe from spreadsheet
    formulas.
I6  Import and export have their own permission per form: switching off HR's import of
    departments still lets HR export them. Managers and employees get 403.
I7  Each company only imports into, and exports, its own data.
I8  Every import and export is audited with counts only, and imports are rate limited.
I9  Date columns are read and written in the company's locale.date_format (ISO is also
    read): an exported file imports back unchanged, and a date in another format is a
    failed row.
"""

import csv
import io
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Department, Employee
from app.modules.identity.models import UserRole
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext, _make_user_headers

URL = "/api/v1/imports"


def _csv(rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue().encode()


def _upload(client: TestClient, headers: dict, form: str, content: bytes):
    return client.post(
        f"{URL}/{form}", headers=headers, files={"file": ("data.csv", content, "text/csv")}
    )


def _rows(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


def test_I1_the_template_is_the_columns(client, company_a):
    resp = client.get(f"{URL}/departments/template", headers=company_a.hr_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert _rows(resp.content) == [["name", "code", "parent_code", "description"]]
    forms = client.get(f"{URL}/forms", headers=company_a.hr_headers).json()
    assert {f["key"] for f in forms} == {"departments", "holidays", "employees"}


def test_I2_bad_rows_are_reported_and_the_rest_imported(client, db: Session, company_a):
    tag = uuid.uuid4().hex[:4].upper()
    existing = client.post(
        "/api/v1/departments", headers=company_a.hr_headers, json={"name": f"Taken {tag}"}
    ).json()
    content = _csv(
        [
            ["name", "code", "parent_code", "description"],
            [f"Engineering {tag}", f"E{tag}", "", "Builds things"],
            [f"Platform {tag}", f"P{tag}", f"e{tag}", ""],
            ["Bad code", "a b!", "", ""],
            [existing["name"], "", "", ""],
            ["", "", "", ""],
            [f"Orphan {tag}", "", "NOPE", ""],
        ]
    )
    resp = _upload(client, company_a.hr_headers, "departments", content)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["rows"], body["imported"]) == (6, 2)
    failed = {f["row"]: " ".join(f["errors"]) for f in body["failed"]}
    assert set(failed) == {4, 5, 6, 7}
    assert "code" in failed[4]
    assert "already exists" in failed[5]
    assert "name: required" in failed[6]
    assert "NOPE" in failed[7]
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    platform = db.scalar(select(Department).where(Department.code == f"P{tag}"))
    engineering = db.scalar(select(Department).where(Department.code == f"E{tag}"))
    assert platform is not None and engineering is not None
    assert platform.parent_id == engineering.id


def test_I3_files_refused_whole(client, company_a):
    h = company_a.hr_headers
    wrong = _upload(client, h, "departments", _csv([["title", "code"], ["X", "Y"]]))
    assert wrong.status_code == 422
    assert wrong.json()["error"]["details"] == {"missing": ["name"], "unknown": ["title"]}
    assert _upload(client, h, "departments", _csv([["name"]])).status_code == 422
    many = _csv([["name"]] + [[f"D{i}"] for i in range(1001)])
    assert _upload(client, h, "departments", many).status_code == 422
    huge = b"name\n" + b"x" * 1_000_001
    assert _upload(client, h, "departments", huge).status_code == 413
    assert _upload(client, h, "departments", b"\xff\xfe\x00bad").status_code == 422


def test_I4_employees_by_code(client, db: Session, company_a):
    h = company_a.hr_headers
    tag = uuid.uuid4().hex[:4].upper()
    dept = client.post(
        "/api/v1/departments", headers=h, json={"name": f"Fin {tag}", "code": f"F{tag}"}
    ).json()
    boss = client.post(
        "/api/v1/employees",
        headers=h,
        json={
            "first_name": "Boss",
            "email": f"boss-{tag}@example.com",
            "hire_date": utcnow().date().isoformat(),
        },
    ).json()
    today = utcnow().date().isoformat()
    header = ["first_name", "email", "hire_date", "department_code", "reporting_manager_code"]
    content = _csv(
        [
            header,
            ["Asha", f"asha-{tag}@example.com", today, f"f{tag}", boss["employee_code"]],
            ["Again", f"ASHA-{tag}@example.com", today, "", ""],
            ["NoDept", f"nd-{tag}@example.com", today, "MISSING", ""],
            ["BadMail", "not-an-email", today, "", ""],
            # Month first: not a date in this company's DD/MM/YYYY format.
            ["BadDate", f"bd-{tag}@example.com", "12/31/2026", "", ""],
        ]
    )
    body = _upload(client, h, "employees", content).json()
    assert body["imported"] == 1, body
    assert [f["row"] for f in body["failed"]] == [3, 4, 5, 6]
    assert "earlier in the file" in body["failed"][0]["errors"][0]
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    asha = db.scalar(select(Employee).where(Employee.email == f"asha-{tag}@example.com".lower()))
    assert asha is not None
    assert str(asha.department_id) == dept["id"]
    assert str(asha.reporting_manager_id) == boss["id"]
    assert asha.employee_code  # a code was issued exactly as for a hand-added employee


def test_I5_holidays_round_trip_and_safe_cells(client, company_a):
    h = company_a.hr_headers
    year = utcnow().year + 1
    content = _csv(
        [
            ["name", "date", "optional"],
            ["Republic Day", f"{year}-01-26", "no"],
            ["=HYPERLINK(evil)", f"{year}-03-14", "yes"],
            ["Bad flag", f"{year}-05-01", "maybe"],
        ]
    )
    body = _upload(client, h, "holidays", content).json()
    assert body["imported"] == 2 and body["failed"][0]["row"] == 4
    out = client.get(f"{URL}/holidays/export?year={year}", headers=h)
    assert out.status_code == 200
    rows = _rows(out.content)
    assert rows[0] == ["name", "date", "optional", "department_code"]
    # Exported dates are in the company's locale.date_format (default DD/MM/YYYY).
    assert ["Republic Day", f"26/01/{year}", "no", ""] in rows
    assert ["'=HYPERLINK(evil)", f"14/03/{year}", "yes", ""] in rows


def test_I6_import_and_export_are_separate_permissions(client, db: Session, company_a):
    h = company_a.hr_headers
    for headers in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(f"{URL}/forms", headers=headers).status_code == 403
        assert client.get(f"{URL}/departments/export", headers=headers).status_code == 403
        assert _upload(client, headers, "departments", _csv([["name"], ["X"]])).status_code == 403
    owner = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    resp = client.put(
        "/api/v1/companies/me/permissions",
        headers=owner,
        json={
            "changes": [
                {
                    "key": "hr.import_departments",
                    "role": "hr_admin",
                    "level": "none",
                    "scope": "company",
                }
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    assert _upload(client, h, "departments", _csv([["name"], ["Y"]])).status_code == 403
    assert client.get(f"{URL}/departments/export", headers=h).status_code == 200
    form = next(
        f for f in client.get(f"{URL}/forms", headers=h).json() if f["key"] == "departments"
    )
    assert (form["can_import"], form["can_export"]) == (False, True)


def test_I7_own_company_only(client, company_a, company_b):
    name = f"Only A {uuid.uuid4().hex[:6]}"
    _upload(client, company_a.hr_headers, "departments", _csv([["name"], [name]]))
    a = _rows(client.get(f"{URL}/departments/export", headers=company_a.hr_headers).content)
    b = _rows(client.get(f"{URL}/departments/export", headers=company_b.hr_headers).content)
    assert any(r[0] == name for r in a)
    assert all(r[0] != name for r in b)


def test_I8_audited_and_rate_limited(client, db: Session, company_a: TenantContext, limits_on):
    h = company_a.hr_headers
    name = f"Audit {uuid.uuid4().hex[:6]}"
    _upload(client, h, "departments", _csv([["name"], [name], [""]]))
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    log = db.scalars(
        select(AuditLog)
        .where(AuditLog.company_id == company_a.company_id, AuditLog.action == "BULK_IMPORT")
        .order_by(AuditLog.created_at.desc())
    ).first()
    assert log is not None
    assert log.details == {"form": "departments", "rows": 2, "imported": 1, "failed": 1}
    codes = [
        _upload(client, h, "departments", _csv([["name"], [""]])).status_code for _ in range(6)
    ]
    assert 429 in codes


def _set_date_format(client: TestClient, headers: dict, choice: str) -> None:
    resp = client.put(
        "/api/v1/companies/me/settings",
        headers=headers,
        json={"values": {"locale.date_format": choice}},
    )
    assert resp.status_code == 200, resp.text


def test_I9_dates_use_the_company_format_both_ways(client, company_a, company_b):
    h = company_a.hr_headers
    year = utcnow().year + 1

    # The form tells people which format to type, with the example in it.
    forms = {f["key"]: f for f in client.get(f"{URL}/forms", headers=h).json()}
    date_col = next(c for c in forms["holidays"]["columns"] if c["name"] == "date")
    assert date_col["hint"].startswith("DD/MM/YYYY") and date_col["example"] == "26/01/2027"

    # Default DD/MM/YYYY: 05/04 is 5 April; ISO is read too; MM/DD (04/25) is not a date.
    body = _upload(
        client,
        h,
        "holidays",
        _csv(
            [
                ["name", "date", "optional"],
                ["Day month", f"05/04/{year}", "no"],
                ["Iso", f"{year}-06-07", "no"],
                ["Month first", f"04/25/{year}", "no"],
            ]
        ),
    ).json()
    assert body["imported"] == 2
    assert body["failed"] == [{"row": 4, "errors": ["date: not a date in the DD/MM/YYYY format"]}]

    # Switch to MM/DD/YYYY: the same 04/25 now imports as 25 April, and the export
    # writes every date that way.
    _set_date_format(client, h, "MM/DD/YYYY")
    again = _upload(
        client, h, "holidays", _csv([["name", "date"], ["Month first", f"04/25/{year}"]])
    ).json()
    assert again["imported"] == 1, again
    exported = _rows(client.get(f"{URL}/holidays/export?year={year}", headers=h).content)
    dates = {r[0]: r[1] for r in exported[1:]}
    assert dates == {
        "Day month": f"04/05/{year}",
        "Iso": f"06/07/{year}",
        "Month first": f"04/25/{year}",
    }

    # Round trip: company B, also on MM/DD/YYYY, imports A's exported file unchanged.
    _set_date_format(client, company_b.hr_headers, "MM/DD/YYYY")
    content = _csv(exported)
    result = _upload(client, company_b.hr_headers, "holidays", content).json()
    assert result["imported"] == 3, result
    exported_b = _rows(
        client.get(f"{URL}/holidays/export?year={year}", headers=company_b.hr_headers).content
    )
    assert sorted(exported_b[1:]) == sorted(exported[1:])
