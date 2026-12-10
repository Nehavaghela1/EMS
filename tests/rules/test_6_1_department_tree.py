"""Package 6.1 — department code and parent department.

D1  A department can have a short code (stored upper-case) and a parent.
D2  Codes are unique per company ignoring case (409); a malformed code is 422;
    another company may use the same code.
D3  The parent must be a live department of the same company (400 invalid reference).
D4  No loops: a department cannot be its own parent or sit under its own sub-department.
D5  The tree nests departments under their parents with employee counts.
D6  A department with sub-departments cannot be deleted (409) until they move.
"""

import uuid

from fastapi.testclient import TestClient

URL = "/api/v1/departments"


def _dept(client: TestClient, headers: dict, name: str, **extra) -> dict:
    resp = client.post(
        URL, headers=headers, json={"name": f"{name}-{uuid.uuid4().hex[:4]}", **extra}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_D1_code_and_parent(client, company_a):
    h = company_a.hr_headers
    eng = _dept(client, h, "Engineering", code="eng")
    assert eng["code"] == "ENG"
    blr = _dept(client, h, "Bangalore", code="ENG-BLR", parent_id=eng["id"])
    assert blr["parent_id"] == eng["id"]
    got = client.get(f"{URL}/{blr['id']}", headers=h).json()
    assert (got["code"], got["parent_id"]) == ("ENG-BLR", eng["id"])


def test_D2_codes_are_unique_per_company(client, company_a, company_b):
    _dept(client, company_a.hr_headers, "Sales", code="SAL")
    resp = client.post(URL, headers=company_a.hr_headers, json={"name": "Sales two", "code": "sal"})
    assert resp.status_code == 409, resp.text
    bad = client.post(URL, headers=company_a.hr_headers, json={"name": "Bad code", "code": "a b!"})
    assert bad.status_code == 422
    _dept(client, company_b.hr_headers, "Sales", code="SAL")  # another company may


def test_D3_the_parent_must_be_ours(client, company_a, company_b):
    theirs = _dept(client, company_b.hr_headers, "Theirs")
    for parent in (theirs["id"], str(uuid.uuid4())):
        resp = client.post(
            URL, headers=company_a.hr_headers, json={"name": "Child", "parent_id": parent}
        )
        assert resp.status_code == 400, resp.text


def test_D4_no_loops(client, company_a):
    h = company_a.hr_headers
    a = _dept(client, h, "A")
    b = _dept(client, h, "B", parent_id=a["id"])
    c = _dept(client, h, "C", parent_id=b["id"])
    assert client.put(f"{URL}/{a['id']}", headers=h, json={"parent_id": a["id"]}).status_code == 422
    resp = client.put(f"{URL}/{a['id']}", headers=h, json={"parent_id": c["id"]})
    assert resp.status_code == 422, resp.text
    assert client.put(f"{URL}/{c['id']}", headers=h, json={"parent_id": a["id"]}).status_code == 200


def test_D5_the_tree(client, company_a):
    h = company_a.hr_headers
    root = _dept(client, h, "Root")
    child = _dept(client, h, "Child", parent_id=root["id"])
    client.post(
        "/api/v1/employees",
        headers=h,
        json={
            "first_name": "E",
            "email": f"{uuid.uuid4().hex[:8]}@example.com",
            "hire_date": "2024-01-01",
            "department_id": child["id"],
        },
    )
    tree = client.get(f"{URL}/tree", headers=h).json()
    node = next(n for n in tree if n["id"] == root["id"])
    assert [c["id"] for c in node["children"]] == [child["id"]]
    assert node["children"][0]["employee_count"] == 1
    assert all(n["id"] != child["id"] for n in tree)  # not repeated at the top
    assert client.get(f"{URL}/tree", headers=company_a.employee_headers).status_code == 200


def test_D6_a_parent_cannot_be_deleted_while_it_has_children(client, company_a):
    h = company_a.hr_headers
    parent = _dept(client, h, "Parent")
    child = _dept(client, h, "Child", parent_id=parent["id"])
    resp = client.delete(f"{URL}/{parent['id']}", headers=h)
    assert resp.status_code == 409 and "sub-department" in resp.text
    assert (
        client.put(f"{URL}/{child['id']}", headers=h, json={"parent_id": None}).status_code == 200
    )
    assert client.delete(f"{URL}/{parent['id']}", headers=h).status_code in (200, 204)
