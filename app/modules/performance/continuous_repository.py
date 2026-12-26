"""Repository for Continuous Review (Package 12 Part A). Never commits."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.performance.models import (
    ContinuousReviewCheckIn,
    ContinuousReviewExtension,
    ContinuousReviewProgram,
    PerformanceGoal,
    PerformanceKRA,
)


class ContinuousReviewRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_programs(self, company_id: uuid.UUID) -> list[ContinuousReviewProgram]:
        return list(
            self.db.scalars(
                select(ContinuousReviewProgram)
                .where(ContinuousReviewProgram.company_id == company_id)
                .order_by(ContinuousReviewProgram.created_at.desc())
            ).all()
        )

    def get_program(
        self, company_id: uuid.UUID, program_id: uuid.UUID
    ) -> ContinuousReviewProgram | None:
        return self.db.scalar(
            select(ContinuousReviewProgram).where(
                ContinuousReviewProgram.company_id == company_id,
                ContinuousReviewProgram.id == program_id,
            )
        )

    def add(self, obj: object) -> None:
        self.db.add(obj)

    def list_checkins(
        self,
        company_id: uuid.UUID,
        *,
        program_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
        reviewer_id: uuid.UUID | None = None,
    ) -> list[ContinuousReviewCheckIn]:
        stmt = select(ContinuousReviewCheckIn).where(
            ContinuousReviewCheckIn.company_id == company_id
        )
        if program_id is not None:
            stmt = stmt.where(ContinuousReviewCheckIn.program_id == program_id)
        if employee_id is not None:
            stmt = stmt.where(ContinuousReviewCheckIn.employee_id == employee_id)
        if reviewer_id is not None:
            stmt = stmt.where(ContinuousReviewCheckIn.reviewer_id == reviewer_id)
        return list(
            self.db.scalars(stmt.order_by(ContinuousReviewCheckIn.period_start.desc())).all()
        )

    def get_checkin(
        self, company_id: uuid.UUID, checkin_id: uuid.UUID
    ) -> ContinuousReviewCheckIn | None:
        return self.db.scalar(
            select(ContinuousReviewCheckIn).where(
                ContinuousReviewCheckIn.company_id == company_id,
                ContinuousReviewCheckIn.id == checkin_id,
            )
        )

    def active_employees(self, company_id: uuid.UUID) -> list[Employee]:
        return list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.is_active.is_(True),
                )
            ).all()
        )

    def employees_by_ids(
        self, company_id: uuid.UUID, ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, Employee]:
        if not ids:
            return {}
        rows = self.db.scalars(
            select(Employee).where(Employee.company_id == company_id, Employee.id.in_(ids))
        ).all()
        return {e.id: e for e in rows}

    def employee_by_id(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee | None:
        """Any status: a check-in of someone who has since left still resolves."""
        return self.db.scalar(
            select(Employee).where(Employee.company_id == company_id, Employee.id == employee_id)
        )

    def employee_for_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(Employee.company_id == company_id, Employee.user_id == user_id)
        )

    def live_goals_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[PerformanceGoal]:
        return list(
            self.db.scalars(
                select(PerformanceGoal)
                .where(
                    PerformanceGoal.company_id == company_id,
                    PerformanceGoal.employee_id == employee_id,
                )
                .order_by(PerformanceGoal.created_at.asc())
            ).all()
        )

    def live_kras(self, company_id: uuid.UUID) -> list[PerformanceKRA]:
        return list(
            self.db.scalars(
                select(PerformanceKRA)
                .where(
                    PerformanceKRA.company_id == company_id,
                    PerformanceKRA.is_active.is_(True),
                )
                .order_by(PerformanceKRA.title.asc())
            ).all()
        )

    def list_extensions(
        self, company_id: uuid.UUID, checkin_id: uuid.UUID | None = None
    ) -> list[ContinuousReviewExtension]:
        stmt = select(ContinuousReviewExtension).where(
            ContinuousReviewExtension.company_id == company_id
        )
        if checkin_id is not None:
            stmt = stmt.where(ContinuousReviewExtension.checkin_id == checkin_id)
        return list(
            self.db.scalars(stmt.order_by(ContinuousReviewExtension.created_at.desc())).all()
        )

    def get_extension(
        self, company_id: uuid.UUID, extension_id: uuid.UUID
    ) -> ContinuousReviewExtension | None:
        return self.db.scalar(
            select(ContinuousReviewExtension).where(
                ContinuousReviewExtension.company_id == company_id,
                ContinuousReviewExtension.id == extension_id,
            )
        )
