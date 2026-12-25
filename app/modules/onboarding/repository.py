"""Onboarding database queries (package 21). No business rules, no HTTP, never commits."""

import uuid
from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.modules.hr.models import Department, Employee
from app.modules.identity.models import CompanyLocation
from app.modules.onboarding.models import (
    Candidate,
    CandidateDocument,
    CandidateInvite,
    CandidateTask,
    OnboardingInviteTemplate,
    OnboardingTaskTemplate,
)
from app.modules.platform.models import EmployeeDocument, FileObject


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class CandidateRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(
        self, company_id: uuid.UUID, candidate_id: uuid.UUID, *, for_update: bool = False
    ) -> Candidate | None:
        stmt = select(Candidate).where(
            Candidate.company_id == company_id,
            Candidate.id == candidate_id,
            Candidate.deleted_at.is_(None),
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_many(self, company_id: uuid.UUID, ids: Iterable[uuid.UUID]) -> list[Candidate]:
        wanted = list(ids)
        if not wanted:
            return []
        return list(
            self.db.scalars(
                select(Candidate).where(
                    Candidate.company_id == company_id,
                    Candidate.id.in_(wanted),
                    Candidate.deleted_at.is_(None),
                )
            ).all()
        )

    def get_by_token_hash(self, token_hash: str) -> Candidate | None:
        """Called under platform context: the token is the only key a public caller has."""
        return self.db.scalar(
            select(Candidate).where(
                Candidate.invite_token_hash == token_hash, Candidate.deleted_at.is_(None)
            )
        )

    def email_in_use(
        self, company_id: uuid.UUID, email: str, exclude_id: uuid.UUID | None = None
    ) -> bool:
        """Another open candidate (not withdrawn, not converted) with this address."""
        stmt = select(Candidate.id).where(
            Candidate.company_id == company_id,
            func.lower(Candidate.email) == email.lower(),
            Candidate.status.notin_(("withdrawn", "converted")),
            Candidate.deleted_at.is_(None),
        )
        if exclude_id is not None:
            stmt = stmt.where(Candidate.id != exclude_id)
        return self.db.scalar(stmt.limit(1)) is not None

    def search(
        self,
        company_id: uuid.UUID,
        *,
        q: str | None,
        status: str | None,
        department_id: uuid.UUID | None,
        joining_from: date | None,
        joining_to: date | None,
        reporting_manager_id: uuid.UUID | None,
        limit: int,
    ) -> list[Candidate]:
        stmt = select(Candidate).where(
            Candidate.company_id == company_id, Candidate.deleted_at.is_(None)
        )
        if q:
            pattern = f"%{_escape_like(q)}%"
            full = func.concat(Candidate.first_name, " ", func.coalesce(Candidate.last_name, ""))
            stmt = stmt.where(
                or_(
                    full.ilike(pattern, escape="\\"),
                    Candidate.email.ilike(pattern, escape="\\"),
                    Candidate.position.ilike(pattern, escape="\\"),
                )
            )
        if status:
            stmt = stmt.where(Candidate.status == status)
        if department_id:
            stmt = stmt.where(Candidate.department_id == department_id)
        if joining_from:
            stmt = stmt.where(Candidate.joining_date >= joining_from)
        if joining_to:
            stmt = stmt.where(Candidate.joining_date <= joining_to)
        if reporting_manager_id:
            stmt = stmt.where(Candidate.reporting_manager_id == reporting_manager_id)
        stmt = stmt.order_by(Candidate.joining_date, Candidate.first_name, Candidate.id)
        return list(self.db.scalars(stmt.limit(limit)).all())

    def create(self, **fields: Any) -> Candidate:
        row = Candidate(**fields)
        self.db.add(row)
        self.db.flush()
        return row

    def department_names(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not ids:
            return {}
        rows = self.db.execute(
            select(Department.id, Department.name).where(
                Department.company_id == company_id, Department.id.in_(ids)
            )
        ).all()
        return {r[0]: r[1] for r in rows}

    def location_names(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not ids:
            return {}
        rows = self.db.execute(
            select(CompanyLocation.id, CompanyLocation.name).where(
                CompanyLocation.company_id == company_id, CompanyLocation.id.in_(ids)
            )
        ).all()
        return {r[0]: r[1] for r in rows}

    def employees(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, Employee]:
        if not ids:
            return {}
        rows = self.db.scalars(
            select(Employee).where(Employee.company_id == company_id, Employee.id.in_(ids))
        ).all()
        return {e.id: e for e in rows}

    def active_employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.id == employee_id,
                Employee.is_active.is_(True),
                Employee.deleted_at.is_(None),
            )
        )

    def employee_for_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.user_id == user_id,
                Employee.deleted_at.is_(None),
            )
        )

    def employee_email_exists(self, company_id: uuid.UUID, email: str) -> bool:
        return (
            self.db.scalar(
                select(Employee.id)
                .where(
                    Employee.company_id == company_id,
                    func.lower(Employee.email) == email.lower(),
                    Employee.deleted_at.is_(None),
                )
                .limit(1)
            )
            is not None
        )

    def senior_in_department(
        self, company_id: uuid.UUID, department_id: uuid.UUID, exclude: set[uuid.UUID]
    ) -> Employee | None:
        """The longest-serving active employee in a department, other than ``exclude``."""
        stmt = select(Employee).where(
            Employee.company_id == company_id,
            Employee.department_id == department_id,
            Employee.is_active.is_(True),
            Employee.deleted_at.is_(None),
        )
        if exclude:
            stmt = stmt.where(Employee.id.notin_(exclude))
        return self.db.scalar(stmt.order_by(Employee.hire_date, Employee.id).limit(1))

    def document_counts(
        self, company_id: uuid.UUID, candidate_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[int, int]]:
        """Per candidate: (mandatory documents verified, mandatory documents)."""
        if not candidate_ids:
            return {}
        rows = self.db.execute(
            select(
                CandidateDocument.candidate_id,
                func.count().filter(CandidateDocument.status == "verified"),
                func.count(),
            )
            .where(
                CandidateDocument.company_id == company_id,
                CandidateDocument.candidate_id.in_(candidate_ids),
                CandidateDocument.is_mandatory.is_(True),
            )
            .group_by(CandidateDocument.candidate_id)
        ).all()
        return {r[0]: (int(r[1]), int(r[2])) for r in rows}

    def open_task_counts(
        self, company_id: uuid.UUID, candidate_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        if not candidate_ids:
            return {}
        rows = self.db.execute(
            select(CandidateTask.candidate_id, func.count())
            .where(
                CandidateTask.company_id == company_id,
                CandidateTask.candidate_id.in_(candidate_ids),
                CandidateTask.status == "open",
            )
            .group_by(CandidateTask.candidate_id)
        ).all()
        return {r[0]: int(r[1]) for r in rows}


class InviteRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, **fields: Any) -> CandidateInvite:
        row = CandidateInvite(**fields)
        self.db.add(row)
        self.db.flush()
        return row

    def get(self, company_id: uuid.UUID, invite_id: uuid.UUID) -> CandidateInvite | None:
        return self.db.scalar(
            select(CandidateInvite).where(
                CandidateInvite.company_id == company_id, CandidateInvite.id == invite_id
            )
        )

    def for_candidate(
        self, company_id: uuid.UUID, candidate_id: uuid.UUID
    ) -> list[CandidateInvite]:
        return list(
            self.db.scalars(
                select(CandidateInvite)
                .where(
                    CandidateInvite.company_id == company_id,
                    CandidateInvite.candidate_id == candidate_id,
                )
                .order_by(CandidateInvite.created_at.desc(), CandidateInvite.id)
            ).all()
        )

    def scheduled_for(
        self, company_id: uuid.UUID, candidate_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, date]:
        """The earliest waiting scheduled invite per candidate."""
        if not candidate_ids:
            return {}
        rows = self.db.execute(
            select(CandidateInvite.candidate_id, func.min(CandidateInvite.scheduled_for))
            .where(
                CandidateInvite.company_id == company_id,
                CandidateInvite.candidate_id.in_(candidate_ids),
                CandidateInvite.status == "scheduled",
            )
            .group_by(CandidateInvite.candidate_id)
        ).all()
        return {r[0]: r[1] for r in rows}

    def pending_for(self, company_id: uuid.UUID, candidate_id: uuid.UUID) -> list[CandidateInvite]:
        return list(
            self.db.scalars(
                select(CandidateInvite).where(
                    CandidateInvite.company_id == company_id,
                    CandidateInvite.candidate_id == candidate_id,
                    CandidateInvite.status == "scheduled",
                )
            ).all()
        )

    def search(
        self, company_id: uuid.UUID, status: str | None, limit: int
    ) -> list[tuple[CandidateInvite, Candidate]]:
        stmt = (
            select(CandidateInvite, Candidate)
            .join(
                Candidate,
                and_(
                    Candidate.id == CandidateInvite.candidate_id,
                    Candidate.company_id == CandidateInvite.company_id,
                ),
            )
            .where(CandidateInvite.company_id == company_id)
        )
        if status:
            stmt = stmt.where(CandidateInvite.status == status)
        stmt = stmt.order_by(CandidateInvite.created_at.desc(), CandidateInvite.id).limit(limit)
        return [(r[0], r[1]) for r in self.db.execute(stmt).all()]

    def due(self, on_or_before: date, limit: int) -> list[CandidateInvite]:
        """Scheduled invites whose day has come, across companies (platform context)."""
        return list(
            self.db.scalars(
                select(CandidateInvite)
                .where(
                    CandidateInvite.status == "scheduled",
                    CandidateInvite.scheduled_for <= on_or_before,
                )
                .order_by(CandidateInvite.scheduled_for, CandidateInvite.id)
                .limit(limit)
            ).all()
        )

    def template_names(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not ids:
            return {}
        rows = self.db.execute(
            select(OnboardingInviteTemplate.id, OnboardingInviteTemplate.name).where(
                OnboardingInviteTemplate.company_id == company_id,
                OnboardingInviteTemplate.id.in_(ids),
            )
        ).all()
        return {r[0]: r[1] for r in rows}


class InviteTemplateRepository:
    def __init__(self, db: Session):
        self.db = db

    def all(self, company_id: uuid.UUID) -> list[OnboardingInviteTemplate]:
        return list(
            self.db.scalars(
                select(OnboardingInviteTemplate)
                .where(
                    OnboardingInviteTemplate.company_id == company_id,
                    OnboardingInviteTemplate.deleted_at.is_(None),
                )
                .order_by(OnboardingInviteTemplate.name, OnboardingInviteTemplate.id)
            ).all()
        )

    def get(self, company_id: uuid.UUID, template_id: uuid.UUID) -> OnboardingInviteTemplate | None:
        return self.db.scalar(
            select(OnboardingInviteTemplate).where(
                OnboardingInviteTemplate.company_id == company_id,
                OnboardingInviteTemplate.id == template_id,
                OnboardingInviteTemplate.deleted_at.is_(None),
            )
        )

    def default(self, company_id: uuid.UUID) -> OnboardingInviteTemplate | None:
        return self.db.scalar(
            select(OnboardingInviteTemplate).where(
                OnboardingInviteTemplate.company_id == company_id,
                OnboardingInviteTemplate.is_default.is_(True),
                OnboardingInviteTemplate.deleted_at.is_(None),
            )
        )

    def name_taken(
        self, company_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
    ) -> bool:
        stmt = select(OnboardingInviteTemplate.id).where(
            OnboardingInviteTemplate.company_id == company_id,
            func.lower(OnboardingInviteTemplate.name) == name.lower(),
            OnboardingInviteTemplate.deleted_at.is_(None),
        )
        if exclude_id is not None:
            stmt = stmt.where(OnboardingInviteTemplate.id != exclude_id)
        return self.db.scalar(stmt.limit(1)) is not None

    def create(self, **fields: Any) -> OnboardingInviteTemplate:
        row = OnboardingInviteTemplate(**fields)
        self.db.add(row)
        self.db.flush()
        return row

    def clear_default(self, company_id: uuid.UUID) -> None:
        self.db.execute(
            update(OnboardingInviteTemplate)
            .where(
                OnboardingInviteTemplate.company_id == company_id,
                OnboardingInviteTemplate.is_default.is_(True),
            )
            .values(is_default=False)
        )


class TaskTemplateRepository:
    def __init__(self, db: Session):
        self.db = db

    def all(self, company_id: uuid.UUID) -> list[OnboardingTaskTemplate]:
        return list(
            self.db.scalars(
                select(OnboardingTaskTemplate)
                .where(
                    OnboardingTaskTemplate.company_id == company_id,
                    OnboardingTaskTemplate.deleted_at.is_(None),
                )
                .order_by(OnboardingTaskTemplate.sort_order, OnboardingTaskTemplate.title)
            ).all()
        )

    def get(self, company_id: uuid.UUID, template_id: uuid.UUID) -> OnboardingTaskTemplate | None:
        return self.db.scalar(
            select(OnboardingTaskTemplate).where(
                OnboardingTaskTemplate.company_id == company_id,
                OnboardingTaskTemplate.id == template_id,
                OnboardingTaskTemplate.deleted_at.is_(None),
            )
        )

    def matching(
        self,
        company_id: uuid.UUID,
        trigger: str,
        department_id: uuid.UUID | None,
        designation_id: uuid.UUID | None,
    ) -> list[OnboardingTaskTemplate]:
        return list(
            self.db.scalars(
                select(OnboardingTaskTemplate)
                .where(
                    OnboardingTaskTemplate.company_id == company_id,
                    OnboardingTaskTemplate.deleted_at.is_(None),
                    OnboardingTaskTemplate.is_active.is_(True),
                    OnboardingTaskTemplate.trigger == trigger,
                    or_(
                        OnboardingTaskTemplate.department_id.is_(None),
                        OnboardingTaskTemplate.department_id == department_id,
                    ),
                    or_(
                        OnboardingTaskTemplate.designation_id.is_(None),
                        OnboardingTaskTemplate.designation_id == designation_id,
                    ),
                )
                .order_by(OnboardingTaskTemplate.sort_order, OnboardingTaskTemplate.title)
            ).all()
        )

    def create(self, **fields: Any) -> OnboardingTaskTemplate:
        row = OnboardingTaskTemplate(**fields)
        self.db.add(row)
        self.db.flush()
        return row


class CandidateTaskRepository:
    def __init__(self, db: Session):
        self.db = db

    def for_candidate(self, company_id: uuid.UUID, candidate_id: uuid.UUID) -> list[CandidateTask]:
        return list(
            self.db.scalars(
                select(CandidateTask)
                .where(
                    CandidateTask.company_id == company_id,
                    CandidateTask.candidate_id == candidate_id,
                )
                .order_by(CandidateTask.due_date, CandidateTask.title)
            ).all()
        )

    def get(self, company_id: uuid.UUID, task_id: uuid.UUID) -> CandidateTask | None:
        return self.db.scalar(
            select(CandidateTask).where(
                CandidateTask.company_id == company_id, CandidateTask.id == task_id
            )
        )

    def search(
        self,
        company_id: uuid.UUID,
        status: str | None,
        reporting_manager_id: uuid.UUID | None,
        limit: int,
    ) -> list[tuple[CandidateTask, Candidate]]:
        stmt = (
            select(CandidateTask, Candidate)
            .join(
                Candidate,
                and_(
                    Candidate.id == CandidateTask.candidate_id,
                    Candidate.company_id == CandidateTask.company_id,
                ),
            )
            .where(CandidateTask.company_id == company_id, Candidate.deleted_at.is_(None))
        )
        if status:
            stmt = stmt.where(CandidateTask.status == status)
        if reporting_manager_id:
            stmt = stmt.where(Candidate.reporting_manager_id == reporting_manager_id)
        stmt = stmt.order_by(CandidateTask.due_date, CandidateTask.title).limit(limit)
        return [(r[0], r[1]) for r in self.db.execute(stmt).all()]

    def template_ids(self, company_id: uuid.UUID, candidate_id: uuid.UUID) -> set[uuid.UUID]:
        rows = self.db.scalars(
            select(CandidateTask.template_id).where(
                CandidateTask.company_id == company_id,
                CandidateTask.candidate_id == candidate_id,
                CandidateTask.template_id.is_not(None),
            )
        ).all()
        return {r for r in rows if r is not None}

    def create(self, **fields: Any) -> CandidateTask:
        row = CandidateTask(**fields)
        self.db.add(row)
        self.db.flush()
        return row


class CandidateDocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def for_candidate(
        self, company_id: uuid.UUID, candidate_id: uuid.UUID
    ) -> list[CandidateDocument]:
        return list(
            self.db.scalars(
                select(CandidateDocument)
                .where(
                    CandidateDocument.company_id == company_id,
                    CandidateDocument.candidate_id == candidate_id,
                )
                .order_by(CandidateDocument.is_mandatory.desc(), CandidateDocument.document_type)
            ).all()
        )

    def get(self, company_id: uuid.UUID, document_id: uuid.UUID) -> CandidateDocument | None:
        return self.db.scalar(
            select(CandidateDocument).where(
                CandidateDocument.company_id == company_id, CandidateDocument.id == document_id
            )
        )

    def create(self, **fields: Any) -> CandidateDocument:
        row = CandidateDocument(**fields)
        self.db.add(row)
        self.db.flush()
        return row

    def file(self, company_id: uuid.UUID, file_id: uuid.UUID) -> FileObject | None:
        return self.db.scalar(
            select(FileObject).where(FileObject.company_id == company_id, FileObject.id == file_id)
        )

    def file_names(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not ids:
            return {}
        rows = self.db.execute(
            select(FileObject.id, FileObject.file_name).where(
                FileObject.company_id == company_id, FileObject.id.in_(ids)
            )
        ).all()
        return {r[0]: r[1] for r in rows}

    def add_employee_document(self, **fields: Any) -> EmployeeDocument:
        row = EmployeeDocument(**fields)
        self.db.add(row)
        self.db.flush()
        return row
