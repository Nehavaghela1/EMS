"""Work prompt 25 — employee fields an owner controls.

F1  Hiding a field removes it from every employee response (and its list link with it),
    not merely from the screen; showing it again brings it back.
F2  A mandatory field missing on create gives 422; an update may not empty it; an
    update that does not touch it is fine.
F3  Protected fields (first name, employee code, joining date, work email, employment
    type) cannot be hidden or made optional, and show as always required.
F4  A custom field of each type round-trips; a wrong value is refused (422).
F5  At most 50 custom fields per company, with a clear error.
F6  A deactivated custom field keeps its stored values and stops appearing.
F7  The import template and form carry custom fields and mandatory ones; an import
    stores custom values; export carries custom values and leaves hidden fields out.
F8  Another company's configuration is invisible: its hidden fields, custom fields and
    values never reach this company, and its custom field is 404 here.
F9  Only HR-level changes the configuration or custom values.
"""

import csv
import io
import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.time import utcnow
from app.modules.hr.models import EmployeeCustomField, EmployeeCustomFieldValue
from tests.conftest import TenantContext

URL = "/api/v1/employee-fields"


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


def _set(client: TestClient, tenant: TenantContext, key: str, **body: Any):
    return client.patch(f"{URL}/standard/{key}", headers=tenant.hr_headers, json=body)


