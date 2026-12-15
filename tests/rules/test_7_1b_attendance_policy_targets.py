"""Package 7.1b — attendance policies for a person, department, role, level or location.

T1  A policy applies to at most one thing: a person, a department, a designation (job
    role), a grade (level), a location, a system role or a group; none means everyone.
    Two at once, an unknown id, another company's id or an unknown role is 422.
T2  Each exact target has at most one live policy (409), the everyone-policy included;
    editing a policy keeps its own target; a deleted policy frees its target.
T3  Each employee resolves to exactly one policy: a policy naming the person wins;
    otherwise the matching policy with the lowest priority number; everyone comes last.
T4  A system-role policy (e.g. managers) and a level policy reach the right people.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import UserRole
from app.modules.time_leave.models import Attendance, AttendanceStatus
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp
from tests.rules.test_7_1_attendance_policies import URL, _last_month, _settle, _worker

LISTS = "/api/v1/people-lists"


def _post(client: TestClient, tenant: TenantContext, **fields):
    return client.post(
        URL, headers=tenant.hr_headers, json={"name": f"P-{uuid.uuid4().hex[:6]}", **fields}
    )


def _dept(client: TestClient, tenant: TenantContext) -> str:
    resp = client.post(
        "/api/v1/departments",
        headers=tenant.hr_headers,
        json={"name": f"D {uuid.uuid4().hex[:6]}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _grade(client: TestClient, tenant: TenantContext) -> str:
    tag = uuid.uuid4().hex[:4]
    resp = client.post(
        f"{LISTS}/grades",
        headers=tenant.hr_headers,
        json={"name": f"Grade {tag}", "code": f"G{tag[:3]}".upper()},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _missed_days(client, tenant) -> dict[str, str]:
    year, month, _ = _last_month()
    body = _settle(client, tenant, year, month).json()
    return {p["employee_id"]: p["days"] for p in body["penalties"] if p["kind"] == "missed_punch"}


def test_T1_one_target_and_checked(client, db: Session, company_a, company_b):
    dept = _dept(client, company_a)
    grade = _grade(client, company_a)
    emp, _ = _emp(client, db, company_a, None)
    for fields in (
        {"department_id": dept},
        {"grade_id": grade},
        {"employee_id": str(emp.id)},
        {"user_role": "manager"},
    ):
        made = _post(client, company_a, **fields)
        assert made.status_code == 201, (fields, made.text)
        key, value = next(iter(fields.items()))
        assert made.json()[key] == value
    other_dept = _dept(client, company_b)
    for bad in (
        {"department_id": dept, "grade_id": grade},
        {"department_id": str(uuid.uuid4())},
        {"department_id": other_dept},
        {"designation_id": str(uuid.uuid4())},
        {"grade_id": str(uuid.uuid4())},
        {"location_id": str(uuid.uuid4())},
        {"employee_id": str(uuid.uuid4())},
        {"user_role": "super_admin"},
    ):
        assert _post(client, company_a, **bad).status_code == 422, bad


def test_T2_one_policy_per_target(client, company_a):
    dept = _dept(client, company_a)
    first = _post(client, company_a, department_id=dept)
    assert first.status_code == 201
    assert _post(client, company_a, department_id=dept).status_code == 409
    everyone = _post(client, company_a)
    assert everyone.status_code == 201
    assert _post(client, company_a).status_code == 409
    kept = client.put(
        f"{URL}/{first.json()['id']}",
        headers=company_a.hr_headers,
        json={"name": first.json()["name"], "department_id": dept, "priority": 7},
    )
    assert kept.status_code == 200 and kept.json()["priority"] == 7
    assert (
        client.delete(f"{URL}/{first.json()['id']}", headers=company_a.hr_headers).status_code
        == 204
    )
    assert _post(client, company_a, department_id=dept).status_code == 201


def test_T3_exactly_one_policy_each(client, db: Session, company_a):
    _, _, first = _last_month()
    dept = _dept(client, company_a)
    grade = _grade(client, company_a)
    named = _worker(client, db, company_a, first)
    in_dept = _worker(client, db, company_a, first)
    in_both = _worker(client, db, company_a, first)
    outside = _worker(client, db, company_a, first)
    for emp_id, fields in (
        (named, {"department_id": dept}),
        (in_dept, {"department_id": dept}),
        (in_both, {"department_id": dept, "grade_id": grade}),
    ):
        bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
        row = db.get(Employee, emp_id)
        assert row is not None
        for key, value in fields.items():
            setattr(row, key, uuid.UUID(value))
        db.commit()
    assert _post(client, company_a, missed_punch_penalty_days="1").status_code == 201
    assert (
        _post(
            client, company_a, department_id=dept, priority=50, missed_punch_penalty_days="0.5"
        ).status_code
        == 201
    )
    # The level policy has a lower number, so it beats the department one for in_both.
    assert (
        _post(
            client, company_a, grade_id=grade, priority=10, missed_punch_penalty_days="0"
        ).status_code
        == 201
    )
    # Naming the person wins over everything, whatever its priority number.
    assert (
        _post(
            client, company_a, employee_id=str(named), priority=999, missed_punch_penalty_days="0"
        ).status_code
        == 201
    )
    days = _missed_days(client, company_a)
    assert str(named) not in days
    assert days[str(in_dept)] == "0.5"
    assert str(in_both) not in days
    assert days[str(outside)] == "1.0"


def test_T4_role_policy(client, db: Session, company_a):
    _, _, first = _last_month()
    plain = _worker(client, db, company_a, first)
    lead_emp, lead_user = _emp(client, db, company_a, UserRole.manager)
    assert lead_user is not None and lead_emp.user_id == lead_user.id
    # One missed punch for the manager.
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(
        Attendance(
            company_id=company_a.company_id,
            employee_id=lead_emp.id,
            date=first,
            status=AttendanceStatus.mispunch,
        )
    )
    db.commit()
    assert _post(client, company_a, missed_punch_penalty_days="1").status_code == 201
    assert (
        _post(client, company_a, user_role="manager", missed_punch_penalty_days="0.5").status_code
        == 201
    )
    days = _missed_days(client, company_a)
    assert days[str(lead_emp.id)] == "0.5"
    assert days[str(plain)] == "1.0"
