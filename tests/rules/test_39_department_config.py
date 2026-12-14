"""WP39 — department configuration (Spec "Department configuration (WP39)").

T1  New fields are saved and returned: deputy head, cost centre, headcount limit. A deputy
    who is the head is refused (422); an unknown deputy is refused (400).
T2  "Every department needs a code": without a code, create and clearing a code fail (422).
T3  Tree depth limit: a sub-department past the limit, or moving a department with its
    children too deep, is refused (422).
T4  Deactivate: refused while it has active employees (409) or active sub-departments (409);
    an inactive department takes no employees and no sub-departments (422), is left out
    of ?active_only=true, and can be switched back on.
T5  Headcount limit: "warn" lets people in and marks the department over its limit;
    "block" refuses joining or moving in (409).
T6  The deputy head acts at a department-head approval level, never for themself.
T7  "Department heads see their whole department": off, a head who is a plain employee
    sees only themself; on, the head and deputy see the department and sub-departments.
T8  Leaving clears the deputy head too; another company's department gives 404.
"""

import uuid

from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.hr.service import EmployeeService
from app.modules.identity.models import User, UserRole
from app.modules.platform.service import ApprovalEngine
from app.modules.time_leave.service import AttendanceService
from tests.rules.test_4_1_shifts import _create_employee, _link_user_to_employee

DEPT = "/api/v1/departments"
EMP = "/api/v1/employees"
SETTINGS = "/api/v1/companies/me/settings"


def _set(client, ctx, **values) -> None:
    body = {"values": {f"hr.{k}": v for k, v in values.items()}}
    resp = client.put(SETTINGS, headers=ctx.hr_headers, json=body)
    assert resp.status_code == 200, resp.text