def _custom(client: TestClient, tenant: TenantContext, **body: Any) -> dict:
    resp = client.post(f"{URL}/custom", headers=tenant.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_F1_a_hidden_field_is_not_in_the_api(client, company_a):
    emp = _emp(client, company_a, phone="9876543210", position="Accountant")
    assert _set(client, company_a, "phone", visible=False).status_code == 200
    assert _set(client, company_a, "position", visible=False).status_code == 200

    one = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()
    assert "phone" not in one and "position" not in one and "designation_id" not in one
    assert one["first_name"] == "Emp"
    listed = client.get("/api/v1/employees", headers=company_a.hr_headers).json()["items"]
    assert all("phone" not in e for e in listed)
    updated = client.put(
        f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers, json={"last_name": "X"}
    ).json()
    assert "phone" not in updated

    _set(client, company_a, "phone", visible=True)
    again = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()
    assert again["phone"] == "9876543210"


def test_F2_mandatory_fields(client, company_a):
    assert _set(client, company_a, "phone", mandatory=True).status_code == 200
    missing = client.post(
        "/api/v1/employees",
        headers=company_a.hr_headers,
        json={
            "first_name": "NoPhone",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": utcnow().date().isoformat(),
        },
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["details"]["missing"] == ["phone"]

    emp = _emp(client, company_a, phone="9876543210")
    emptied = client.put(
        f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers, json={"phone": None}
    )
    assert emptied.status_code == 422
    other = client.put(
        f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers, json={"last_name": "Rao"}
    )
    assert other.status_code == 200

    hidden_and_required = _set(client, company_a, "gender", visible=False, mandatory=True)
    assert hidden_and_required.status_code == 422


def test_F3_protected_fields_cannot_change(client, company_a):
    for key in ("first_name", "employee_code", "hire_date", "email", "employment_type"):
        assert _set(client, company_a, key, visible=False).status_code == 422, key
        assert _set(client, company_a, key, mandatory=False).status_code == 422, key
    layout = client.get(URL, headers=company_a.hr_headers).json()
    first = next(f for f in layout["fields"] if f["key"] == "first_name")
    assert first["protected"] and first["mandatory"] and first["visible"]
    assert _set(client, company_a, "no_such_field", visible=False).status_code == 404


def test_F4_custom_field_of_each_type_round_trips(client, company_a):
    _custom(client, company_a, label="Union number", field_type="text")
    _custom(client, company_a, label="Shoe size", field_type="number")
    _custom(client, company_a, label="Medical check", field_type="date", section="personal")
    _custom(
        client, company_a, label="Blood group", field_type="dropdown", options=["A+", "B+", "O+"]
    )
    _custom(client, company_a, label="Has vehicle", field_type="checkbox")
    _custom(client, company_a, label="Signed policy", field_type="file")
    file_id = str(uuid.uuid4())
    values = {
        "union_number": "U-42",
        "shoe_size": "9.5",
        "medical_check": "2026-05-01",
        "blood_group": "O+",
        "has_vehicle": True,
        "signed_policy": file_id,
    }
    emp = _emp(client, company_a, custom_fields=values)
    assert emp["custom_fields"] == values
    got = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()
    assert got["custom_fields"] == values

    changed = client.put(
        f"/api/v1/employees/{emp['id']}",
        headers=company_a.hr_headers,
        json={"custom_fields": {"shoe_size": 10, "has_vehicle": False}},
    ).json()
    assert changed["custom_fields"]["shoe_size"] == "10"
    assert changed["custom_fields"]["has_vehicle"] is False

    for bad in (
        {"blood_group": "Z-"},
        {"shoe_size": "big"},
        {"medical_check": "May"},
        {"signed_policy": "not-an-id"},
        {"no_such": "x"},
    ):
        resp = client.put(
            f"/api/v1/employees/{emp['id']}",
            headers=company_a.hr_headers,
            json={"custom_fields": bad},
        )
        assert resp.status_code == 422, bad

    no_options = client.post(
        f"{URL}/custom", headers=company_a.hr_headers, json={"label": "X", "field_type": "dropdown"}
    )
    assert no_options.status_code == 422


def test_F4_a_mandatory_custom_field_is_required_on_create(client, company_a):
    _custom(client, company_a, label="Union number", field_type="text", mandatory=True)
    resp = client.post(
        "/api/v1/employees",
        headers=company_a.hr_headers,
        json={
            "first_name": "X",
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": utcnow().date().isoformat(),
        },
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["details"]["missing"] == ["union_number"]


def test_F5_fifty_custom_fields_at_most(client, db, company_a):
    for i in range(50):
        db.add(
            EmployeeCustomField(
                company_id=company_a.company_id,
                label=f"Field {i}",
                key=f"field_{i}",
                field_type="text",
                section="basic",
                display_order=i,
                mandatory=False,
                is_active=i % 2 == 0,  # switched-off fields still count
            )
        )
    db.commit()
    resp = client.post(
        f"{URL}/custom",
        headers=company_a.hr_headers,
        json={"label": "One more", "field_type": "text"},
    )
    assert resp.status_code == 409
    assert "at most 50 custom fields" in resp.json()["error"]["message"]


def test_F6_a_deactivated_field_keeps_its_values(client, db, company_a):
    field = _custom(client, company_a, label="Union number", field_type="text")
    emp = _emp(client, company_a, custom_fields={"union_number": "U-7"})
    off = client.patch(
        f"{URL}/custom/{field['id']}", headers=company_a.hr_headers, json={"is_active": False}
    )
    assert off.status_code == 200
    got = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()
    assert "union_number" not in got["custom_fields"]
    stored = db.scalar(
        select(EmployeeCustomFieldValue.value_text).where(
            EmployeeCustomFieldValue.employee_id == uuid.UUID(emp["id"])
        )
    )
    assert stored == "U-7"
    refused = client.put(
        f"/api/v1/employees/{emp['id']}",
        headers=company_a.hr_headers,
        json={"custom_fields": {"union_number": "U-8"}},
    )
    assert refused.status_code == 422

    client.patch(
        f"{URL}/custom/{field['id']}", headers=company_a.hr_headers, json={"is_active": True}
    )
    back = client.get(f"/api/v1/employees/{emp['id']}", headers=company_a.hr_headers).json()
    assert back["custom_fields"] == {"union_number": "U-7"}


def test_F7_import_template_import_and_export(client, db, company_a, monkeypatch):
    _custom(client, company_a, label="Union number", field_type="text", mandatory=True)
    _set(client, company_a, "phone", mandatory=True)
    _set(client, company_a, "personal_email", visible=False)

    template = client.get("/api/v1/imports/employees/template", headers=company_a.hr_headers)
    header = next(csv.reader(io.StringIO(template.content.decode("utf-8-sig"))))
    assert "custom_union_number" in header
    forms = client.get("/api/v1/imports/forms", headers=company_a.hr_headers).json()
    columns = {c["name"]: c for c in next(f for f in forms if f["key"] == "employees")["columns"]}
    assert columns["custom_union_number"]["required"] is True
    assert columns["phone"]["required"] is True

    email = f"{uuid.uuid4().hex[:10]}@example.com"
    body = (
        "first_name,email,hire_date,phone,custom_union_number\n"
        f"Imported,{email},{utcnow().date().isoformat()},9876543210,U-99\n"
    )
    resp = client.post(
        "/api/v1/imports/employees",
        headers=company_a.hr_headers,
        files={"file": ("e.csv", body.encode(), "text/csv")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["imported"] == 1, resp.json()
    listed = client.get(
        "/api/v1/employees", headers=company_a.hr_headers, params={"q": "Imported"}
    ).json()["items"]
    assert listed[0]["custom_fields"] == {"union_number": "U-99"}

    from app.workers.tasks import hr as hr_tasks

    monkeypatch.setattr(hr_tasks, "get_task_db_session", lambda: db)
    res = hr_tasks.export_employees_csv_task(
        company_id=str(company_a.company_id), actor_id=str(uuid.uuid4()), actor_role="hr_admin"
    )
    with open(res["file_path"], encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    # WP35: the export writes the import names (custom_<key>, personal_email) so it imports back.
    assert "custom_union_number" in rows[0]
    assert "personal_email" not in rows[0]
    imported = next(r for r in rows if email in r)
    assert imported[rows[0].index("custom_union_number")] == "U-99"


def test_F8_another_companys_configuration_is_invisible(client, company_a, company_b):
    _set(client, company_a, "phone", visible=False)
    theirs = _custom(client, company_a, label="Union number", field_type="text")
    mine = _emp(client, company_b, phone="9876543210")
    got = client.get(f"/api/v1/employees/{mine['id']}", headers=company_b.hr_headers).json()
    assert got["phone"] == "9876543210"
    layout = client.get(URL, headers=company_b.hr_headers).json()
    assert all(f["key"] != "union_number" for f in layout["fields"])
    assert next(f for f in layout["fields"] if f["key"] == "phone")["visible"] is True
    resp = client.patch(
        f"{URL}/custom/{theirs['id']}", headers=company_b.hr_headers, json={"label": "Mine"}
    )
    assert resp.status_code == 404
    unknown = client.put(
        f"/api/v1/employees/{mine['id']}",
        headers=company_b.hr_headers,
        json={"custom_fields": {"union_number": "x"}},
    )
    assert unknown.status_code == 422


def test_F9_only_hr_level_changes_fields(client, company_a):
    assert client.get(URL, headers=company_a.employee_headers).status_code == 200
    for headers in (company_a.manager_headers, company_a.employee_headers):
        assert (
            client.patch(
                f"{URL}/standard/phone", headers=headers, json={"visible": False}
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"{URL}/custom", headers=headers, json={"label": "X", "field_type": "text"}
            ).status_code
            == 403
        )
