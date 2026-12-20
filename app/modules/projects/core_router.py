"""Projects Pass 1 core routes: task lists, subtasks, statuses, layouts, dashboard."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.projects.core_service import (
    ProjectsCoreService,
    get_box9_settings,
    update_box9_settings,
)

core_router = APIRouter()


class TaskListCreateIn(BaseModel):
    name: str
    description: str | None = None
    position: int = 0
    is_external: bool = False


class SubtaskCreateIn(BaseModel):
    parent_id: UUID | None = None
    task_list_id: UUID | None = None
    title: str
    start_date: date | None = None
    due_date: date | None = None
    completion_pct: int = 0
    is_external: bool = False
    priority: str = "medium"
    status: str = "todo"
    recurrence_rule: str | None = None


class StatusCreateIn(BaseModel):
    name: str
    color: str = "#64748b"
    position: int = 0
    is_closed: bool = False


class StatusTransitionIn(BaseModel):
    to_status: str


class LayoutCreateIn(BaseModel):
    name: str
    description: str | None = None
    fields_json: list[dict[str, Any]] = []


class TemplateCreateIn(BaseModel):
    name: str
    description: str | None = None
    default_visibility: str = "public"
    is_strict: bool = False
    layout_id: UUID | None = None
    task_lists_json: list[dict[str, Any]] = []


@core_router.get("/settings")
def get_project_settings(
    _db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
) -> dict[str, Any]:
    return get_box9_settings(current_user.company_id)


@core_router.put("/settings")
def put_project_settings(
    payload: dict[str, Any],
    _db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
) -> dict[str, Any]:
    return update_box9_settings(current_user.company_id, payload)


@core_router.get("/statuses")
def list_project_statuses(
    include_retired: bool = Query(False),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.view, PermissionScope.company)
    ),
) -> list[dict[str, Any]]:
    items = ProjectsCoreService(db).list_statuses(
        current_user.company_id, include_retired=include_retired
    )
    return [
        {
            "id": str(s.id),
            "name": s.name,
            "color": s.color,
            "position": s.position,
            "is_default": s.is_default,
            "is_retired": s.is_retired,
            "is_closed": s.is_closed,
        }
        for s in items
    ]


@core_router.post("/statuses", status_code=201)
def create_project_status(
    body: StatusCreateIn,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
) -> dict[str, Any]:
    s = ProjectsCoreService(db).create_status(
        current_user.company_id,
        name=body.name,
        color=body.color,
        position=body.position,
        is_closed=body.is_closed,
    )
    return {"id": str(s.id), "name": s.name, "color": s.color, "position": s.position}


@core_router.delete("/statuses/{status_id}", status_code=204)
def delete_project_status(
    status_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
) -> None:
    ProjectsCoreService(db).delete_status(current_user.company_id, status_id)


@core_router.get("/layouts")
def list_project_layouts(
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
) -> list[dict[str, Any]]:
    items = ProjectsCoreService(db).list_layouts(current_user.company_id)
    return [
        {
            "id": str(layout.id),
            "name": layout.name,
            "description": layout.description,
            "fields_json": layout.fields_json,
        }
        for layout in items
    ]


@core_router.post("/layouts", status_code=201)
def create_project_layout(
    body: LayoutCreateIn,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
) -> dict[str, Any]:
    layout = ProjectsCoreService(db).create_layout(
        current_user.company_id,
        name=body.name,
        description=body.description,
        fields_json=body.fields_json,
    )
    return {"id": str(layout.id), "name": layout.name, "fields_json": layout.fields_json}


@core_router.get("/layouts/{layout_id}")
def get_project_layout(
    layout_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
) -> dict[str, Any]:
    layout = ProjectsCoreService(db).get_layout(current_user.company_id, layout_id)
    return {
        "id": str(layout.id),
        "name": layout.name,
        "description": layout.description,
        "fields_json": layout.fields_json,
    }


@core_router.get("/templates")
def list_project_templates(
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
) -> list[dict[str, Any]]:
    items = ProjectsCoreService(db).list_templates(current_user.company_id)
    return [
        {
            "id": str(t.id),
            "name": t.name,
            "description": t.description,
            "default_visibility": t.default_visibility,
            "is_strict": t.is_strict,
            "layout_id": str(t.layout_id) if t.layout_id else None,
            "task_lists_json": t.task_lists_json,
        }
        for t in items
    ]


@core_router.post("/templates", status_code=201)
def create_project_template(
    body: TemplateCreateIn,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.configure, PermissionScope.company)
    ),
) -> dict[str, Any]:
    t = ProjectsCoreService(db).create_template(
        current_user.company_id,
        name=body.name,
        description=body.description,
        default_visibility=body.default_visibility,
        is_strict=body.is_strict,
        layout_id=body.layout_id,
        task_lists_json=body.task_lists_json,
    )
    return {"id": str(t.id), "name": t.name}


@core_router.get("/{project_id}/task-lists")
def list_task_lists(
    project_id: UUID,
    include_external: bool = Query(True),
    external_only: bool = Query(False),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.view, PermissionScope.company)
    ),
) -> list[dict[str, Any]]:
    items = ProjectsCoreService(db).list_task_lists(
        current_user.company_id,
        project_id,
        include_external=include_external,
        external_only=external_only,
    )
    return [
        {
            "id": str(tl.id),
            "project_id": str(tl.project_id),
            "name": tl.name,
            "description": tl.description,
            "position": tl.position,
            "is_external": tl.is_external,
        }
        for tl in items
    ]


@core_router.post("/{project_id}/task-lists", status_code=201)
def create_task_list(
    project_id: UUID,
    body: TaskListCreateIn,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.operate, PermissionScope.company)
    ),
) -> dict[str, Any]:
    tl = ProjectsCoreService(db).create_task_list(
        current_user.company_id,
        project_id,
        name=body.name,
        description=body.description,
        position=body.position,
        is_external=body.is_external,
    )
    return {"id": str(tl.id), "name": tl.name, "is_external": tl.is_external}


@core_router.delete("/task-lists/{task_list_id}", status_code=204)
def delete_task_list(
    task_list_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.operate, PermissionScope.company)
    ),
) -> None:
    ProjectsCoreService(db).delete_task_list(current_user.company_id, task_list_id)


@core_router.post("/{project_id}/tasks/subtask", status_code=201)
def create_subtask(
    project_id: UUID,
    body: SubtaskCreateIn,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.operate, PermissionScope.company)
    ),
) -> dict[str, Any]:
    t = ProjectsCoreService(db).create_subtask(
        current_user.company_id,
        project_id,
        body.parent_id,
        title=body.title,
        task_list_id=body.task_list_id,
        start_date=body.start_date,
        due_date=body.due_date,
        completion_pct=body.completion_pct,
        is_external=body.is_external,
        priority=body.priority,
        status=body.status,
        recurrence_rule=body.recurrence_rule,
    )
    return {
        "id": str(t.id),
        "title": t.title,
        "parent_id": str(t.parent_id) if t.parent_id else None,
        "completion_pct": t.completion_pct,
        "is_external": t.is_external,
    }


@core_router.post("/tasks/{task_id}/transition")
def transition_task_status(
    task_id: UUID,
    body: StatusTransitionIn,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.operate, PermissionScope.company)
    ),
) -> dict[str, Any]:
    t = ProjectsCoreService(db).transition_task_status(
        current_user.company_id, task_id, body.to_status
    )
    return {"id": str(t.id), "status": t.status, "completion_pct": t.completion_pct}


@core_router.delete("/tasks/{task_id}/hierarchy")
def delete_task_with_hierarchy(
    task_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.operate, PermissionScope.company)
    ),
) -> dict[str, int]:
    return ProjectsCoreService(db).delete_task_with_behavior(current_user.company_id, task_id)


@core_router.get("/tasks/{task_id}/timeline")
def get_task_timeline(
    task_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.tasks", PermissionLevel.view, PermissionScope.company)
    ),
) -> list[dict[str, Any]]:
    return ProjectsCoreService(db).get_task_timeline(current_user.company_id, task_id)


@core_router.get("/{project_id}/dashboard-summary")
def get_project_dashboard_summary(
    project_id: UUID,
    include_external: bool = Query(True),
    external_only: bool = Query(False),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.view, PermissionScope.company)
    ),
) -> dict[str, Any]:
    return ProjectsCoreService(db).get_project_dashboard(
        current_user.company_id,
        project_id,
        include_external=include_external,
        external_only=external_only,
    )
