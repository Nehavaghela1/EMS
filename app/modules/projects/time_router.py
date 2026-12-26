"""Projects Pass 2 routes: global timer, weekly bulk entry, utilization, plan vs actual, issues.

Package 25, phase 2: sync, like every other route (they awaited a session that was never
async, and every one answered 500). The timer and the grid are the same act as logging
time, so they need ``projects.time_entries`` (operate, own), as ``POST /time-entries`` does.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.projects.time_schemas import (
    IssueCreateRequest,
    IssueResponse,
    PlanVsActualResponse,
    RebalanceTaskRequest,
    RunningTimerResponse,
    TimerPauseRequest,
    TimerStartRequest,
    TimerStopResponse,
    UtilizationResponse,
    WeeklyGridCopyRequest,
    WeeklyGridResponse,
    WeeklyGridSaveRequest,
)
from app.modules.projects.time_service import ProjectTimeService

time_router = APIRouter()

_OWN_VIEW = require_permission("projects.time_entries", PermissionLevel.view, PermissionScope.own)
_OWN_OP = require_permission("projects.time_entries", PermissionLevel.operate, PermissionScope.own)
_CO_VIEW = require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
_CO_OP = require_permission("projects.projects", PermissionLevel.operate, PermissionScope.company)


@time_router.get("/time/timer", response_model=RunningTimerResponse | None)
def get_running_timer(user: User = Depends(_OWN_VIEW), db: Session = Depends(get_tenant_db)):
    return ProjectTimeService(db).get_running_timer(user)


@time_router.post("/time/timer/start", response_model=RunningTimerResponse)
def start_timer(
    body: TimerStartRequest, user: User = Depends(_OWN_OP), db: Session = Depends(get_tenant_db)
):
    return ProjectTimeService(db).start_timer(user, body.task_id)


@time_router.post("/time/timer/pause", response_model=RunningTimerResponse)
def pause_timer(
    body: TimerPauseRequest, user: User = Depends(_OWN_OP), db: Session = Depends(get_tenant_db)
):
    return ProjectTimeService(db).pause_timer(user, body.pause_note)


@time_router.post("/time/timer/resume", response_model=RunningTimerResponse)
def resume_timer(user: User = Depends(_OWN_OP), db: Session = Depends(get_tenant_db)):
    return ProjectTimeService(db).resume_timer(user)


@time_router.post("/time/timer/stop", response_model=TimerStopResponse)
def stop_timer(user: User = Depends(_OWN_OP), db: Session = Depends(get_tenant_db)):
    return ProjectTimeService(db).stop_timer(user)


@time_router.get("/time/weekly-grid", response_model=WeeklyGridResponse)
def get_weekly_grid(
    week_start: date = Query(...),
    user: User = Depends(_OWN_VIEW),
    db: Session = Depends(get_tenant_db),
):
    return ProjectTimeService(db).get_weekly_grid(user, week_start)


@time_router.post("/time/weekly-grid", response_model=WeeklyGridResponse)
def save_weekly_grid(
    body: WeeklyGridSaveRequest, user: User = Depends(_OWN_OP), db: Session = Depends(get_tenant_db)
):
    return ProjectTimeService(db).save_weekly_grid(user, body.week_start, body.cells)


@time_router.post("/time/weekly-grid/copy-previous")
def copy_previous_week(
    body: WeeklyGridCopyRequest, user: User = Depends(_OWN_OP), db: Session = Depends(get_tenant_db)
):
    return ProjectTimeService(db).copy_previous_week(user, body.target_week_start)


@time_router.get("/time/utilization", response_model=UtilizationResponse)
def get_utilization(
    start_date: date = Query(...),
    end_date: date = Query(...),
    user: User = Depends(_CO_VIEW),
    db: Session = Depends(get_tenant_db),
):
    return ProjectTimeService(db).get_utilization(user.company_id, start_date, end_date)


@time_router.post("/time/utilization/rebalance", response_model=UtilizationResponse)
def rebalance_task(
    body: RebalanceTaskRequest, user: User = Depends(_CO_OP), db: Session = Depends(get_tenant_db)
):
    return ProjectTimeService(db).rebalance_task(
        user, body.task_id, body.target_employee_id, body.start_date, body.end_date
    )


@time_router.get("/time/plan-vs-actual", response_model=PlanVsActualResponse)
def get_plan_vs_actual(
    project_id: UUID | None = Query(default=None),
    user: User = Depends(_CO_VIEW),
    db: Session = Depends(get_tenant_db),
):
    return ProjectTimeService(db).get_plan_vs_actual(user.company_id, project_id)


@time_router.get("/issues", response_model=list[IssueResponse])
def list_issues(
    project_id: UUID | None = Query(default=None),
    user: User = Depends(_CO_VIEW),
    db: Session = Depends(get_tenant_db),
):
    return ProjectTimeService(db).list_issues(user.company_id, project_id)


@time_router.post("/issues", response_model=IssueResponse)
def create_issue(
    body: IssueCreateRequest, user: User = Depends(_CO_OP), db: Session = Depends(get_tenant_db)
):
    return ProjectTimeService(db).create_issue(user, body)
