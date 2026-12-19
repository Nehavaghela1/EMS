"""Package 5 — the full and final settlement worklist (GET /employees/fnf-cases).

F&F appears only for people in a notice period: an approved exit whose settlement is
not released. Everyone else stays off the list, another company's leavers never show,
and the list is HR-level only.
"""

import uuid
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.hr.models import Employee, ResignationStatus
from app.modules.identity.models import UserRole
from tests.rules.test_2_6_exit import _auth_headers
from tests.rules.test_2_6_exit_fix1 import _create_user_and_employee

pytest_plugins = ["tests.rules.test_2_6_exit"]

URL = "/api/v1/employees/fnf-cases"


def _ids(resp: Any) -> set[str]:
    assert resp.status_code == 200, resp.text
    return {row["id"] for row in resp.json()["items"]}


def _leaver(db: Session, company_id: uuid.UUID, days_ahead: int) -> Employee:
    _, emp = _create_user_and_employee(db, company_id, UserRole.employee)
    emp.resignation_status = ResignationStatus.approved
    emp.resignation_date = utcnow().date()
    emp.last_working_date = utcnow().date() + timedelta(days=days_ahead)
    db.commit()
    return emp


def test_f1_only_people_in_a_notice_period(
    client: TestClient, exit_setup: dict[str, Any], db: Session
) -> None:
    cid = exit_setup["company_a"].id
    in_notice = _leaver(db, cid, 20)
    settled = _leaver(db, cid, 5)
    settled.fnf_settled_at = utcnow()
    _, submitted = _create_user_and_employee(db, cid, UserRole.employee)
    submitted.resignation_status = ResignationStatus.submitted
    db.commit()

    ids = _ids(client.get(URL, headers=_auth_headers(exit_setup["hr_user"])))

    assert str(in_notice.id) in ids
    assert str(settled.id) not in ids
    assert str(submitted.id) not in ids
    # Staying employees (the HR person's own record included) never appear.
    assert str(exit_setup["emp"].id) not in ids
    assert str(exit_setup["owner_emp"].id) not in ids


def test_f2_earliest_last_working_day_first(
    client: TestClient, exit_setup: dict[str, Any], db: Session
) -> None:
    cid = exit_setup["company_a"].id
    later = _leaver(db, cid, 40)
    sooner = _leaver(db, cid, 3)

    resp = client.get(URL, headers=_auth_headers(exit_setup["owner_user"]))
    order = [row["id"] for row in resp.json()["items"]]

    assert order.index(str(sooner.id)) < order.index(str(later.id))
    row = next(r for r in resp.json()["items"] if r["id"] == str(sooner.id))
    assert row["last_working_date"] == sooner.last_working_date.isoformat()


def test_f3_another_company_never_sees_them(
    client: TestClient, exit_setup: dict[str, Any], db: Session
) -> None:
    leaver = _leaver(db, exit_setup["company_a"].id, 10)

    ids = _ids(client.get(URL, headers=_auth_headers(exit_setup["hr_user_b"])))

    assert str(leaver.id) not in ids


def test_f4_employees_and_managers_are_refused(
    client: TestClient, exit_setup: dict[str, Any]
) -> None:
    for who in ("emp_user", "manager_user"):
        resp = client.get(URL, headers=_auth_headers(exit_setup[who]))
        assert resp.status_code == 403, (who, resp.text)
