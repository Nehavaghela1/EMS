"""Package 6.3 — second (dotted-line) reporting manager.

S1  An employee can have a second reporting manager, set on create and on update.
S2  It must be someone other than the first manager, other than the employee, and an
    active employee of the same company (400 invalid reference).
S3  The loop check covers both links: nobody can end up above themselves through a
    first or a second manager.
"""

import uuid

from fastapi.testclient import TestClient

from app.core.time import utcnow

URL = "/api/v1/employees"


def _emp(client: TestClient, headers: dict, **fields) -> dict:
    resp = client.post(
        URL,
        headers=headers,
        json={
            "first_name": fields.pop("first_name", "E"),
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": utcnow().date().isoformat(),
            **fields,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_S1_set_on_create_and_update(client, company_a):
    h = company_a.hr_headers
    lead, dotted = _emp(client, h), _emp(client, h)
    worker = _emp(
        client, h, reporting_manager_id=lead["id"], second_reporting_manager_id=dotted["id"]
    )
    got = client.get(f"{URL}/{worker['id']}", headers=h).json()
    assert (got["reporting_manager_id"], got["second_reporting_manager_id"]) == (
        lead["id"],
        dotted["id"],
    )
    other = _emp(client, h)
    resp = client.put(
        f"{URL}/{worker['id']}", headers=h, json={"second_reporting_manager_id": other["id"]}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["second_reporting_manager_id"] == other["id"]
    cleared = client.put(
        f"{URL}/{worker['id']}", headers=h, json={"second_reporting_manager_id": None}
    )
    assert cleared.json()["second_reporting_manager_id"] is None


def test_S2_who_can_be_the_second_manager(client, company_a, company_b):
    h = company_a.hr_headers
    lead = _emp(client, h)
    worker = _emp(client, h, reporting_manager_id=lead["id"])
    theirs = _emp(client, company_b.hr_headers)
    for bad in (lead["id"], worker["id"], theirs["id"], str(uuid.uuid4())):
        resp = client.put(
            f"{URL}/{worker['id']}", headers=h, json={"second_reporting_manager_id": bad}
        )
        assert resp.status_code == 400, (bad, resp.text)
    same = client.post(
        URL,
        headers=h,
        json={
            "first_name": "X",
            "email": f"{uuid.uuid4().hex[:8]}@example.com",
            "hire_date": utcnow().date().isoformat(),
            "reporting_manager_id": lead["id"],
            "second_reporting_manager_id": lead["id"],
        },
    )
    assert same.status_code == 400


def test_S3_no_loops_through_either_link(client, company_a):
    h = company_a.hr_headers
    a, b = _emp(client, h), _emp(client, h)
    # a reports (dotted) to b ...
    assert (
        client.put(
            f"{URL}/{a['id']}", headers=h, json={"second_reporting_manager_id": b["id"]}
        ).status_code
        == 200
    )
    # ... so b cannot report to a, through either link.
    first = client.put(f"{URL}/{b['id']}", headers=h, json={"reporting_manager_id": a["id"]})
    assert first.status_code == 400 and "circular" in first.text
    second = client.put(
        f"{URL}/{b['id']}", headers=h, json={"second_reporting_manager_id": a["id"]}
    )
    assert second.status_code == 400 and "circular" in second.text


def test_S4_the_profile_shows_the_second_managers_name(client, company_a):
    h = company_a.hr_headers
    dotted = _emp(client, h, first_name="Dotted")
    worker = _emp(client, h, second_reporting_manager_id=dotted["id"])
    got = client.get(f"{URL}/{worker['id']}", headers=h).json()
    assert got["second_manager_name"].startswith("Dotted")
