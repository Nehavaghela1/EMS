"""Shared Performance Library Service (Package 12 Part E: KRA, Skill Set, Competency)."""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationError
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.performance.library_schemas import (
    LibraryBulkImportIn,
    LibraryItemCreate,
    LibraryItemOut,
    LibraryKind,
    TagCriteriaIn,
    TagRuleOut,
)
from app.modules.performance.models import (
    PerformanceCompetency,
    PerformanceKRA,
    PerformanceLibraryTag,
    PerformanceSkill,
)
from app.modules.platform.service import AuditService

_MODEL_MAP: dict[LibraryKind, type[Any]] = {
    "kra": PerformanceKRA,
    "skill": PerformanceSkill,
    "competency": PerformanceCompetency,
}


def tag_matches_employee(
    *,
    tag_designation_id: uuid.UUID | None,
    tag_department_id: uuid.UUID | None,
    tag_role: str | None,
    tag_location_id: uuid.UUID | None,
    emp_designation_id: uuid.UUID | None,
    emp_department_id: uuid.UUID | None,
    emp_role: str | None,
    emp_location_id: uuid.UUID | None,
) -> bool:
    """Pure 4-criteria tagging resolution (mutation-tested).

    A tag with at least one criterion matches an employee iff every non-null
    criterion on the tag equals the employee's corresponding attribute.
    """
    if (
        tag_designation_id is None
        and tag_department_id is None
        and tag_role is None
        and tag_location_id is None
    ):
        return False
    if tag_designation_id is not None and tag_designation_id != emp_designation_id:
        return False
    if tag_department_id is not None and tag_department_id != emp_department_id:
        return False
    if tag_role is not None and tag_role != emp_role:
        return False
    if tag_location_id is not None and tag_location_id != emp_location_id:
        return False
    return True


def _item_name(obj: Any, kind: LibraryKind) -> str:
    return obj.title if kind == "kra" else obj.name


def _item_weight(obj: Any, kind: LibraryKind) -> Decimal:
    return Decimal("0.00") if kind == "competency" else obj.weightage


class PerformanceLibraryService:
    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    def _model(self, kind: LibraryKind) -> type[Any]:
        return _MODEL_MAP[kind]

    def _to_out(self, obj: Any, kind: LibraryKind) -> LibraryItemOut:
        return LibraryItemOut(
            id=obj.id,
            kind=kind,
            name=_item_name(obj, kind),
            description=obj.description,
            weightage=_item_weight(obj, kind),
            is_active=obj.is_active,
        )

    def _build_item(
        self, company_id: uuid.UUID, kind: LibraryKind, data: LibraryItemCreate
    ) -> Any:
        model = self._model(kind)
        kwargs: dict[str, Any] = {
            "company_id": company_id,
            "description": data.description,
            "is_active": True,
        }
        if kind == "kra":
            kwargs["title"] = data.name.strip()
            kwargs["weightage"] = data.weightage
        elif kind == "skill":
            kwargs["name"] = data.name.strip()
            kwargs["weightage"] = data.weightage
        else:
            kwargs["name"] = data.name.strip()
            kwargs["category"] = data.category
        return model(**kwargs)

    def list_items(self, company_id: uuid.UUID, kind: LibraryKind) -> list[LibraryItemOut]:
        model = self._model(kind)
        rows = self.db.scalars(
            select(model).where(model.company_id == company_id, model.is_active.is_(True))
        ).all()
        return [self._to_out(r, kind) for r in rows]

    def create_item(
        self, company_id: uuid.UUID, kind: LibraryKind, data: LibraryItemCreate, actor: User
    ) -> LibraryItemOut:
        obj = self._build_item(company_id, kind, data)
        self.db.add(obj)
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=f"PERFORMANCE_{kind.upper()}_CREATED",
            entity_type=f"performance_{kind}",
            entity_id=obj.id,
            details={"name": data.name.strip()},
        )
        self.db.commit()
        self.db.refresh(obj)
        return self._to_out(obj, kind)

    def bulk_import(
        self, company_id: uuid.UUID, kind: LibraryKind, data: LibraryBulkImportIn, actor: User
    ) -> list[LibraryItemOut]:
        created = []
        for item in data.items:
            obj = self._build_item(company_id, kind, item)
            self.db.add(obj)
            created.append(obj)
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=f"PERFORMANCE_{kind.upper()}_BULK_IMPORTED",
            entity_type=f"performance_{kind}",
            entity_id=created[0].id,
            details={"count": len(created)},
        )
        self.db.commit()
        for obj in created:
            self.db.refresh(obj)
        return [self._to_out(obj, kind) for obj in created]

    def tag_item(
        self,
        company_id: uuid.UUID,
        kind: LibraryKind,
        item_id: uuid.UUID,
        data: TagCriteriaIn,
        actor: User,
    ) -> TagRuleOut:
        model = self._model(kind)
        obj = self.db.scalar(
            select(model).where(model.company_id == company_id, model.id == item_id)
        )
        if obj is None:
            raise NotFoundError(f"{kind} item not found.")
        if (
            data.designation_id is None
            and data.department_id is None
            and data.role is None
            and data.location_id is None
        ):
            raise ValidationError("Provide at least one tagging criterion.")
        tag = PerformanceLibraryTag(
            company_id=company_id,
            kind=kind,
            item_id=item_id,
            designation_id=data.designation_id,
            department_id=data.department_id,
            role=data.role,
            location_id=data.location_id,
            weightage=data.weightage,
        )
        self.db.add(tag)
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=f"PERFORMANCE_{kind.upper()}_TAGGED",
            entity_type="performance_library_tag",
            entity_id=tag.id,
            details={"item_id": str(item_id)},
        )
        self.db.commit()
        self.db.refresh(tag)
        return TagRuleOut(
            id=tag.id,
            kind=kind,
            item_id=tag.item_id,
            item_name=_item_name(obj, kind),
            designation_id=tag.designation_id,
            department_id=tag.department_id,
            role=tag.role,
            location_id=tag.location_id,
            weightage=tag.weightage,
        )

    def items_for_employee(
        self, company_id: uuid.UUID, kind: LibraryKind, employee_id: uuid.UUID
    ) -> list[LibraryItemOut]:
        emp = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id, Employee.id == employee_id
            )
        )
        if emp is None:
            raise NotFoundError("Employee not found.")
        emp_role: str | None = None
        if emp.user_id is not None:
            u = self.db.scalar(
                select(User).where(User.company_id == company_id, User.id == emp.user_id)
            )
            if u is not None:
                emp_role = u.role.value if hasattr(u.role, "value") else str(u.role)
        tags = self.db.scalars(
            select(PerformanceLibraryTag).where(
                PerformanceLibraryTag.company_id == company_id,
                PerformanceLibraryTag.kind == kind,
            )
        ).all()
        matched_ids = {
            t.item_id
            for t in tags
            if tag_matches_employee(
                tag_designation_id=t.designation_id,
                tag_department_id=t.department_id,
                tag_role=t.role,
                tag_location_id=t.location_id,
                emp_designation_id=emp.designation_id,
                emp_department_id=emp.department_id,
                emp_role=emp_role,
                emp_location_id=emp.location_id,
            )
        }
        if not matched_ids:
            return []
        model = self._model(kind)
        rows = self.db.scalars(
            select(model).where(
                model.company_id == company_id,
                model.id.in_(matched_ids),
                model.is_active.is_(True),
            )
        ).all()
        return [self._to_out(r, kind) for r in rows]
