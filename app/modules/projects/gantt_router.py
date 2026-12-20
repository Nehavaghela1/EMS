"""Projects Pass 4 routes: Gantt chart, dependencies, baselines, workflow rules (N29-N33, N47)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_tenant_db, require_permission
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.projects.gantt_schemas import (
    BaselineCreateRequest,
    BaselineResponse,
    DependencyCreateRequest,
    DependencyResponse,
    GanttChartResponse,
    WorkflowRuleCreateRequest,
    WorkflowRuleResponse,
)
from app.modules.projects.gantt_service import GanttService

gantt_router = APIRouter()


@gantt_router.get("/{project_id}/gantt", response_model=GanttChartResponse)
async def get_gantt_chart(
    project_id: UUID,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
):
    svc = GanttService(db)
    return await svc.get_gantt_chart(current_user.company_id, project_id)


@gantt_router.post("/{project_id}/dependencies", response_model=DependencyResponse)
async def create_dependency(
    project_id: UUID,
    body: DependencyCreateRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.company)
    ),
):
    svc = GanttService(db)
    return await svc.create_dependency(current_user.company_id, project_id, body)


@gantt_router.post("/{project_id}/baselines", response_model=BaselineResponse)
async def create_baseline(
    project_id: UUID,
    body: BaselineCreateRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.company)
    ),
):
    svc = GanttService(db)
    return await svc.create_baseline(current_user.company_id, project_id, current_user.id, body)


@gantt_router.get("/{project_id}/baselines", response_model=list[BaselineResponse])
async def list_baselines(
    project_id: UUID,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
):
    svc = GanttService(db)
    return await svc.list_baselines(current_user.company_id, project_id)


@gantt_router.post("/workflow-rules", response_model=WorkflowRuleResponse)
async def create_workflow_rule(
    body: WorkflowRuleCreateRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
):
    svc = GanttService(db)
    return await svc.create_workflow_rule(current_user.company_id, body)


@gantt_router.get("/workflow-rules", response_model=list[WorkflowRuleResponse])
async def list_workflow_rules(
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
):
    svc = GanttService(db)
    return await svc.list_workflow_rules(current_user.company_id)