def _dept(client, ctx, **extra) -> dict:
    body = {"name": f"D {uuid.uuid4().hex[:6]}", **extra}
    resp = client.post(DEPT, headers=ctx.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _put(client, ctx, dept_id: str, **fields):
    return client.put(f"{DEPT}/{dept_id}", headers=ctx.hr_headers, json=fields)


def _person(client, ctx, dept_id: str | None = None) -> str:
    extra = {"department_id": dept_id} if dept_id else {}
    return _create_employee(client, ctx.hr_headers, **extra)["id"]


def test_T1_new_fields(client, company_a):
    head = _person(client, company_a)
    deputy = _person(client, company_a)
    d = _dept(
        client,
        company_a,
        head_employee_id=head,
        deputy_head_employee_id=deputy,
        cost_centre="  CC-104 ",  # sent with spaces: the server trims
        headcount_limit=12,
    )
    assert (d["deputy_head_employee_id"], d["cost_centre"], d["headcount_limit"]) == (
        deputy,
        "CC-104",
        12,
    )
    assert d["is_active"] is True and d["over_limit"] is False
    assert _put(client, company_a, d["id"], deputy_head_employee_id=head).status_code == 422
    unknown = _put(client, company_a, d["id"], deputy_head_employee_id=str(uuid.uuid4()))
    assert unknown.status_code == 400
    cleared = _put(client, company_a, d["id"], cost_centre="   ")
    assert cleared.json()["cost_centre"] is None
    assert (
        client.post(
            DEPT, headers=company_a.hr_headers, json={"name": "Zero", "headcount_limit": 0}
        ).status_code
        == 422
    )


def test_T2_code_required(client, company_a):
    _set(client, company_a, department_code_required=True)
    resp = client.post(DEPT, headers=company_a.hr_headers, json={"name": "No code here"})
    assert resp.status_code == 422
    d = _dept(client, company_a, code=f"C{uuid.uuid4().hex[:5]}")
    assert _put(client, company_a, d["id"], code=None).status_code == 422


def test_T3_depth_limit(client, company_a):
    _set(client, company_a, department_max_depth=2)
    top = _dept(client, company_a)
    child = _dept(client, company_a, parent_id=top["id"])
    resp = client.post(
        DEPT, headers=company_a.hr_headers, json={"name": "Too deep", "parent_id": child["id"]}
    )
    assert resp.status_code == 422
    other_top = _dept(client, company_a)
    # `top` has a child, so under `other_top` it would need three levels.
    assert _put(client, company_a, top["id"], parent_id=other_top["id"]).status_code == 422
    leaf = _dept(client, company_a)
    assert _put(client, company_a, leaf["id"], parent_id=other_top["id"]).status_code == 200


def test_T4_deactivate(client, company_a):
    d = _dept(client, company_a)
    sub = _dept(client, company_a, parent_id=d["id"])
    emp = _person(client, company_a, d["id"])
    # Each refusal on its own (a break check showed the sub-department hid the employee
    # rule when both applied): first only the employee, then only the sub-department.
    assert _put(client, company_a, sub["id"], is_active=False).status_code == 200
    blocked = _put(client, company_a, d["id"], is_active=False)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["employee_count"] == 1
    moved = client.put(f"{EMP}/{emp}", headers=company_a.hr_headers, json={"department_id": None})
    assert moved.status_code == 200, moved.text
    assert _put(client, company_a, sub["id"], is_active=True).status_code == 200
    blocked = _put(client, company_a, d["id"], is_active=False)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["child_count"] == 1
    assert _put(client, company_a, sub["id"], is_active=False).status_code == 200
    resp = _put(client, company_a, d["id"], is_active=False)
    assert resp.status_code == 200 and resp.json()["is_active"] is False

    joined = client.post(
        EMP,
        headers=company_a.hr_headers,
        json={
            "first_name": "New",
            "email": f"{uuid.uuid4().hex[:8]}@x.example.com",
            "hire_date": "2024-01-15",
            "department_id": d["id"],
        },
    )
    assert joined.status_code == 422
    nested = client.post(
        DEPT, headers=company_a.hr_headers, json={"name": "Under off", "parent_id": d["id"]}
    )
    assert nested.status_code == 422
    listed = client.get(DEPT, headers=company_a.hr_headers, params={"active_only": True}).json()
    assert d["id"] not in {x["id"] for x in listed["items"]}
    assert _put(client, company_a, d["id"], is_active=True).json()["is_active"] is True


def test_T5_headcount_limit(client, company_a):
    d = _dept(client, company_a, headcount_limit=1)
    _person(client, company_a, d["id"])
    _person(client, company_a, d["id"])  # warn (the default) lets them in
    got = client.get(f"{DEPT}/{d['id']}", headers=company_a.hr_headers).json()
    assert (got["employee_count"], got["over_limit"]) == (2, True)

    _set(client, company_a, department_headcount_limit="block")
    resp = client.post(
        EMP,
        headers=company_a.hr_headers,
        json={
            "first_name": "Third",
            "email": f"{uuid.uuid4().hex[:8]}@x.example.com",
            "hire_date": "2024-01-15",
            "department_id": d["id"],
        },
    )
    assert resp.status_code == 409
    outsider = _person(client, company_a)
    moved = client.put(
        f"{EMP}/{outsider}", headers=company_a.hr_headers, json={"department_id": d["id"]}
    )
    assert moved.status_code == 409


def test_T6_deputy_acts_at_department_head_level(client, db: Session, company_a):
    head = _person(client, company_a)
    deputy = _person(client, company_a)
    d = _dept(client, company_a, head_employee_id=head, deputy_head_employee_id=deputy)
    member = _person(client, company_a, d["id"])
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    engine = ApprovalEngine(db)
    level = {"kind": "department_head"}
    ids = engine._level_approver_ids(db.get(Employee, uuid.UUID(member)), level)
    assert ids == {uuid.UUID(head), uuid.UUID(deputy)}
    _put(client, company_a, d["id"], deputy_head_employee_id=member)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.expire_all()
    ids = engine._level_approver_ids(db.get(Employee, uuid.UUID(member)), level)
    assert ids == {uuid.UUID(head)}


def test_T7_head_sees_department_when_allowed(client, db: Session, company_a):
    head = _person(client, company_a)
    _, head_user = _link_user_to_employee(db, company_a.company_id, head, UserRole.employee)
    deputy = _person(client, company_a)
    _, deputy_user = _link_user_to_employee(db, company_a.company_id, deputy, UserRole.employee)
    d = _dept(client, company_a, head_employee_id=head, deputy_head_employee_id=deputy)
    sub = _dept(client, company_a, parent_id=d["id"])
    member = _person(client, company_a, d["id"])
    sub_member = _person(client, company_a, sub["id"])
    outsider = _person(client, company_a)

    def scope(user: User) -> set[str]:
        bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
        return {str(i) for i in AttendanceService(db)._resolve_scope(company_a.company_id, user)}

    assert scope(head_user) == {head}
    _set(client, company_a, department_head_sees_department=True)
    seen = scope(head_user)
    assert {member, sub_member, head} <= seen and outsider not in seen
    assert {member, sub_member} <= scope(deputy_user)

    leaves = client.get(
        "/api/v1/leaves",
        headers=_link_user_to_employee(db, company_a.company_id, outsider, UserRole.employee)[0],
        params={"employee_id": member},
    )
    assert leaves.status_code == 200 and leaves.json()["items"] == []


def test_T8_leaving_clears_deputy_and_other_company_404(client, db: Session, company_a, company_b):
    deputy = _person(client, company_a)
    d = _dept(client, company_a, deputy_head_employee_id=deputy)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    EmployeeService(db).clear_department_heads_for_employee(company_a.company_id, uuid.UUID(deputy))
    db.commit()
    got = client.get(f"{DEPT}/{d['id']}", headers=company_a.hr_headers).json()
    assert got["deputy_head_employee_id"] is None
    assert _put(client, company_b, d["id"], cost_centre="X").status_code == 404
    assert (
        client.put(
            f"{DEPT}/{d['id']}", headers=company_a.employee_headers, json={"cost_centre": "X"}
        ).status_code
        == 403
    )
