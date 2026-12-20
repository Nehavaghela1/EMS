"""Projects Pass 3 routes: Client Portal (N5-N7, D10)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_tenant_db, require_permission
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.projects.client_portal_schemas import (
    ClientMilestoneOut,
    ClientProjectAccessRequest,
    ClientProjectOut,
    ClientTaskOut,
    ClientUserCreateRequest,
    ClientUserResponse,
)
from app.modules.projects.client_portal_service import ClientPortalService

client_portal_router = APIRouter()


@client_portal_router.post("/client-users", response_model=ClientUserResponse)
async def create_client_user(
    body: ClientUserCreateRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
):
    svc = ClientPortalService(db)
    return await svc.create_client_user(current_user.company_id, body)


@client_portal_router.post(
    "/client-users/{client_user_id}/deactivate", response_model=ClientUserResponse
)
async def deactivate_client_user(
    client_user_id: UUID,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
):
    svc = ClientPortalService(db)
    return await svc.deactivate_client_user(current_user.company_id, client_user_id)


@client_portal_router.post("/client-users/{client_user_id}/projects")
async def grant_client_project_access(
    client_user_id: UUID,
    body: ClientProjectAccessRequest,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
):
    svc = ClientPortalService(db)
    return await svc.grant_project_access(current_user.company_id, client_user_id, body)


@client_portal_router.get("/portal/projects", response_model=list[ClientProjectOut])
async def list_portal_projects(
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.own)
    ),
):
    svc = ClientPortalService(db)
    return await svc.list_client_projects(current_user.company_id, current_user.id)


@client_portal_router.get(
    "/portal/projects/{project_id}/tasks", response_model=list[ClientTaskOut]
)
async def list_portal_tasks(
    project_id: UUID,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.own)
    ),
):
    svc = ClientPortalService(db)
    return await svc.list_client_tasks(current_user.company_id, current_user.id, project_id)


@client_portal_router.get(
    "/portal/projects/{project_id}/milestones", response_model=list[ClientMilestoneOut]
)
async def list_portal_milestones(
    project_id: UUID,
    db: AsyncSession = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.own)
    ),
):
    svc = ClientPortalService(db)
    return await svc.list_client_milestones(current_user.company_id, current_user.id, project_id)
