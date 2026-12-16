"""WP53 Item 2: Exit clearance checklist per department (C1-C4)."""

from fastapi.testclient import TestClient

from app.modules.hr.models import Department, ResignationStatus
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_6_8_clearance_checklists import _sign

URL = "/api/v1/employees"
ITEMS = "/api/v1/clearance-checklist"


def _make_leaving(client, db, company, dept_id=None):
    emp, _ = _emp(client, db, company, None)
    emp.department_id = dept_id
    emp.resignation_status = ResignationStatus.approved
    db.flush()
    return emp


def _sign_off(client: TestClient, emp_id, headers, fn="hr"):
    return _sign(client, headers, emp_id, **{f"{fn}_clearance": True})


def test_C1_employee_gets_company_plus_department_items(client: TestClient, db, company_a):
    dept_eng = Department(company_id=company_a.company_id, name="Engineering")
    dept_sales = Department(company_id=company_a.company_id, name="Sales")
    db.add_all([dept_eng, dept_sales])
    db.flush()

    client.post(
        ITEMS, headers=company_a.hr_headers, json={"function": "hr", "label": "Exit interview"}
    )
    client.post(
        ITEMS,
        headers=company_a.hr_headers,
        json={"function": "hr", "label": "Revoke GitHub", "department_id": str(dept_eng.id)},
    )
    client.post(
        ITEMS,
        headers=company_a.hr_headers,
        json={"function": "hr", "label": "Transfer CRM", "department_id": str(dept_sales.id)},
    )
    db.commit()

    emp_eng = _make_leaving(client, db, company_a, dept_id=dept_eng.id)
    db.commit()

    res = client.get(f"{URL}/{emp_eng.id}/clearance-checklist", headers=company_a.hr_headers)
    assert res.status_code == 200
    labels = {row["label"] for row in res.json()}
    assert labels == {"Exit interview", "Revoke GitHub"}

    dept_list = client.get(f"{ITEMS}?department_id={dept_eng.id}", headers=company_a.hr_headers)
    assert dept_list.status_code == 200
    by_label = {row["label"]: row for row in dept_list.json()}
    assert by_label["Exit interview"]["inherited"] is True
    assert by_label["Revoke GitHub"]["inherited"] is False


def test_C2_sign_off_blocked_until_inherited_and_dept_items_ticked(
    client: TestClient, db, company_a
):
    dept = Department(company_id=company_a.company_id, name="Engineering")
    db.add(dept)
    db.flush()

    co_item = client.post(
        ITEMS, headers=company_a.hr_headers, json={"function": "hr", "label": "Exit interview"}
    ).json()
    dept_item = client.post(
        ITEMS,
        headers=company_a.hr_headers,
        json={"function": "hr", "label": "Revoke GitHub", "department_id": str(dept.id)},
    ).json()

    emp = _make_leaving(client, db, company_a, dept_id=dept.id)
    db.commit()

    # Neither ticked -> blocked
    assert _sign_off(client, emp.id, company_a.hr_headers).status_code == 409

    # Only dept item ticked -> still blocked because inherited company-wide item is unticked
    client.put(
        f"{URL}/{emp.id}/clearance-checklist/{dept_item['id']}",
        headers=company_a.hr_headers,
        json={"ticked": True},
    )
    assert _sign_off(client, emp.id, company_a.hr_headers).status_code == 409

    # Tick inherited item -> sign-off succeeds
    client.put(
        f"{URL}/{emp.id}/clearance-checklist/{co_item['id']}",
        headers=company_a.hr_headers,
        json={"ticked": True},
    )
    assert _sign_off(client, emp.id, company_a.hr_headers).status_code == 200


def test_C3_existing_company_wide_items_unchanged(client: TestClient, db, company_a):
    client.post(
        ITEMS, headers=company_a.hr_headers, json={"function": "hr", "label": "Badge returned"}
    )
    emp = _make_leaving(client, db, company_a, dept_id=None)
    db.commit()

    res = client.get(f"{URL}/{emp.id}/clearance-checklist", headers=company_a.hr_headers)
    assert res.status_code == 200
    assert [r["label"] for r in res.json()] == ["Badge returned"]


def test_C4_other_tenant_checklist_and_department_is_404(
    client: TestClient, db, company_a, company_b
):
    dept_b = Department(company_id=company_b.company_id, name="B-Dept")
    db.add(dept_b)
    db.flush()
    item_b = client.post(
        ITEMS,
        headers=company_b.hr_headers,
        json={"function": "hr", "label": "Secret", "department_id": str(dept_b.id)},
    ).json()

    # Tenant A cannot add to Tenant B's department -> 404
    res_add = client.post(
        ITEMS,
        headers=company_a.hr_headers,
        json={"function": "hr", "label": "Cross", "department_id": str(dept_b.id)},
    )
    assert res_add.status_code == 404

    # Tenant A cannot delete Tenant B's item -> 404
    res_del = client.delete(f"{ITEMS}/{item_b['id']}", headers=company_a.hr_headers)
    assert res_del.status_code == 404
