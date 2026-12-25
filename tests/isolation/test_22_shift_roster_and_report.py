"""Package 22: RLS and route isolation for the roster changes table, the four shift views
and the attendance report.

Table: shift_roster_changes. Company B cannot read company A's row nor write a row tagged
with company A. Through the routes, company B gets a 404 (never a 403) on company A's
shift, roster change, swap, report row and day detail, and never sees them in a list.
"""

import uuid
from datetime import time, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.time_leave.models import Shift, ShiftRosterChange
from tests.conftest import TenantContext

SHIFTS = "/api/v1/shifts"
ROSTER = f"{SHIFTS}/roster"
REPORT = "/api/v1/attendance/report"


class _Seed:
    """Company A's two employees, a shift, a draft assignment and a pending swap."""

    def __init__(self, db: Session, tenant: TenantContext):
        bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
        self.company_id = tenant.company_id
        self.day = utcnow().date() + timedelta(days=30)
        people = [
            Employee(
                company_id=tenant.company_id,
                first_name=f"Iso{n}",
                email=f"{uuid.uuid4().hex[:8]}@example.com",
                employee_code=f"ISO-{uuid.uuid4().hex[:6]}",
                hire_date=utcnow().date() - timedelta(days=400),
            )
            for n in range(2)
        ]
        db.add_all(people)
        shift = Shift(
            company_id=tenant.company_id, name="Iso night", start_time=time(22), end_time=time(6)
        )
        db.add(shift)
        db.flush()
        self.employee_ids = [p.id for p in people]
        self.shift_id = shift.id
        draft = self.change(self.employee_ids[0], kind="assign", status="draft")
        swap_id = uuid.uuid4()
        swap = self.change(self.employee_ids[1], kind="swap", status="pending", swap_id=swap_id)
        db.add_all([draft, swap])
        db.commit()
        self.draft_id = draft.id
        self.swap_change_id = swap.id

    def change(self, employee_id, *, kind: str, status: str, swap_id=None) -> ShiftRosterChange:
        return ShiftRosterChange(
            company_id=self.company_id,
            employee_id=employee_id,
            date=self.day,
            shift_id=self.shift_id,
            kind=kind,
            swap_id=swap_id,
            status=status,
        )


def test_a_tenant_cannot_read_another_tenants_roster_change(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    seed = _Seed(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    found = db.query(ShiftRosterChange).filter(
        ShiftRosterChange.id.in_([seed.draft_id, seed.swap_change_id])
    )
    assert found.all() == []


def test_a_tenant_cannot_write_another_tenants_roster_change(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    seed = _Seed(db, company_a)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(seed.change(seed.employee_ids[0], kind="assign", status="draft"))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()


def test_another_tenants_shift_roster_and_swap_return_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    seed = _Seed(db, company_a)
    hb = company_b.hr_headers
    day = seed.day.isoformat()
    # The shift itself.
    assert (
        client.put(f"{SHIFTS}/{seed.shift_id}", headers=hb, json={"name": "X"}).status_code == 404
    )
    assert client.delete(f"{SHIFTS}/{seed.shift_id}", headers=hb).status_code == 404
    # A roster change for A's employee, A's draft and A's pending swap.
    change = client.post(
        f"{ROSTER}/changes",
        headers=hb,
        json={
            "kind": "assign",
            "employee_id": str(seed.employee_ids[0]),
            "date": day,
            "shift_id": None,
        },
    )
    assert change.status_code == 404
    swap = client.post(
        f"{ROSTER}/changes",
        headers=hb,
        json={
            "kind": "swap",
            "employee_id": str(seed.employee_ids[0]),
            "date": day,
            "other_employee_id": str(seed.employee_ids[1]),
        },
    )
    assert swap.status_code == 404
    assert client.delete(f"{ROSTER}/changes/{seed.draft_id}", headers=hb).status_code == 404
    decide = client.post(
        f"{ROSTER}/changes/{seed.swap_change_id}/decide", headers=hb, json={"approve": True}
    )
    assert decide.status_code == 404
    # B's roster, filtered by A's shift, shows none of A's people; B's publish leaves A alone.
    seen = client.get(
        ROSTER, headers=hb, params={"from": day, "to": day, "shift_id": str(seed.shift_id)}
    )
    assert seen.status_code == 200, seen.text
    assert {r["employee_id"] for r in seen.json()["rows"]}.isdisjoint(map(str, seed.employee_ids))
    published = client.post(f"{ROSTER}/publish", headers=hb, json={"from": day, "to": day})
    assert published.status_code == 200, published.text
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    statuses = {
        c.id: c.status
        for c in db.query(ShiftRosterChange).filter(
            ShiftRosterChange.id.in_([seed.draft_id, seed.swap_change_id])
        )
    }
    assert statuses == {seed.draft_id: "draft", seed.swap_change_id: "pending"}


def test_another_tenants_report_row_and_day_return_404(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    seed = _Seed(db, company_a)
    hb = company_b.hr_headers
    today = utcnow().date()
    params = {"year": today.year, "month": today.month, "limit": 200}
    report = client.get(REPORT, headers=hb, params=params)
    assert report.status_code == 200, report.text
    assert {r["employee_id"] for r in report.json()["rows"]}.isdisjoint(map(str, seed.employee_ids))
    by_shift = client.get(REPORT, headers=hb, params={**params, "shift_id": str(seed.shift_id)})
    assert by_shift.json()["total"] == 0
    day = client.get(
        f"{REPORT}/day",
        headers=hb,
        params={"employee_id": str(seed.employee_ids[0]), "date": today.isoformat()},
    )
    assert day.status_code == 404
    export = client.get(f"{REPORT}/export", headers=hb, params=params)
    assert export.status_code == 200
    assert str(seed.employee_ids[0]) not in export.text and "Iso0" not in export.text
