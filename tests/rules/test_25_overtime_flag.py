# ruff: noqa: F811
"""Package 25 phase 1, finding 8: project time is marked as overtime by its approver.

O1  The approver (reporting manager or HR) approves an entry as overtime; payroll's
    approved overtime hours for the month now include it, so the run pays it.
O2  Approved without the flag, it stays regular time and payroll pays no overtime for it.
O3  Someone who may not approve the entry cannot mark it (403) and nothing changes.
O4  The flag goes with an approval only: a rejection that asks for overtime is 422.
O5  The overtime choice is audited with the approval.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.payroll.repository import OvertimePolicyRepository
from app.modules.platform.models import AuditLog
from app.modules.projects.models import TimeEntry
from tests.date_helpers import default_company_today
from tests.rules.test_7_5_7_7_time_and_costs import (  # noqa: F401
    _auth_headers,
    _create_project_with_members,
    p3_setup,
)

ENTRIES = "/api/v1/projects/time-entries"


def _entry(client, p3) -> tuple[str, date]:  # type: ignore[no-untyped-def]
    proj_id, task_id = _create_project_with_members(client, p3)
    day = default_company_today() - timedelta(days=3)
    r = client.post(
        ENTRIES,
        json={
            "project_id": proj_id,
            "task_id": task_id,
            "date": day.isoformat(),
            "hours": "4.00",
            "description": "Late release",
        },
        headers=_auth_headers(p3["emp1_u"]),
    )
    assert r.status_code == 201, r.text
    return r.json()["id"], day


def _approve(client, entry_id: str, who, **params):  # type: ignore[no-untyped-def]
    q = "&".join(f"{k}={v}" for k, v in {"status_action": "approved", **params}.items())
    return client.post(f"{ENTRIES}/{entry_id}/approve?{q}", headers=_auth_headers(who))


def _ot_hours(db: Session, p3, day: date) -> Decimal:  # type: ignore[no-untyped-def]
    cid = p3["emp1_u"].company_id
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    hours = OvertimePolicyRepository(db).overtime_hours(cid, day, day)
    return hours.get(p3["emp1_e"].id, Decimal("0"))


def test_O1_manager_approves_as_overtime_and_payroll_counts_it(client, db: Session, p3_setup):
    entry_id, day = _entry(client, p3_setup)
    assert _ot_hours(db, p3_setup, day) == Decimal("0")
    r = _approve(client, entry_id, p3_setup["pm_u"], overtime="true")
    assert r.status_code == 200, r.text
    assert r.json()["is_overtime"] is True
    assert _ot_hours(db, p3_setup, day) == Decimal("4.00")


def test_O1b_hr_approves_as_overtime(client, db: Session, p3_setup):
    entry_id, day = _entry(client, p3_setup)
    assert _approve(client, entry_id, p3_setup["hr_u"], overtime="true").status_code == 200
    assert _ot_hours(db, p3_setup, day) == Decimal("4.00")


def test_O2_plain_approval_is_regular_time(client, db: Session, p3_setup):
    entry_id, day = _entry(client, p3_setup)
    r = _approve(client, entry_id, p3_setup["pm_u"])
    assert r.status_code == 200, r.text
    assert r.json()["is_overtime"] is False
    assert _ot_hours(db, p3_setup, day) == Decimal("0")


def test_O3_outsider_cannot_mark_overtime(client, db: Session, p3_setup):
    entry_id, day = _entry(client, p3_setup)
    for who in (p3_setup["other_mgr_u"], p3_setup["emp1_u"]):
        assert _approve(client, entry_id, who, overtime="true").status_code == 403
    cid = p3_setup["emp1_u"].company_id
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    db.expire_all()
    assert db.get(TimeEntry, uuid.UUID(entry_id)).is_overtime is False


def test_O4_rejection_cannot_carry_overtime(client, p3_setup):
    entry_id, _ = _entry(client, p3_setup)
    r = _approve(
        client,
        entry_id,
        p3_setup["pm_u"],
        status_action="rejected",
        rejection_reason="x",
        overtime="true",
    )
    assert r.status_code == 422, r.text


def test_O5_overtime_choice_is_audited(client, db: Session, p3_setup):
    entry_id, _ = _entry(client, p3_setup)
    assert _approve(client, entry_id, p3_setup["pm_u"], overtime="true").status_code == 200
    cid = p3_setup["emp1_u"].company_id
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    rows = db.scalars(select(AuditLog).where(AuditLog.entity_id == uuid.UUID(entry_id))).all()
    assert any((r.details or {}).get("is_overtime") is True for r in rows), [
        (r.action, r.details) for r in rows
    ]


def test_O6_manager_cannot_flag_overtime_outside_the_approval(client, db: Session, p3_setup):
    """A manager edits no entry into overtime and logs none of their own as overtime: the
    approval is the only place a manager decides it."""
    entry_id, _ = _entry(client, p3_setup)
    pm = _auth_headers(p3_setup["pm_u"])
    r = client.put(f"{ENTRIES}/{entry_id}", json={"is_overtime": True}, headers=pm)
    assert r.status_code == 403, r.text
    proj_id, _ = _create_project_with_members(client, p3_setup)
    r = client.post(
        ENTRIES,
        json={
            "project_id": proj_id,
            "date": (default_company_today() - timedelta(days=2)).isoformat(),
            "hours": "2.00",
            "description": "Own late work",
            "is_overtime": True,
        },
        headers=pm,
    )
    assert r.status_code == 403, r.text


def test_O7_hr_may_mark_an_entry_as_overtime_by_editing(client, p3_setup):
    entry_id, _ = _entry(client, p3_setup)
    r = client.put(
        f"{ENTRIES}/{entry_id}", json={"is_overtime": True}, headers=_auth_headers(p3_setup["hr_u"])
    )
    assert r.status_code == 200, r.text
    assert r.json()["is_overtime"] is True
