"""Projects Pass 2 routes: global timer, weekly bulk entry, utilization, plan vs actual, issues."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_tenant_db, require_permission
from app.core.exceptions import NotFoundError
from app.modules.hr.models import Employee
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


async def _resolve_employee_id(db: AsyncSession, company_id: UUID, user_id: UUID) -> UUID:
    res = await db.execute(
        select(Employee.id).where(
            and_(
                Employee.company_id == company_id,
                Employee.user_id == user_id,
                Employee.deleted_at.is_(None),
            )
        )
    )
    emp_id = res.scalar_one_or_none()
    if not emp_id:
        raise NotFoundError("Employee profile not found for current user")
    return emp_id


# ---------------------------------------------------------------------------
# Global Timer (N45a, N45b, N45c)
# ---------------------------------------------------------------------------


@time_router.get("/time/timer", response_model=RunningTimerResponse | None)
async def get_running_timer(
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.own)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.get_running_timer(current_user.company_id, current_user.id)


@time_router.post("/time/timer/start", response_model=RunningTimerResponse)
async def start_timer(
    body: TimerStartRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.own)
    ),
):
    emp_id = await _resolve_employee_id(db, current_user.company_id, current_user.id)
    svc = ProjectTimeService(db)
    return await svc.start_timer(current_user.company_id, current_user.id, emp_id, body.task_id)


@time_router.post("/time/timer/pause", response_model=RunningTimerResponse)
async def pause_timer(
    body: TimerPauseRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.own)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.pause_timer(current_user.company_id, current_user.id, body.pause_note)


@time_router.post("/time/timer/resume", response_model=RunningTimerResponse)
async def resume_timer(
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.own)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.resume_timer(current_user.company_id, current_user.id)


@time_router.post("/time/timer/stop", response_model=TimerStopResponse)
async def stop_timer(
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.own)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.stop_timer(current_user.company_id, current_user.id)


# ---------------------------------------------------------------------------
# Weekly Bulk Entry (N40-N42)
# ---------------------------------------------------------------------------


@time_router.get("/time/weekly-grid", response_model=WeeklyGridResponse)
async def get_weekly_grid(
    week_start: date = Query(...),
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.own)
    ),
):
    emp_id = await _resolve_employee_id(db, current_user.company_id, current_user.id)
    svc = ProjectTimeService(db)
    return await svc.get_weekly_grid(current_user.company_id, emp_id, week_start)


@time_router.post("/time/weekly-grid", response_model=WeeklyGridResponse)
async def save_weekly_grid(
    body: WeeklyGridSaveRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.own)
    ),
):
    emp_id = await _resolve_employee_id(db, current_user.company_id, current_user.id)
    svc = ProjectTimeService(db)
    return await svc.save_weekly_grid(
        current_user.company_id, emp_id, body.week_start, body.cells
    )


@time_router.post("/time/weekly-grid/copy-previous")
async def copy_previous_week(
    body: WeeklyGridCopyRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.own)
    ),
):
    emp_id = await _resolve_employee_id(db, current_user.company_id, current_user.id)
    svc = ProjectTimeService(db)
    return await svc.copy_previous_week(current_user.company_id, emp_id, body.target_week_start)


# ---------------------------------------------------------------------------
# Resource Utilization & Plan vs Actual (N46, N48, N49)
# ---------------------------------------------------------------------------


@time_router.get("/time/utilization", response_model=UtilizationResponse)
async def get_utilization(
    start_date: date = Query(...),
    end_date: date = Query(...),
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.get_utilization(current_user.company_id, start_date, end_date)


@time_router.post("/time/utilization/rebalance", response_model=UtilizationResponse)
async def rebalance_task(
    body: RebalanceTaskRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.company)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.rebalance_task(
        current_user.company_id,
        body.task_id,
        body.target_employee_id,
        body.start_date,
        body.end_date,
    )


@time_router.get("/time/plan-vs-actual", response_model=PlanVsActualResponse)
async def get_plan_vs_actual(
    project_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.get_plan_vs_actual(current_user.company_id, project_id)


# ---------------------------------------------------------------------------
# Issues (N47, N50) — Configurable vocabulary over Task
# ---------------------------------------------------------------------------


@time_router.get("/issues", response_model=list[IssueResponse])
async def list_issues(
    project_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.list_issues(current_user.company_id, project_id)


@time_router.post("/issues", response_model=IssueResponse)
async def create_issue(
    body: IssueCreateRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.company)
    ),
):
    svc = ProjectTimeService(db)
    return await svc.create_issue(current_user.company_id, current_user.id, body)
