"""Database queries for appraisal templates and multi-raters.

Queries only: no business rules, no HTTP, never commits (Spec 6.7).
"""

import uuid
from typing import TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.performance.models import (
    AppraisalTemplate,
    AppraisalTemplateReviewerLevel,
    AppraisalTemplateSection,
    AppraisalTemplateWeight,
    MultiRaterType,
    PerformanceCycle,
    RatingBand,
    ReviewRater,
)

Child = TypeVar(
    "Child",
    AppraisalTemplateSection,
    AppraisalTemplateReviewerLevel,
    RatingBand,
    AppraisalTemplateWeight,
)


class TemplateRepository:
    def __init__(self, db: Session):
        self.db = db

    # Templates -------------------------------------------------------------

    def get_template(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> AppraisalTemplate | None:
        return self.db.scalar(
            select(AppraisalTemplate).where(
                AppraisalTemplate.id == template_id,
                AppraisalTemplate.company_id == company_id,
                AppraisalTemplate.deleted_at.is_(None),
            )
        )

    def list_templates(self, company_id: uuid.UUID) -> list[AppraisalTemplate]:
        return list(
            self.db.scalars(
                select(AppraisalTemplate)
                .where(
                    AppraisalTemplate.company_id == company_id,
                    AppraisalTemplate.deleted_at.is_(None),
                )
                .order_by(AppraisalTemplate.created_at.desc())
            ).all()
        )

    def cycle_counts(self, company_id: uuid.UUID) -> dict[uuid.UUID, int]:
        rows = self.db.execute(
            select(PerformanceCycle.template_id, func.count(PerformanceCycle.id))
            .where(
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.template_id.is_not(None),
                PerformanceCycle.deleted_at.is_(None),
            )
            .group_by(PerformanceCycle.template_id)
        ).all()
        return {tid: int(n) for tid, n in rows if tid is not None}

    def cycle_count(self, company_id: uuid.UUID, template_id: uuid.UUID) -> int:
        return int(
            self.db.scalar(
                select(func.count(PerformanceCycle.id)).where(
                    PerformanceCycle.company_id == company_id,
                    PerformanceCycle.template_id == template_id,
                    PerformanceCycle.deleted_at.is_(None),
                )
            )
            or 0
        )

    # Template children (sections, levels, bands, weights) -----------------

    def list_children(
        self, model: type[Child], template_id: uuid.UUID, order_by: object | None = None
    ) -> list[Child]:
        stmt = select(model).where(model.template_id == template_id)
        if order_by is not None:
            stmt = stmt.order_by(order_by)  # type: ignore[arg-type]
        return list(self.db.scalars(stmt).all())

    def delete_children(self, model: type[Child], template_id: uuid.UUID) -> None:
        for row in self.list_children(model, template_id):
            self.db.delete(row)
        self.db.flush()

    # Generic -----------------------------------------------------------------

    def add(self, row: object) -> None:
        self.db.add(row)

    def delete(self, row: object) -> None:
        self.db.delete(row)

    def flush(self) -> None:
        self.db.flush()

    # Multi-rater types --------------------------------------------------------

    def list_multi_rater_types(self, company_id: uuid.UUID) -> list[MultiRaterType]:
        return list(
            self.db.scalars(
                select(MultiRaterType)
                .where(
                    MultiRaterType.company_id == company_id,
                    MultiRaterType.deleted_at.is_(None),
                )
                .order_by(MultiRaterType.display_order.asc())
            ).all()
        )

    def get_multi_rater_type(
        self, company_id: uuid.UUID, type_id: uuid.UUID
    ) -> MultiRaterType | None:
        return self.db.scalar(
            select(MultiRaterType).where(
                MultiRaterType.id == type_id,
                MultiRaterType.company_id == company_id,
                MultiRaterType.deleted_at.is_(None),
            )
        )

    # Raters --------------------------------------------------------------------

    def list_raters(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[ReviewRater]:
        return list(
            self.db.scalars(
                select(ReviewRater).where(
                    ReviewRater.company_id == company_id,
                    ReviewRater.cycle_id == cycle_id,
                    ReviewRater.employee_id == employee_id,
                    ReviewRater.deleted_at.is_(None),
                )
            ).all()
        )

    def get_rater(self, company_id: uuid.UUID, rater_id: uuid.UUID) -> ReviewRater | None:
        return self.db.scalar(
            select(ReviewRater).where(
                ReviewRater.id == rater_id,
                ReviewRater.company_id == company_id,
                ReviewRater.deleted_at.is_(None),
            )
        )

    # Cycles and employees ------------------------------------------------------

    def get_cycle(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> PerformanceCycle | None:
        return self.db.scalar(
            select(PerformanceCycle).where(
                PerformanceCycle.id == cycle_id,
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
            )
        )

    def latest_cycle(self, company_id: uuid.UUID) -> PerformanceCycle | None:
        return self.db.scalar(
            select(PerformanceCycle)
            .where(
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
            )
            .order_by(PerformanceCycle.created_at.desc())
            .limit(1)
        )

    def employee_for_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.user_id == user_id,
                Employee.deleted_at.is_(None),
            )
        )

    def get_employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.id == employee_id,
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
            )
        )
