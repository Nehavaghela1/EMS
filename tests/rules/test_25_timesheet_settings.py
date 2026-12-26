# ruff: noqa: F811
"""Package 25 phase 2, finding 15: the timesheet settings change what happens.

Before: the timer, weekly grid, utilization, plan-vs-actual and issues routes answered 500
(they awaited a sync session), and the eight settings they used were read as the catalogue
default only; the other entry rules were hard-coded. Each test sets a company value and
shows the outcome follows it.

Persona: owner/admin sets them (box Timesheet); employees log time under them.
"""

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.projects.models import RunningTimer, TimeEntry
from app.modules.projects.time_service import ProjectTimeService
from tests.date_helpers import default_company_today
from tests.rules.test_7_5_7_7_time_and_costs import (  # noqa: F401
    _auth_headers,
    _create_project_with_members,
    p3_setup,
)
from tests.settings_helpers import set_company_setting

ENTRIES = "/api/v1/projects/time-entries"
TIME = "/api/v1/projects/time"


def _set(db: Session, p3, **values) -> None:  # type: ignore[no-untyped-def]
    set_company_setting(db, p3["cid_a"], **values)


def _log(client, p3, proj, task, day, hours="2.00", **extra):  # type: ignore[no-untyped-def]
    body = {"project_id": proj, "task_id": task, "date": day.isoformat(), "hours": hours}
    body.setdefault("description", "Work")
    body.update(extra)
    if body["description"] is None:
        del body["description"]
    return client.post(ENTRIES, json=body, headers=_auth_headers(p3["emp1_u"]))


def _monday_last_week():  # type: ignore[no-untyped-def]
    today = default_company_today()
    return today - timedelta(days=today.weekday() + 7)


# --- the manual entry rules ---------------------------------------------------------------


