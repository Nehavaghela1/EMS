"""Queries for the timer, weekly grid, utilization, plan-vs-actual and issues screens.

Package 25, phase 2: the service that used these queried an async session it never
had (every route answered 500). The queries live here; nothing commits here.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.projects.models import Project, ProjectMember, RunningTimer, Task, TimeEntry


class ProjectTimeRepository:
    def __init__(self, db: Session):
        self.db = db

    def employee_for_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.user_id == user_id,
                Employee.deleted_at.is_(None),
            )
        )

    def timer_for_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> RunningTimer | None:
        return self.db.scalar(
            select(RunningTimer).where(
                RunningTimer.company_id == company_id,
                RunningTimer.user_id == user_id,
                RunningTimer.deleted_at.is_(None),
            )
        )

    def task(self, company_id: uuid.UUID, task_id: uuid.UUID) -> Task | None:
        return self.db.scalar(select(Task).where(Task.id == task_id, Task.company_id == company_id))

    def project(self, company_id: uuid.UUID, project_id: uuid.UUID) -> Project | None:
        return self.db.scalar(
            select(Project).where(
                Project.id == project_id,
                Project.company_id == company_id,
            )
        )

    def is_member(
        self, company_id: uuid.UUID, project_id: uuid.UUID, employee_id: uuid.UUID
    ) -> bool:
        return (
            self.db.scalar(
                select(ProjectMember.id).where(
                    ProjectMember.company_id == company_id,
                    ProjectMember.project_id == project_id,
                    ProjectMember.employee_id == employee_id,
                )
            )
            is not None
        )

    def entries_between(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, start: date, end: date
    ) -> list[TimeEntry]:
        return list(
            self.db.scalars(
                select(TimeEntry).where(
                    TimeEntry.company_id == company_id,
                    TimeEntry.employee_id == employee_id,
                    TimeEntry.date >= start,
                    TimeEntry.date <= end,
                )
            )
        )

    def grid_rows(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, start: date, end: date
    ) -> Sequence[tuple[TimeEntry, Task, Project]]:
        return self.db.execute(
            select(TimeEntry, Task, Project)
            .join(Task, TimeEntry.task_id == Task.id)
            .join(Project, TimeEntry.project_id == Project.id)
            .where(
                and_(
                    TimeEntry.company_id == company_id,
                    TimeEntry.employee_id == employee_id,
                    TimeEntry.date >= start,
                    TimeEntry.date <= end,
                )
            )
        ).all()  # type: ignore[return-value]

    def tasks_logged_between(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, start: date, end: date
    ) -> Sequence[tuple[uuid.UUID, str, uuid.UUID, str]]:
        return self.db.execute(
            select(Task.id, Task.title, Project.id, Project.name)
            .join(TimeEntry, TimeEntry.task_id == Task.id)
            .join(Project, TimeEntry.project_id == Project.id)
            .where(
                and_(
                    TimeEntry.company_id == company_id,
                    TimeEntry.employee_id == employee_id,
                    TimeEntry.date >= start,
                    TimeEntry.date <= end,
                )
            )
            .distinct()
        ).all()  # type: ignore[return-value]

    def active_employees(self, company_id: uuid.UUID) -> list[Employee]:
        return list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
            )
        )

    def employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.id == employee_id,
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
            )
        )

    def company_entries_between(
        self, company_id: uuid.UUID, start: date, end: date
    ) -> list[TimeEntry]:
        """Rejected entries are not work done, so they never count."""
        return list(
            self.db.scalars(
                select(TimeEntry).where(
                    TimeEntry.company_id == company_id,
                    TimeEntry.date >= start,
                    TimeEntry.date <= end,
                    TimeEntry.status != "rejected",
                )
            )
        )

    def tasks_with_projects(
        self, company_id: uuid.UUID, project_id: uuid.UUID | None
    ) -> Sequence[tuple[Task, Project]]:
        q = (
            select(Task, Project)
            .join(Project, Task.project_id == Project.id)
            .where(Task.company_id == company_id)
        )
        if project_id:
            q = q.where(Task.project_id == project_id)
        return self.db.execute(q).all()  # type: ignore[return-value]

    def entries_for(self, company_id: uuid.UUID, project_id: uuid.UUID | None) -> list[TimeEntry]:
        q = select(TimeEntry).where(
            TimeEntry.company_id == company_id,
            TimeEntry.status != "rejected",
        )
        if project_id:
            q = q.where(TimeEntry.project_id == project_id)
        return list(self.db.scalars(q))

    def employees_by_ids(
        self, company_id: uuid.UUID, ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, Employee]:
        if not ids:
            return {}
        rows = self.db.scalars(
            select(Employee).where(Employee.company_id == company_id, Employee.id.in_(ids))
        )
        return {e.id: e for e in rows}

    def tasks_for(self, company_id: uuid.UUID, project_id: uuid.UUID | None) -> list[Task]:
        q = select(Task).where(Task.company_id == company_id)
        if project_id:
            q = q.where(Task.project_id == project_id)
        return list(self.db.scalars(q))

    def add(self, row: object) -> None:
        self.db.add(row)

    def delete(self, row: object) -> None:
        self.db.delete(row)

    def flush(self) -> None:
        self.db.flush()
