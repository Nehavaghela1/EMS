"""Projects Pass 1 core service: hierarchy, N54 isolation, statuses, layouts, templates, dashboard, and Box 9 settings."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.modules.platform.models import AuditLog
from app.modules.projects.models import (
    Project,
    ProjectLayout,
    ProjectMember,
    ProjectStatus,
    ProjectTemplate,
    Task,
    TaskList,
)

DEFAULT_BOX9_SETTINGS: dict[str, Any] = {
    "default_template_id": None,
    "who_can_create_project": "managers",
    "allow_custom_statuses": True,
    "status_transitions": "free",
    "allowed_transitions": {
        "todo": ["in_progress", "cancelled"],
        "in_progress": ["review", "done", "todo", "cancelled"],
        "review": ["done", "in_progress", "cancelled"],
        "done": ["in_progress"],
        "cancelled": ["todo"],
    },
    "priority_levels": ["critical", "high", "medium", "low"],
    "subtask_depth_limit": 3,
    "dependency_rules": "block_circular",
    "parent_delete_behavior": "cascade",
    "recurring_task_max_occurrences": 52,
}

# In-memory per-company Box 9 settings store (persisted via company/settings API in production)
_COMPANY_BOX9_SETTINGS: dict[uuid.UUID, dict[str, Any]] = {}


def get_box9_settings(company_id: uuid.UUID) -> dict[str, Any]:
    return {**DEFAULT_BOX9_SETTINGS, **_COMPANY_BOX9_SETTINGS.get(company_id, {})}


def update_box9_settings(company_id: uuid.UUID, patch: dict[str, Any]) -> dict[str, Any]:
    current = get_box9_settings(company_id)
    for k, v in patch.items():
        if k in DEFAULT_BOX9_SETTINGS and v is not None:
            current[k] = v
    _COMPANY_BOX9_SETTINGS[company_id] = current
    return current


def compute_parent_completion_pct(child_percentages: list[int]) -> int:
    """Rule 13: backend computes parent completion percentage from its children."""
    if not child_percentages:
        return 0
    return round(sum(child_percentages) / len(child_percentages))


def check_subtask_depth(current_depth: int, max_depth: int) -> None:
    """Enforce server-side subtask depth limit; raise ValidationError (422) if exceeded."""
    if current_depth > max_depth:
        raise ValidationError(
            f"Subtask depth {current_depth} exceeds the maximum allowed depth of {max_depth}."
        )


def filter_n54_external(
    items: list[Any], *, include_external: bool = True, external_only: bool = False
) -> list[Any]:
    """N54 security boundary: filter internal vs external items."""
    if external_only:
        return [item for item in items if getattr(item, "is_external", False) is True]
    if not include_external:
        return [item for item in items if getattr(item, "is_external", False) is False]
    return items


def check_status_transition(
    from_status: str,
    to_status: str,
    *,
    mode: str,
    allowed_transitions: dict[str, list[str]],
) -> None:
    """Enforce restricted status transitions when mode == 'restricted'."""
    if from_status == to_status or mode != "restricted":
        return
    allowed = allowed_transitions.get(from_status, [])
    if to_status not in allowed:
        raise ValidationError(
            f"Transition from '{from_status}' to '{to_status}' is not allowed by project settings."
        )


def compute_next_recurrence_date(
    rule: str, current_due: date | None, completed_at: date | None = None
) -> date:
    """Compute next occurrence date for recurring tasks (daily, weekly, monthly)."""
    base = completed_at or current_due or date.today()
    r = rule.lower().strip()
    if r == "daily":
        return base + timedelta(days=1)
    if r == "weekly":
        return base + timedelta(days=7)
    if r == "monthly":
        return base + timedelta(days=30)
    return base + timedelta(days=7)


class ProjectsCoreService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Task Lists ---
    def list_task_lists(
        self,
        company_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        include_external: bool = True,
        external_only: bool = False,
    ) -> list[TaskList]:
        project = (
            self.db.query(Project)
            .filter(Project.id == project_id, Project.company_id == company_id)
            .first()
        )
        if not project:
            raise NotFoundError("Project not found.")
        q = self.db.query(TaskList).filter(
            TaskList.company_id == company_id,
            TaskList.project_id == project_id,
            TaskList.deleted_at.is_(None),
        )
        if external_only:
            q = q.filter(TaskList.is_external.is_(True))
        elif not include_external:
            q = q.filter(TaskList.is_external.is_(False))
        return q.order_by(TaskList.position.asc(), TaskList.created_at.asc()).all()

    def create_task_list(
        self,
        company_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        name: str,
        description: str | None = None,
        position: int = 0,
        is_external: bool = False,
    ) -> TaskList:
        project = (
            self.db.query(Project)
            .filter(Project.id == project_id, Project.company_id == company_id)
            .first()
        )
        if not project:
            raise NotFoundError("Project not found.")
        if not name or not name.strip():
            raise ValidationError("Task list name cannot be blank.")
        tl = TaskList(
            company_id=company_id,
            project_id=project_id,
            name=name.strip(),
            description=description,
            position=position,
            is_external=is_external,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.db.add(tl)
        self.db.commit()
        self.db.refresh(tl)
        return tl

    def delete_task_list(self, company_id: uuid.UUID, task_list_id: uuid.UUID) -> None:
        tl = (
            self.db.query(TaskList)
            .filter(
                TaskList.id == task_list_id,
                TaskList.company_id == company_id,
                TaskList.deleted_at.is_(None),
            )
            .first()
        )
        if not tl:
            raise NotFoundError("Task list not found.")
        self.db.delete(tl)
        self.db.commit()

    # --- Subtasks & Hierarchy ---
    def _get_task_depth(self, company_id: uuid.UUID, parent_id: uuid.UUID | None) -> int:
        depth = 0
        curr_id = parent_id
        visited: set[uuid.UUID] = set()
        while curr_id is not None:
            if curr_id in visited:
                raise ValidationError("Circular parent task reference detected.")
            visited.add(curr_id)
            parent = (
                self.db.query(Task)
                .filter(Task.id == curr_id, Task.company_id == company_id)
                .first()
            )
            if not parent:
                raise NotFoundError("Parent task not found.")
            depth += 1
            curr_id = parent.parent_id
        return depth

    def create_subtask(
        self,
        company_id: uuid.UUID,
        project_id: uuid.UUID,
        parent_id: uuid.UUID | None,
        *,
        title: str,
        task_list_id: uuid.UUID | None = None,
        start_date: date | None = None,
        due_date: date | None = None,
        completion_pct: int = 0,
        is_external: bool = False,
        priority: str = "medium",
        status: str = "todo",
        recurrence_rule: str | None = None,
    ) -> Task:
        project = (
            self.db.query(Project)
            .filter(Project.id == project_id, Project.company_id == company_id)
            .first()
        )
        if not project:
            raise NotFoundError("Project not found.")
        if not title or not title.strip():
            raise ValidationError("Task title cannot be blank.")
        settings = get_box9_settings(company_id)
        if parent_id is not None:
            depth = self._get_task_depth(company_id, parent_id)
            check_subtask_depth(depth + 1, int(settings["subtask_depth_limit"]))
        task = Task(
            company_id=company_id,
            project_id=project_id,
            parent_id=parent_id,
            task_list_id=task_list_id,
            title=title.strip(),
            start_date=start_date,
            due_date=due_date,
            completion_pct=max(0, min(100, completion_pct)),
            is_external=is_external,
            priority=priority,
            status=status,
            recurrence_rule=recurrence_rule,
            recurrence_next_at=(
                compute_next_recurrence_date(recurrence_rule, due_date)
                if recurrence_rule
                else None
            ),
        )
        self.db.add(task)
        self.db.flush()
        if parent_id is not None:
            self._rollup_parent_completion(company_id, parent_id)
        self.db.commit()
        self.db.refresh(task)
        return task

    def _rollup_parent_completion(self, company_id: uuid.UUID, parent_id: uuid.UUID) -> None:
        curr_id: uuid.UUID | None = parent_id
        while curr_id is not None:
            parent = (
                self.db.query(Task)
                .filter(Task.id == curr_id, Task.company_id == company_id)
                .first()
            )
            if not parent:
                break
            children = (
                self.db.query(Task)
                .filter(Task.parent_id == parent.id, Task.company_id == company_id)
                .all()
            )
            if children:
                parent.completion_pct = compute_parent_completion_pct(
                    [c.completion_pct for c in children]
                )
            curr_id = parent.parent_id

    def delete_task_with_behavior(self, company_id: uuid.UUID, task_id: uuid.UUID) -> dict[str, int]:
        task = (
            self.db.query(Task)
            .filter(Task.id == task_id, Task.company_id == company_id)
            .first()
        )
        if not task:
            raise NotFoundError("Task not found.")
        settings = get_box9_settings(company_id)
        behavior = settings.get("parent_delete_behavior", "cascade")
        children = (
            self.db.query(Task)
            .filter(Task.parent_id == task.id, Task.company_id == company_id)
            .all()
        )
        affected = len(children)
        parent_id = task.parent_id
        if behavior == "orphan_to_parent":
            for child in children:
                child.parent_id = parent_id
            self.db.flush()
        self.db.delete(task)
        self.db.flush()
        if parent_id is not None:
            self._rollup_parent_completion(company_id, parent_id)
        self.db.commit()
        return {"deleted": 1, "children_affected": affected}

    # --- Custom Statuses ---
    def list_statuses(self, company_id: uuid.UUID, *, include_retired: bool = False) -> list[ProjectStatus]:
        q = self.db.query(ProjectStatus).filter(
            ProjectStatus.company_id == company_id,
            ProjectStatus.deleted_at.is_(None),
        )
        if not include_retired:
            q = q.filter(ProjectStatus.is_retired.is_(False))
        return q.order_by(ProjectStatus.position.asc()).all()

    def create_status(
        self,
        company_id: uuid.UUID,
        *,
        name: str,
        color: str = "#64748b",
        position: int = 0,
        is_closed: bool = False,
    ) -> ProjectStatus:
        if not name or not name.strip():
            raise ValidationError("Status name cannot be blank.")
        existing = (
            self.db.query(ProjectStatus)
            .filter(
                ProjectStatus.company_id == company_id,
                ProjectStatus.name == name.strip(),
                ProjectStatus.deleted_at.is_(None),
            )
            .first()
        )
        if existing:
            raise ConflictError("Status with this name already exists.")
        st = ProjectStatus(
            company_id=company_id,
            name=name.strip(),
            color=color,
            position=position,
            is_closed=is_closed,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.db.add(st)
        self.db.commit()
        self.db.refresh(st)
        return st

    def delete_status(self, company_id: uuid.UUID, status_id: uuid.UUID) -> None:
        st = (
            self.db.query(ProjectStatus)
            .filter(
                ProjectStatus.id == status_id,
                ProjectStatus.company_id == company_id,
                ProjectStatus.deleted_at.is_(None),
            )
            .first()
        )
        if not st:
            raise NotFoundError("Status not found.")
        in_use = (
            self.db.query(Task)
            .filter(
                Task.company_id == company_id,
                (Task.status_id == status_id) | (Task.status == st.name),
            )
            .first()
        )
        if in_use:
            raise ConflictError("Cannot delete a status that is in use by tasks; retire it instead.")
        self.db.delete(st)
        self.db.commit()

    def transition_task_status(
        self, company_id: uuid.UUID, task_id: uuid.UUID, to_status: str
    ) -> Task:
        task = (
            self.db.query(Task)
            .filter(Task.id == task_id, Task.company_id == company_id)
            .first()
        )
        if not task:
            raise NotFoundError("Task not found.")
        settings = get_box9_settings(company_id)
        check_status_transition(
            task.status,
            to_status,
            mode=str(settings.get("status_transitions", "free")),
            allowed_transitions=dict(settings.get("allowed_transitions", {})),
        )
        task.status = to_status
        if to_status == "done":
            task.completion_pct = 100
            task.completed_at = datetime.utcnow()
            if task.recurrence_rule:
                task.recurrence_next_at = compute_next_recurrence_date(
                    task.recurrence_rule, task.due_date, date.today()
                )
        self.db.flush()
        if task.parent_id is not None:
            self._rollup_parent_completion(company_id, task.parent_id)
        self.db.commit()
        self.db.refresh(task)
        return task

    # --- Layouts & Templates ---
    def list_layouts(self, company_id: uuid.UUID) -> list[ProjectLayout]:
        return (
            self.db.query(ProjectLayout)
            .filter(ProjectLayout.company_id == company_id, ProjectLayout.deleted_at.is_(None))
            .order_by(ProjectLayout.name.asc())
            .all()
        )

    def create_layout(
        self, company_id: uuid.UUID, *, name: str, description: str | None = None, fields_json: list | None = None
    ) -> ProjectLayout:
        if not name or not name.strip():
            raise ValidationError("Layout name cannot be blank.")
        layout = ProjectLayout(
            company_id=company_id,
            name=name.strip(),
            description=description,
            fields_json=fields_json or [],
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.db.add(layout)
        self.db.commit()
        self.db.refresh(layout)
        return layout

    def get_layout(self, company_id: uuid.UUID, layout_id: uuid.UUID) -> ProjectLayout:
        layout = (
            self.db.query(ProjectLayout)
            .filter(
                ProjectLayout.id == layout_id,
                ProjectLayout.company_id == company_id,
                ProjectLayout.deleted_at.is_(None),
            )
            .first()
        )
        if not layout:
            raise NotFoundError("Project layout not found.")
        return layout

    def list_templates(self, company_id: uuid.UUID) -> list[ProjectTemplate]:
        return (
            self.db.query(ProjectTemplate)
            .filter(ProjectTemplate.company_id == company_id, ProjectTemplate.deleted_at.is_(None))
            .order_by(ProjectTemplate.name.asc())
            .all()
        )

    def create_template(
        self,
        company_id: uuid.UUID,
        *,
        name: str,
        description: str | None = None,
        default_visibility: str = "public",
        is_strict: bool = False,
        layout_id: uuid.UUID | None = None,
        task_lists_json: list | None = None,
    ) -> ProjectTemplate:
        if not name or not name.strip():
            raise ValidationError("Template name cannot be blank.")
        tpl = ProjectTemplate(
            company_id=company_id,
            name=name.strip(),
            description=description,
            default_visibility=default_visibility,
            is_strict=is_strict,
            layout_id=layout_id,
            task_lists_json=task_lists_json or [],
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.db.add(tpl)
        self.db.commit()
        self.db.refresh(tpl)
        return tpl

    # --- Dashboard (Rule 13: all figures computed by backend) ---
    def get_project_dashboard(
        self,
        company_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        include_external: bool = True,
        external_only: bool = False,
    ) -> dict[str, Any]:
        project = (
            self.db.query(Project)
            .filter(Project.id == project_id, Project.company_id == company_id)
            .first()
        )
        if not project:
            raise NotFoundError("Project not found.")
        if external_only and not project.is_external:
            raise NotFoundError("Project not found.")
        if not include_external and project.is_external:
            raise NotFoundError("Project not found.")

        q = self.db.query(Task).filter(
            Task.company_id == company_id,
            Task.project_id == project_id,
        )
        if external_only:
            q = q.filter(Task.is_external.is_(True))
        elif not include_external:
            q = q.filter(Task.is_external.is_(False))
        tasks = q.all()

        today = date.today()
        open_by_status: dict[str, int] = {}
        by_assignee: dict[str, int] = {}
        overdue_count = 0
        total_tasks = len(tasks)
        completed_tasks = 0

        for t in tasks:
            open_by_status[t.status] = open_by_status.get(t.status, 0) + 1
            key = str(t.assigned_to) if t.assigned_to else "unassigned"
            by_assignee[key] = by_assignee.get(key, 0) + 1
            if t.status == "done":
                completed_tasks += 1
            elif t.due_date and t.due_date < today and t.status not in ("done", "cancelled"):
                overdue_count += 1

        return {
            "project_id": str(project.id),
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "overdue_count": overdue_count,
            "open_by_status": open_by_status,
            "by_assignee": by_assignee,
            "completion_pct": compute_parent_completion_pct([t.completion_pct for t in tasks]),
        }

    # --- Task Status Timeline from AuditLog ---
    def get_task_timeline(self, company_id: uuid.UUID, task_id: uuid.UUID) -> list[dict[str, Any]]:
        task = (
            self.db.query(Task)
            .filter(Task.id == task_id, Task.company_id == company_id)
            .first()
        )
        if not task:
            raise NotFoundError("Task not found.")
        logs = (
            self.db.query(AuditLog)
            .filter(
                AuditLog.company_id == company_id,
                AuditLog.entity_type == "task",
                AuditLog.entity_id == task_id,
            )
            .order_by(AuditLog.created_at.desc())
            .limit(50)
            .all()
        )
        return [
            {
                "id": str(log.id),
                "action": log.action,
                "actor_id": str(log.actor_id) if log.actor_id else None,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ]