def test_S1_daily_and_weekly_caps_follow_the_company_value(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    monday = _monday_last_week()
    assert _log(client, p3_setup, proj, task, monday, "9.00").status_code == 201  # default 24
    _set(db, p3_setup, timesheet__max_hours_per_day=Decimal("8"))
    r = _log(client, p3_setup, proj, task, monday + timedelta(days=1), "9.00")
    assert r.status_code == 422 and "8" in r.text
    _set(db, p3_setup, timesheet__max_hours_per_week=Decimal("12"))
    r = _log(client, p3_setup, proj, task, monday + timedelta(days=2), "4.00")  # 9 + 4 > 12
    assert r.status_code == 422 and "Weekly" in r.text
    assert _log(client, p3_setup, proj, task, monday + timedelta(days=2), "3.00").status_code == 201


def test_S2_hours_come_in_the_company_step(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    day = default_company_today() - timedelta(days=2)
    _set(db, p3_setup, timesheet__min_granularity_minutes=30)
    r = _log(client, p3_setup, proj, task, day, "1.25")
    assert r.status_code == 422 and "30 minutes" in r.text
    assert _log(client, p3_setup, proj, task, day, "1.50").status_code == 201


def test_S3_billable_by_default_decides_an_unstated_entry(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    day = default_company_today() - timedelta(days=2)
    r = _log(client, p3_setup, proj, task, day)
    assert r.json()["is_billable"] is True
    _set(db, p3_setup, timesheet__billable_by_default=False)
    r = _log(client, p3_setup, proj, task, day - timedelta(days=1))
    assert r.json()["is_billable"] is False
    r = _log(client, p3_setup, proj, task, day - timedelta(days=2), is_billable=True)
    assert r.json()["is_billable"] is True


def test_S4_future_dates_only_when_allowed(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    tomorrow = default_company_today() + timedelta(days=1)
    assert _log(client, p3_setup, proj, task, tomorrow).status_code == 422
    _set(db, p3_setup, timesheet__allow_future_dates=True)
    assert _log(client, p3_setup, proj, task, tomorrow).status_code == 201


def test_S5_lookback_follows_the_company_value(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    old = default_company_today() - timedelta(days=20)
    assert _log(client, p3_setup, proj, task, old).status_code == 201  # default 90
    _set(db, p3_setup, timesheet__edit_lookback_days=10)
    r = _log(client, p3_setup, proj, task, old - timedelta(days=1))
    assert r.status_code == 422 and "10 days" in r.text


def test_S6_description_optional_when_the_company_says_so(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    day = default_company_today() - timedelta(days=2)
    assert _log(client, p3_setup, proj, task, day, description=None).status_code == 422
    _set(db, p3_setup, timesheet__mandatory_description=False)
    r = _log(client, p3_setup, proj, task, day, description=None)
    assert r.status_code == 201 and r.json()["description"] is None


# --- the timer (was 500) ----------------------------------------------------------------------


def test_S7_timer_runs_for_an_employee_and_makes_a_draft_entry(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    hdr = _auth_headers(p3_setup["emp1_u"])
    r = client.post(f"{TIME}/timer/start", json={"task_id": task}, headers=hdr)
    assert r.status_code == 200, r.text
    assert client.get(f"{TIME}/timer", headers=hdr).json()["task_id"] == task
    r = client.post(f"{TIME}/timer/stop", headers=hdr)
    assert r.status_code == 200, r.text
    # Rounded up to the company step (15 minutes by default): 0.25 h.
    assert r.json()["hours"] == "0.25"
    entry = db.get(TimeEntry, uuid.UUID(r.json()["time_entry_id"]))
    assert entry is not None and entry.status == "draft"
    assert client.get(f"{TIME}/timer", headers=hdr).json() is None


def test_S8_second_timer_refused_when_the_company_says_so(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    hdr = _auth_headers(p3_setup["emp1_u"])
    assert (
        client.post(f"{TIME}/timer/start", json={"task_id": task}, headers=hdr).status_code == 200
    )
    _set(db, p3_setup, timesheet__second_start_behavior="refuse")
    r = client.post(f"{TIME}/timer/start", json={"task_id": task}, headers=hdr)
    assert r.status_code == 409


def test_S9_timer_refused_on_a_project_the_person_is_not_on(client, p3_setup):
    _proj, task = _create_project_with_members(client, p3_setup)
    hdr = _auth_headers(p3_setup["non_member_emp_u"])
    r = client.post(f"{TIME}/timer/start", json={"task_id": task}, headers=hdr)
    assert r.status_code == 404
    hdr_b = _auth_headers(p3_setup["b_owner_u"])
    assert (
        client.post(f"{TIME}/timer/start", json={"task_id": task}, headers=hdr_b).status_code == 404
    )


def test_S10_idle_limit_stops_the_timer_at_the_company_value(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    emp = p3_setup["emp1_u"]
    assert (
        client.post(
            f"{TIME}/timer/start", json={"task_id": task}, headers=_auth_headers(emp)
        ).status_code
        == 200
    )
    _set(db, p3_setup, timesheet__timer_idle_limit_minutes=60)
    bind_tenant_to_session(db, company_id=emp.company_id, is_platform_admin=False)
    svc = ProjectTimeService(db)
    # 90 minutes on: past the 60-minute limit, so it stops and logs the limit (1 h).
    assert svc.get_running_timer(emp, now=utcnow() + timedelta(minutes=90)) is None
    entry = db.query(TimeEntry).filter(TimeEntry.employee_id == p3_setup["emp1_e"].id).one()
    assert entry.is_auto_stopped is True and entry.hours == Decimal("1.00")
    assert db.query(RunningTimer).filter(RunningTimer.user_id == emp.id).count() == 0


# --- the weekly grid (was 500) ---------------------------------------------------------------


def test_S11_grid_saves_and_cannot_touch_an_approved_entry(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    hdr = _auth_headers(p3_setup["emp1_u"])
    monday = _monday_last_week()
    cells = [
        {
            "task_id": task,
            "entry_date": (monday + timedelta(days=i)).isoformat(),
            "hours": "2.00",
            "description": "Grid",
        }
        for i in range(2)
    ]
    r = client.post(
        f"{TIME}/weekly-grid", json={"week_start": monday.isoformat(), "cells": cells}, headers=hdr
    )
    assert r.status_code == 200, r.text
    assert r.json()["grand_total"] == "4.00"
    entry = (
        db.query(TimeEntry)
        .filter(TimeEntry.date == monday, TimeEntry.employee_id == p3_setup["emp1_e"].id)
        .one()
    )
    entry.status = "approved"
    db.commit()
    # A new day first, then the approved one changed: refused as a whole, so the new day
    # is not written either (no half-saved week).
    new_day = monday + timedelta(days=3)
    cells = [
        {"task_id": task, "entry_date": new_day.isoformat(), "hours": "1.00", "description": "N"},
        {**cells[0], "hours": "5.00"},
    ]
    r = client.post(
        f"{TIME}/weekly-grid", json={"week_start": monday.isoformat(), "cells": cells}, headers=hdr
    )
    assert r.status_code == 409
    db.refresh(entry)
    assert entry.hours == Decimal("2.00")
    assert db.query(TimeEntry).filter(TimeEntry.date == new_day).count() == 0


def test_S12_grid_checks_the_whole_week_before_writing(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    hdr = _auth_headers(p3_setup["emp1_u"])
    _set(db, p3_setup, timesheet__max_hours_per_week=Decimal("10"))
    monday = _monday_last_week()
    cells = [
        {
            "task_id": task,
            "entry_date": (monday + timedelta(days=i)).isoformat(),
            "hours": "4.00",
            "description": "Grid",
        }
        for i in range(3)
    ]
    r = client.post(
        f"{TIME}/weekly-grid", json={"week_start": monday.isoformat(), "cells": cells}, headers=hdr
    )
    assert r.status_code == 422
    assert db.query(TimeEntry).filter(TimeEntry.employee_id == p3_setup["emp1_e"].id).count() == 0


def test_S13_grid_refuses_a_task_on_someone_elses_project(client, p3_setup):
    _proj, task = _create_project_with_members(client, p3_setup)
    monday = _monday_last_week()
    r = client.post(
        f"{TIME}/weekly-grid",
        json={
            "week_start": monday.isoformat(),
            "cells": [
                {
                    "task_id": task,
                    "entry_date": monday.isoformat(),
                    "hours": "1.00",
                    "description": "x",
                }
            ],
        },
        headers=_auth_headers(p3_setup["non_member_emp_u"]),
    )
    assert r.status_code == 404


# --- utilization, plan vs actual, issues (were 500) -------------------------------------------


def test_S14_utilization_bands_and_capacity_follow_the_company(client, db: Session, p3_setup):
    proj, task = _create_project_with_members(client, p3_setup)
    monday = _monday_last_week()
    _log(client, p3_setup, proj, task, monday, "8.00")
    _set(
        db,
        p3_setup,
        attendance__full_day_hours=Decimal("8"),
        attendance__weekend_days=[5, 6],
        timesheet__utilization_optimal_min_pct=10,
        timesheet__utilization_optimal_max_pct=15,
    )
    params = {
        "start_date": monday.isoformat(),
        "end_date": (monday + timedelta(days=6)).isoformat(),
    }
    r = client.get(f"{TIME}/utilization", params=params, headers=_auth_headers(p3_setup["hr_u"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["optimal_min_pct"], body["optimal_max_pct"]) == (10, 15)
    row = next(x for x in body["rows"] if x["employee_id"] == str(p3_setup["emp1_e"].id))
    # Capacity: the company's full-day hours (8) on its working days (Mon-Fri here).
    assert row["capacity_hours"] == "40.00"
    assert row["utilization_pct"] == "20.00" and row["status"] == "over_allocated"
    hdr = _auth_headers(p3_setup["emp1_u"])
    assert client.get(f"{TIME}/utilization", params=params, headers=hdr).status_code == 403


def test_S15_plan_vs_actual_and_issues_answer(client, p3_setup):
    proj, _task = _create_project_with_members(client, p3_setup)
    hr = _auth_headers(p3_setup["hr_u"])
    r = client.get(f"{TIME}/plan-vs-actual", params={"project_id": proj}, headers=hr)
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/v1/projects/issues",
        json={"project_id": proj, "title": "Bug", "severity": "high"},
        headers=hr,
    )
    assert r.status_code == 200, r.text
    assert any(
        i["title"] == "Bug"
        for i in client.get(
            "/api/v1/projects/issues", params={"project_id": proj}, headers=hr
        ).json()
    )
    hr_b = _auth_headers(p3_setup["b_owner_u"])
    r = client.post(
        "/api/v1/projects/issues",
        json={"project_id": proj, "title": "x", "severity": "low"},
        headers=hr_b,
    )
    assert r.status_code == 404
