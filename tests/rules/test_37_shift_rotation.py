"""WP37 — shift rotation, roster, day overrides and shift pay (Spec "Shift rotation,
roster and shift pay").

T1  Rotations are checked: every day is one of the company's shifts or a day off, at
    least one working day, unique names (409); only configure may write (403).
T2  The resolver: a rotation repeats from its anchor; a department rotation reaches its
    people; a direct assignment beats a rotation; a day override beats everything.
T3  Roster scope: HR sees everyone, a manager the team, an employee only themself;
    more than 62 days is refused (422).
T4  A rotation's day off is a weekly off and its working day is a working day, whatever
    the weekday (the work calendar follows the resolver).
T5  Shift pay: (shift allowance + night allowance) x days present on that shift becomes
    one automatic line, and the run pays it as ADJ_SHIFT_PAY.
T6  No allowance-bearing shift: no shift-pay line at all (everyone else's pay unchanged).
T7  Another company's rotation, assignment and override give 404; an assigned rotation
    cannot be deleted (409); every write is audited.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import UserRole
from app.modules.platform.models import AuditLog
from app.modules.time_leave.service import WorkCalendarResolver
from tests.rules.test_4_1_shifts import _create_employee, _link_user_to_employee
from tests.rules.test_5_4_payroll_runs import _fill, _month_back, _post_run, _staff, _structure

SHIFTS = "/api/v1/shifts"
ROT = f"{SHIFTS}/rotations"
ASSIGN = f"{SHIFTS}/rotation-assignments"
OVERRIDE = f"{SHIFTS}/overrides"
ROSTER = f"{SHIFTS}/roster"
ADJ = "/api/v1/payroll/adjustments"
RUNS = "/api/v1/payroll/runs"
ANCHOR = date(2026, 3, 2)  # stored and compared only with other fixed dates


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _shift(client, ctx, name: str, **extra) -> str:
    body = {"name": f"{name} {uuid.uuid4().hex[:4]}", "start_time": "09:00", "end_time": "17:00"}
    body.update(extra)
    resp = client.post(SHIFTS, headers=ctx.hr_headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _rotation(client, ctx, pattern: list, name: str | None = None) -> dict:
    resp = client.post(
        ROT,
        headers=ctx.hr_headers,
        json={"name": name or f"R {uuid.uuid4().hex[:5]}", "pattern": pattern},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _assign(client, ctx, rotation_id: str, anchor: date = ANCHOR, **target) -> dict:
    resp = client.post(
        ASSIGN,
        headers=ctx.hr_headers,
        json={"rotation_id": rotation_id, "anchor_date": anchor.isoformat(), **target},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _roster(client, headers, start: date, end: date) -> dict[str, list[dict]]:
    resp = client.get(
        ROSTER, headers=headers, params={"from": start.isoformat(), "to": end.isoformat()}
    )
    assert resp.status_code == 200, resp.text
    return {r["employee_id"]: r["days"] for r in resp.json()["rows"]}


def test_T1_rotations_are_checked(client, company_a, company_b):
    morning = _shift(client, company_a, "Morning")
    other_company_shift = _shift(client, company_b, "Elsewhere")
    h = company_a.hr_headers
    for bad in ([other_company_shift], [None, None], []):
        resp = client.post(
            ROT, headers=h, json={"name": f"B {uuid.uuid4().hex[:4]}", "pattern": bad}
        )
        assert resp.status_code == 422, (bad, resp.text)
    made = _rotation(client, company_a, [morning, morning, None], name="Two on one off")
    assert made["pattern"] == [morning, morning, None]
    dup = client.post(ROT, headers=h, json={"name": "TWO ON ONE OFF", "pattern": [morning]})
    assert dup.status_code == 409
    for other in (company_a.manager_headers, company_a.employee_headers):
        resp = client.post(ROT, headers=other, json={"name": "Nope", "pattern": [morning]})
        assert resp.status_code == 403


def test_T2_resolver_precedence(client, db: Session, company_a):
    morning = _shift(client, company_a, "Morning")
    night = _shift(client, company_a, "Night")
    dept = client.post(
        "/api/v1/departments",
        headers=company_a.hr_headers,
        json={"name": f"D {uuid.uuid4().hex[:4]}"},
    ).json()["id"]
    alice = _create_employee(client, company_a.hr_headers)["id"]
    bob = _create_employee(client, company_a.hr_headers, department_id=dept)["id"]
    carol = _create_employee(client, company_a.hr_headers)["id"]

    rot = _rotation(client, company_a, [morning, morning, None])
    _assign(client, company_a, rot["id"], employee_id=alice)
    _assign(client, company_a, _rotation(client, company_a, [night])["id"], department_id=dept)
    # Carol has a rotation and a direct assignment: the direct one wins.
    _assign(client, company_a, rot["id"], employee_id=carol)
    direct = client.post(
        f"{SHIFTS}/{night}/assign",
        headers=company_a.hr_headers,
        json={"employee_id": carol, "effective_from": ANCHOR.isoformat()},
    )
    assert direct.status_code == 201, direct.text
    # Alice's fourth day (a morning) becomes a day off by override.
    resp = client.put(
        OVERRIDE,
        headers=company_a.hr_headers,
        json={
            "employee_id": alice,
            "date": (ANCHOR + timedelta(days=3)).isoformat(),
            "shift_id": None,
        },
    )
    assert resp.status_code == 200, resp.text

    rows = _roster(client, company_a.hr_headers, ANCHOR, ANCHOR + timedelta(days=5))
    a = [(d["shift_id"], d["source"], d["day_off"]) for d in rows[alice]]
    assert a == [
        (morning, "rotation", False),
        (morning, "rotation", False),
        (None, "rotation", True),
        (None, "override", True),
        (morning, "rotation", False),
        (None, "rotation", True),
    ]
    assert {d["shift_id"] for d in rows[bob]} == {night}
    assert {(d["shift_id"], d["source"]) for d in rows[carol]} == {(night, "direct")}


def test_T3_roster_scope_and_range(client, db: Session, company_a):
    manager = _create_employee(client, company_a.hr_headers)
    mh, _ = _link_user_to_employee(db, company_a.company_id, manager["id"], UserRole.manager)
    report = _create_employee(client, company_a.hr_headers, reporting_manager_id=manager["id"])
    stranger = _create_employee(client, company_a.hr_headers)
    sh, _ = _link_user_to_employee(db, company_a.company_id, stranger["id"], UserRole.employee)
    end = ANCHOR + timedelta(days=1)
    everyone = _roster(client, company_a.hr_headers, ANCHOR, end)
    assert {manager["id"], report["id"], stranger["id"]} <= set(everyone)
    assert set(_roster(client, mh, ANCHOR, end)) == {manager["id"], report["id"]}
    assert set(_roster(client, sh, ANCHOR, end)) == {stranger["id"]}
    too_long = client.get(
        ROSTER,
        headers=company_a.hr_headers,
        params={"from": ANCHOR.isoformat(), "to": (ANCHOR + timedelta(days=62)).isoformat()},
    )
    assert too_long.status_code == 422


def test_T4_rotation_days_drive_the_work_calendar(client, db: Session, company_a):
    morning = _shift(client, company_a, "Morning")
    emp = _create_employee(client, company_a.hr_headers)["id"]
    monday = ANCHOR  # 2026-03-02 is a Monday
    assert monday.isoweekday() == 1
    # Mon off, then six working days: Saturday and Sunday are working days here.
    rot = _rotation(client, company_a, [None, morning, morning, morning, morning, morning, morning])
    _assign(client, company_a, rot["id"], anchor=monday, employee_id=emp)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    calendar = WorkCalendarResolver(db, company_a.company_id, None)
    employee = type("E", (), {"id": uuid.UUID(emp), "location_id": None, "department_id": None})()
    assert calendar.weight(employee, monday) == 0
    assert calendar.weight(employee, monday + timedelta(days=5)) == 1  # Saturday
    assert calendar.weight(employee, monday + timedelta(days=6)) == 1  # Sunday


def test_T5_shift_pay_line_and_the_run_pays_it(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    night = _shift(client, company_a, "Night", shift_allowance="100.00", night_allowance="50.50")
    rot = _rotation(client, company_a, [night])
    _assign(client, company_a, rot["id"], anchor=date(year, month, 1), employee_id=emp["id"])
    resp = client.post(
        f"{ADJ}/work-out", headers=company_a.hr_headers, json={"year": year, "month": month}
    )
    assert resp.status_code == 200, resp.text
    lines = [r for r in resp.json() if r["auto_source"] == "shift_pay"]
    days = (date(year + (month == 12), month % 12 + 1, 1) - date(year, month, 1)).days
    expected = (Decimal("150.50") * days).quantize(Decimal("0.01"))
    assert len(lines) == 1 and Decimal(str(lines[0]["amount"])) == expected
    run = _post_run(client, company_a.hr_headers, year, month).json()
    item = client.get(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).json()["items"][0]
    earnings = {e["code"]: Decimal(str(e["amount"])) for e in item["earnings_json"]}
    assert earnings["ADJ_SHIFT_PAY"] == expected


def test_T6_no_allowance_no_line(client, db: Session, company_a):
    year, month = _month_back()
    structure = _structure(client, company_a.hr_headers)
    emp = _staff(client, db, company_a, structure)
    _fill(db, company_a, emp["id"], year, month)
    plain = _shift(client, company_a, "Plain")
    _assign(
        client,
        company_a,
        _rotation(client, company_a, [plain])["id"],
        anchor=date(year, month, 1),
        employee_id=emp["id"],
    )
    resp = client.post(
        f"{ADJ}/work-out", headers=company_a.hr_headers, json={"year": year, "month": month}
    )
    assert resp.status_code == 200, resp.text
    assert [r for r in resp.json() if r["auto_source"] == "shift_pay"] == []


def test_T7_other_company_404_delete_guard_and_audit(client, db: Session, company_a, company_b):
    morning = _shift(client, company_a, "Morning")
    emp = _create_employee(client, company_a.hr_headers)["id"]
    rot = _rotation(client, company_a, [morning])
    assignment = _assign(client, company_a, rot["id"], employee_id=emp)
    override = client.put(
        OVERRIDE,
        headers=company_a.hr_headers,
        json={"employee_id": emp, "date": ANCHOR.isoformat(), "shift_id": morning},
    ).json()
    hb = company_b.hr_headers
    assert (
        client.put(
            f"{ROT}/{rot['id']}", headers=hb, json={"name": "X", "pattern": [None]}
        ).status_code
        == 404
    )
    assert client.delete(f"{ROT}/{rot['id']}", headers=hb).status_code == 404
    assert client.delete(f"{ASSIGN}/{assignment['id']}", headers=hb).status_code == 404
    assert client.delete(f"{OVERRIDE}/{override['id']}", headers=hb).status_code == 404
    other_emp = client.put(
        OVERRIDE,
        headers=hb,
        json={"employee_id": emp, "date": ANCHOR.isoformat(), "shift_id": None},
    )
    assert other_emp.status_code == 404
    assert client.delete(f"{ROT}/{rot['id']}", headers=company_a.hr_headers).status_code == 409
    assert (
        client.delete(f"{ASSIGN}/{assignment['id']}", headers=company_a.hr_headers).status_code
        == 204
    )
    assert client.delete(f"{ROT}/{rot['id']}", headers=company_a.hr_headers).status_code == 204
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    actions = set(
        db.scalars(
            select(AuditLog.action).where(
                AuditLog.company_id == company_a.company_id,
                AuditLog.action.like("SHIFT_%"),
            )
        )
    )
    assert {
        "SHIFT_ROTATION_CREATED",
        "SHIFT_ROTATION_ASSIGNED",
        "SHIFT_OVERRIDE_SET",
        "SHIFT_ROTATION_UNASSIGNED",
        "SHIFT_ROTATION_DELETED",
    } <= actions
