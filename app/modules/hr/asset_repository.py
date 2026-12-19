"""Package 6: database queries for asset categories, returns, damage and photos.

Queries only; no business rules, no commits (the service owns the transaction).
"""

import uuid
from typing import TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.hr.models import (
    Asset,
    AssetAssignment,
    AssetCategory,
    AssetDamage,
    AssetPhoto,
    AssetReturn,
    Department,
    Employee,
)

Row = TypeVar("Row", AssetCategory, AssetReturn, AssetDamage, AssetPhoto)


class AssetLifecycleRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, row: Row) -> Row:
        self.db.add(row)
        self.db.flush()
        return row

    # Categories
    def categories(self, company_id: uuid.UUID) -> list[AssetCategory]:
        return list(
            self.db.scalars(
                select(AssetCategory)
                .where(AssetCategory.company_id == company_id, AssetCategory.deleted_at.is_(None))
                .order_by(AssetCategory.name)
            ).all()
        )

    def category(self, company_id: uuid.UUID, category_id: uuid.UUID) -> AssetCategory | None:
        return self.db.scalar(
            select(AssetCategory).where(
                AssetCategory.id == category_id,
                AssetCategory.company_id == company_id,
                AssetCategory.deleted_at.is_(None),
            )
        )

    def category_by_name(self, company_id: uuid.UUID, name: str) -> AssetCategory | None:
        return self.db.scalar(
            select(AssetCategory).where(
                AssetCategory.company_id == company_id,
                func.lower(AssetCategory.name) == name.strip().lower(),
                AssetCategory.deleted_at.is_(None),
            )
        )

    def category_counts(self, company_id: uuid.UUID) -> dict[uuid.UUID, int]:
        rows = self.db.execute(
            select(Asset.category_id, func.count(Asset.id))
            .where(
                Asset.company_id == company_id,
                Asset.deleted_at.is_(None),
                Asset.category_id.is_not(None),
            )
            .group_by(Asset.category_id)
        ).all()
        return {cid: int(n) for cid, n in rows if cid is not None}

    def categories_by_id(
        self, company_id: uuid.UUID, ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, AssetCategory]:
        if not ids:
            return {}
        rows = self.db.scalars(
            select(AssetCategory).where(
                AssetCategory.company_id == company_id, AssetCategory.id.in_(ids)
            )
        ).all()
        return {c.id: c for c in rows}

    # People
    def employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.id == employee_id,
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
            )
        )

    def employee_for_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.user_id == user_id,
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
            )
        )

    def heads(self, company_id: uuid.UUID) -> list[tuple[Employee, str]]:
        """Every department head and deputy head, with the department's name."""
        out: list[tuple[Employee, str]] = []
        depts = self.db.scalars(
            select(Department).where(
                Department.company_id == company_id, Department.deleted_at.is_(None)
            )
        ).all()
        ids = {
            emp_id
            for d in depts
            for emp_id in (d.head_employee_id, d.deputy_head_employee_id)
            if emp_id is not None
        }
        if not ids:
            return out
        people = {
            e.id: e
            for e in self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.id.in_(ids),
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
            ).all()
        }
        for d in sorted(depts, key=lambda d: d.name):
            for emp_id in (d.head_employee_id, d.deputy_head_employee_id):
                if emp_id in people:
                    out.append((people[emp_id], d.name))
        return out

    # Assignments
    def assignment(self, company_id: uuid.UUID, assignment_id: uuid.UUID) -> AssetAssignment | None:
        return self.db.scalar(
            select(AssetAssignment).where(
                AssetAssignment.id == assignment_id,
                AssetAssignment.company_id == company_id,
                AssetAssignment.deleted_at.is_(None),
            )
        )

    def asset(self, company_id: uuid.UUID, asset_id: uuid.UUID) -> Asset | None:
        return self.db.scalar(
            select(Asset).where(
                Asset.id == asset_id, Asset.company_id == company_id, Asset.deleted_at.is_(None)
            )
        )

    def handlers(
        self, company_id: uuid.UUID, asset_id: uuid.UUID
    ) -> list[tuple[AssetAssignment, Employee]]:
        return [
            (a, e)
            for a, e in self.db.execute(
                select(AssetAssignment, Employee)
                .join(Employee, Employee.id == AssetAssignment.employee_id)
                .where(
                    AssetAssignment.company_id == company_id,
                    AssetAssignment.asset_id == asset_id,
                    AssetAssignment.deleted_at.is_(None),
                )
                .order_by(AssetAssignment.assigned_on, AssetAssignment.created_at)
            ).all()
        ]

    # Returns
    def open_return(self, company_id: uuid.UUID, assignment_id: uuid.UUID) -> AssetReturn | None:
        return self.db.scalar(
            select(AssetReturn).where(
                AssetReturn.company_id == company_id,
                AssetReturn.assignment_id == assignment_id,
                AssetReturn.status == "submitted",
                AssetReturn.deleted_at.is_(None),
            )
        )

    def get_return(self, company_id: uuid.UUID, return_id: uuid.UUID) -> AssetReturn | None:
        return self.db.scalar(
            select(AssetReturn).where(
                AssetReturn.id == return_id,
                AssetReturn.company_id == company_id,
                AssetReturn.deleted_at.is_(None),
            )
        )

    def returns_to_head(
        self, company_id: uuid.UUID, head_id: uuid.UUID, status: str | None
    ) -> list[AssetReturn]:
        stmt = select(AssetReturn).where(
            AssetReturn.company_id == company_id,
            AssetReturn.submitted_to_head == head_id,
            AssetReturn.deleted_at.is_(None),
        )
        if status:
            stmt = stmt.where(AssetReturn.status == status)
        return list(self.db.scalars(stmt.order_by(AssetReturn.submitted_at.desc())).all())

    def returns_for_assignments(
        self, company_id: uuid.UUID, assignment_ids: list[uuid.UUID]
    ) -> list[AssetReturn]:
        if not assignment_ids:
            return []
        return list(
            self.db.scalars(
                select(AssetReturn)
                .where(
                    AssetReturn.company_id == company_id,
                    AssetReturn.assignment_id.in_(assignment_ids),
                    AssetReturn.deleted_at.is_(None),
                )
                .order_by(AssetReturn.submitted_at.desc())
            ).all()
        )

    def photos(self, company_id: uuid.UUID, return_ids: list[uuid.UUID]) -> list[AssetPhoto]:
        if not return_ids:
            return []
        return list(
            self.db.scalars(
                select(AssetPhoto)
                .where(
                    AssetPhoto.company_id == company_id,
                    AssetPhoto.return_id.in_(return_ids),
                    AssetPhoto.deleted_at.is_(None),
                )
                .order_by(AssetPhoto.uploaded_at)
            ).all()
        )

    # Damage
    def damage_for_returns(
        self, company_id: uuid.UUID, return_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, AssetDamage]:
        if not return_ids:
            return {}
        rows = self.db.scalars(
            select(AssetDamage).where(
                AssetDamage.company_id == company_id,
                AssetDamage.return_id.in_(return_ids),
                AssetDamage.deleted_at.is_(None),
            )
        ).all()
        return {d.return_id: d for d in rows}

    def get_damage(self, company_id: uuid.UUID, damage_id: uuid.UUID) -> AssetDamage | None:
        return self.db.scalar(
            select(AssetDamage).where(
                AssetDamage.id == damage_id,
                AssetDamage.company_id == company_id,
                AssetDamage.deleted_at.is_(None),
            )
        )

    def damages(self, company_id: uuid.UUID, open_only: bool) -> list[AssetDamage]:
        stmt = select(AssetDamage).where(
            AssetDamage.company_id == company_id, AssetDamage.deleted_at.is_(None)
        )
        if open_only:
            stmt = stmt.where(AssetDamage.decided_at.is_(None))
        return list(self.db.scalars(stmt.order_by(AssetDamage.created_at.desc())).all())
