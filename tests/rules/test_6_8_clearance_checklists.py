"""Phase 6 offboarding — clearance checklists: tick items rather than a bare signature.

K1  HR keeps a checklist per clearance function (IT, finance, HR); others get 403.
K2  With items for a function, its clearance cannot be signed off until every item is
    ticked for the leaving employee (409 naming what is missing); with none, sign-off
    works exactly as before.
K3  Whoever may sign a function's clearance may tick its items: HR level, or a manager
    of a department with that clearance function. Others get 403; nobody ticks their own.
K4  An item cannot be unticked once its clearance is signed off (409); nothing changes
    after settlement; another company's employee is 404.
"""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.identity.models import UserRole
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_4_3_profile_changes import _headers

ITEMS = "/api/v1/clearance-checklist"
URL = "/api/v1/employees"


def _item(client: TestClient, tenant: TenantContext, function: str, label: str) -> dict:
    resp = client.post(
        ITEMS, headers=tenant.hr_headers, json={"function": function, "label": label}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _leaving(client: TestClient, db: Session, tenant: TenantContext):
    emp, _ = _emp(client, db, tenant, None)
    resp = client.post(
        f"{URL}/{emp.id}/terminate",
        headers=tenant.hr_headers,
        json={"termination_date": str(default_company_today()), "reason": "Ended"},
    )
    assert resp.status_code == 200, resp.text
    return emp


def _tick(client, headers, emp_id, item_id, ticked=True):
    return client.put(
        f"{URL}/{emp_id}/clearance-checklist/{item_id}", headers=headers, json={"ticked": ticked}
    )


def _sign(client, headers, emp_id, **flags):
    return client.put(f"{URL}/{emp_id}/fnf/clearance", headers=headers, json=flags)


def test_K1_hr_keeps_the_checklist(client, company_a):
    laptop = _item(client, company_a, "it", "Laptop returned")
    assert _item(client, company_a, "it", "Email disabled")["function"] == "it"
    listed = client.get(ITEMS, headers=company_a.hr_headers).json()
    assert [i["label"] for i in listed if i["function"] == "it"] == [
        "Laptop returned",
        "Email disabled",
    ]
    assert (
        client.post(
            ITEMS, headers=company_a.hr_headers, json={"function": "x", "label": "y"}
        ).status_code
        == 422
    )
    for h in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(ITEMS, headers=h).status_code == 403
        assert (
            client.post(ITEMS, headers=h, json={"function": "it", "label": "z"}).status_code == 403
        )
    assert client.delete(f"{ITEMS}/{laptop['id']}", headers=company_a.hr_headers).status_code == 204
    assert [i["label"] for i in client.get(ITEMS, headers=company_a.hr_headers).json()] == [
        "Email disabled"
    ]


def test_K2_sign_off_needs_every_item(client, db: Session, company_a):
    h = company_a.hr_headers
    laptop = _item(client, company_a, "it", "Laptop returned")
    badge = _item(client, company_a, "it", "Badge returned")
    emp = _leaving(client, db, company_a)
    refused = _sign(client, h, emp.id, it_clearance=True)
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["missing"] == ["Laptop returned", "Badge returned"]
    assert _tick(client, h, emp.id, laptop["id"]).status_code == 200
    still = _sign(client, h, emp.id, it_clearance=True)
    assert still.json()["error"]["details"]["missing"] == ["Badge returned"]
    rows = _tick(client, h, emp.id, badge["id"]).json()
    assert all(r["ticked"] for r in rows if r["function"] == "it")
    assert _sign(client, h, emp.id, it_clearance=True).status_code == 200
    # No finance items: finance sign-off is unchanged.
    assert _sign(client, h, emp.id, finance_clearance=True).status_code == 200


def test_K3_who_may_tick(client, db: Session, company_a):
    item = _item(client, company_a, "it", "Laptop returned")
    emp = _leaving(client, db, company_a)
    it_dept = client.post(
        "/api/v1/departments",
        headers=company_a.hr_headers,
        json={"name": f"IT {utcnow().timestamp()}", "clearance_function": "it"},
    ).json()
    it_mgr, it_user = _emp(client, db, company_a, UserRole.manager, department_id=it_dept["id"])
    _, plain_mgr = _emp(client, db, company_a, UserRole.manager)
    assert _tick(client, _headers(plain_mgr, company_a), emp.id, item["id"]).status_code == 403
    assert _tick(client, company_a.employee_headers, emp.id, item["id"]).status_code == 403
    hr_view = client.get(f"{URL}/{emp.id}/clearance-checklist", headers=company_a.hr_headers)
    assert [r["ticked"] for r in hr_view.json()] == [False]  # nothing was recorded
    ok = _tick(client, _headers(it_user, company_a), emp.id, item["id"])
    assert ok.status_code == 200, ok.text
    view = client.get(
        f"{URL}/{emp.id}/clearance-checklist", headers=_headers(it_user, company_a)
    ).json()
    assert [(r["label"], r["ticked"]) for r in view] == [("Laptop returned", True)]

    # The IT manager, leaving next week, cannot tick their own checklist.
    later = client.post(
        f"{URL}/{it_mgr.id}/terminate",
        headers=company_a.hr_headers,
        json={
            "termination_date": str(default_company_today() + timedelta(days=7)),
            "reason": "Ended",
        },
    )
    assert later.status_code == 200, later.text
    assert _tick(client, _headers(it_user, company_a), it_mgr.id, item["id"]).status_code == 403


def test_K4_frozen_after_sign_off_and_other_company(client, db: Session, company_a, company_b):
    h = company_a.hr_headers
    item = _item(client, company_a, "hr", "Exit interview")
    emp_id = _leaving(client, db, company_a).id
    current_id = _emp(client, db, company_a, None)[0].id
    _tick(client, h, emp_id, item["id"])
    assert _sign(client, h, emp_id, hr_clearance=True).status_code == 200
    assert _tick(client, h, emp_id, item["id"], ticked=False).status_code == 409
    assert _tick(client, company_b.hr_headers, emp_id, item["id"]).status_code == 404
    assert (
        client.get(f"{URL}/{emp_id}/clearance-checklist", headers=company_b.hr_headers).status_code
        == 404
    )
    assert _tick(client, h, current_id, item["id"]).status_code == 409  # no approved exit
