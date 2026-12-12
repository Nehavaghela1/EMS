import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, paginate
from app.modules.performance.models import (
    CycleStatus,
    PerformanceCycle,
    PerformanceGoal,
    PerformanceGoalProgressHistory,
    PerformancePIP,
    PerformancePIPCheckIn,
    PerformanceReview,
    PerformanceSummary,
    ReviewerRole,
    SeparationDecision,
)


class PerformanceCycleRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, cycle_id: uuid.UUID, company_id: uuid.UUID) -> PerformanceCycle | None:
        return self.db.scalar(
            select(PerformanceCycle).where(
                PerformanceCycle.id == cycle_id,
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
            )
        )

    def get_active_cycle(self, company_id: uuid.UUID) -> PerformanceCycle | None:
        return self.db.scalar(
            select(PerformanceCycle).where(
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.status == CycleStatus.active,
                PerformanceCycle.deleted_at.is_(None),
            )
        )

    def active_cycles(self, company_id: uuid.UUID) -> list[PerformanceCycle]:
        """10.3: every active cycle, the most recently started first."""
        return list(
            self.db.scalars(
                select(PerformanceCycle)
                .where(
                    PerformanceCycle.company_id == company_id,
                    PerformanceCycle.status == CycleStatus.active,
                    PerformanceCycle.deleted_at.is_(None),
                )
                .order_by(PerformanceCycle.start_date.desc(), PerformanceCycle.id)
            ).all()
        )

    def overlapping_cycles(
        self,
        company_id: uuid.UUID,
        start_date: date,
        end_date: date,
        exclude_id: uuid.UUID | None = None,
    ) -> list[PerformanceCycle]:
        """10.3: every cycle whose dates overlap the given ones."""
        stmt = select(PerformanceCycle).where(
            PerformanceCycle.company_id == company_id,
            PerformanceCycle.deleted_at.is_(None),
            PerformanceCycle.start_date <= end_date,
            PerformanceCycle.end_date >= start_date,
        )
        if exclude_id is not None:
            stmt = stmt.where(PerformanceCycle.id != exclude_id)
        return list(self.db.scalars(stmt.order_by(PerformanceCycle.start_date)).all())

    def get_overlapping_cycle(
        self,
        company_id: uuid.UUID,
        start_date: date,
        end_date: date,
        exclude_id: uuid.UUID | None = None,
    ) -> PerformanceCycle | None:
        stmt = select(PerformanceCycle).where(
            PerformanceCycle.company_id == company_id,
            PerformanceCycle.deleted_at.is_(None),
            PerformanceCycle.start_date <= end_date,
            PerformanceCycle.end_date >= start_date,
        )
        if exclude_id is not None:
            stmt = stmt.where(PerformanceCycle.id != exclude_id)
        return self.db.scalar(stmt)

    def list_cycles(
        self, company_id: uuid.UUID, page_params: PageParams, status: CycleStatus | None = None
    ) -> tuple[list[PerformanceCycle], int, int]:
        stmt = (
            select(PerformanceCycle)
            .where(
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
            )
            .order_by(PerformanceCycle.created_at.desc())
        )

        if status is not None:
            stmt = stmt.where(PerformanceCycle.status == status)

        return paginate(self.db, stmt, page_params)

    def create(self, **kwargs) -> PerformanceCycle:
        cycle = PerformanceCycle(**kwargs)
        self.db.add(cycle)
        self.db.flush()
        return cycle

    def update(self, cycle: PerformanceCycle, **kwargs) -> PerformanceCycle:
        for key, value in kwargs.items():
            setattr(cycle, key, value)
        self.db.flush()
        return cycle


class PerformanceGoalRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, goal_id: uuid.UUID, company_id: uuid.UUID) -> PerformanceGoal | None:
        return self.db.scalar(
            select(PerformanceGoal).where(
                PerformanceGoal.id == goal_id,
                PerformanceGoal.company_id == company_id,
                PerformanceGoal.deleted_at.is_(None),
            )
        )

    def list_by_employee_and_cycle(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, cycle_id: uuid.UUID
    ) -> list[PerformanceGoal]:
        return list(
            self.db.scalars(
                select(PerformanceGoal).where(
                    PerformanceGoal.company_id == company_id,
                    PerformanceGoal.employee_id == employee_id,
                    PerformanceGoal.cycle_id == cycle_id,
                    PerformanceGoal.deleted_at.is_(None),
                )
            ).all()
        )

    def create(self, **kwargs) -> PerformanceGoal:
        goal = PerformanceGoal(**kwargs)
        self.db.add(goal)
        self.db.flush()
        return goal

    def update(self, goal: PerformanceGoal, **kwargs) -> PerformanceGoal:
        for key, value in kwargs.items():
            setattr(goal, key, value)
        self.db.flush()
        return goal

    def add_progress_history(
        self,
        company_id: uuid.UUID,
        goal_id: uuid.UUID,
        updated_by_id: uuid.UUID,
        old_progress: int,
        new_progress: int,
        notes: str | None = None,
    ) -> PerformanceGoalProgressHistory:
        hist = PerformanceGoalProgressHistory(
            company_id=company_id,
            goal_id=goal_id,
            updated_by_id=updated_by_id,
            old_progress=old_progress,
            new_progress=new_progress,
            notes=notes,
        )
        self.db.add(hist)
        self.db.flush()
        return hist

    def get_progress_history(
        self, company_id: uuid.UUID, goal_id: uuid.UUID
    ) -> list[PerformanceGoalProgressHistory]:
        return list(
            self.db.scalars(
                select(PerformanceGoalProgressHistory)
                .where(
                    PerformanceGoalProgressHistory.company_id == company_id,
                    PerformanceGoalProgressHistory.goal_id == goal_id,
                    PerformanceGoalProgressHistory.deleted_at.is_(None),
                )
                .order_by(PerformanceGoalProgressHistory.created_at.asc())
            ).all()
        )


class PerformanceReviewRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, review_id: uuid.UUID, company_id: uuid.UUID) -> PerformanceReview | None:
        return self.db.scalar(
            select(PerformanceReview).where(
                PerformanceReview.id == review_id,
                PerformanceReview.company_id == company_id,
                PerformanceReview.deleted_at.is_(None),
            )
        )

    def get_by_goal_and_role(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, reviewer_role: ReviewerRole
    ) -> PerformanceReview | None:
        return self.db.scalar(
            select(PerformanceReview).where(
                PerformanceReview.company_id == company_id,
                PerformanceReview.goal_id == goal_id,
                PerformanceReview.reviewer_role == reviewer_role,
                PerformanceReview.deleted_at.is_(None),
            )
        )

    def list_by_goal(self, company_id: uuid.UUID, goal_id: uuid.UUID) -> list[PerformanceReview]:
        return list(
            self.db.scalars(
                select(PerformanceReview).where(
                    PerformanceReview.company_id == company_id,
                    PerformanceReview.goal_id == goal_id,
                    PerformanceReview.deleted_at.is_(None),
                )
            ).all()
        )

    def create(self, **kwargs) -> PerformanceReview:
        review = PerformanceReview(**kwargs)
        self.db.add(review)
        self.db.flush()
        return review

    def update(self, review: PerformanceReview, **kwargs) -> PerformanceReview:
        for k, v in kwargs.items():
            setattr(review, k, v)
        self.db.flush()
        return review


class PerformanceSummaryRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_employee_and_cycle(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, cycle_id: uuid.UUID
    ) -> PerformanceSummary | None:
        return self.db.scalar(
            select(PerformanceSummary).where(
                PerformanceSummary.company_id == company_id,
                PerformanceSummary.employee_id == employee_id,
                PerformanceSummary.cycle_id == cycle_id,
                PerformanceSummary.deleted_at.is_(None),
            )
        )

    def create(self, **kwargs) -> PerformanceSummary:
        summary = PerformanceSummary(**kwargs)
        self.db.add(summary)
        self.db.flush()
        return summary

    def list_summaries(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, page_params: PageParams
    ) -> tuple[list[PerformanceSummary], int, int]:
        stmt = (
            select(PerformanceSummary)
            .where(
                PerformanceSummary.company_id == company_id,
                PerformanceSummary.cycle_id == cycle_id,
                PerformanceSummary.deleted_at.is_(None),
            )
            .order_by(PerformanceSummary.created_at.desc())
        )
        return paginate(self.db, stmt, page_params)


class PerformancePIPRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, pip_id: uuid.UUID, company_id: uuid.UUID) -> PerformancePIP | None:
        return self.db.scalar(
            select(PerformancePIP).where(
                PerformancePIP.id == pip_id,
                PerformancePIP.company_id == company_id,
                PerformancePIP.deleted_at.is_(None),
            )
        )

    def list_pips(
        self, company_id: uuid.UUID, employee_id: uuid.UUID | None = None, status: str | None = None
    ) -> list[PerformancePIP]:
        stmt = (
            select(PerformancePIP)
            .where(
                PerformancePIP.company_id == company_id,
                PerformancePIP.deleted_at.is_(None),
            )
            .order_by(PerformancePIP.created_at.desc())
        )

        if employee_id is not None:
            stmt = stmt.where(PerformancePIP.employee_id == employee_id)
        if status is not None:
            stmt = stmt.where(PerformancePIP.status == status)

        return list(self.db.scalars(stmt).all())

    def get_active_pip_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> PerformancePIP | None:
        return self.db.scalar(
            select(PerformancePIP).where(
                PerformancePIP.company_id == company_id,
                PerformancePIP.employee_id == employee_id,
                PerformancePIP.status.in_(["active", "extended"]),
                PerformancePIP.deleted_at.is_(None),
            )
        )

    def get_open_pip_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> PerformancePIP | None:
        return self.db.scalar(
            select(PerformancePIP).where(
                PerformancePIP.company_id == company_id,
                PerformancePIP.employee_id == employee_id,
                PerformancePIP.status.in_(["draft", "active", "extended"]),
                PerformancePIP.deleted_at.is_(None),
            )
        )

    def create(self, **kwargs) -> PerformancePIP:
        pip = PerformancePIP(**kwargs)
        self.db.add(pip)
        self.db.flush()
        return pip

    def update(self, pip: PerformancePIP, **kwargs) -> PerformancePIP:
        for k, v in kwargs.items():
            setattr(pip, k, v)
        self.db.flush()
        return pip

    def create_checkin(self, **kwargs) -> PerformancePIPCheckIn:
        checkin = PerformancePIPCheckIn(**kwargs)
        self.db.add(checkin)
        self.db.flush()
        return checkin

    def list_checkins(
        self, company_id: uuid.UUID, pip_id: uuid.UUID
    ) -> list[PerformancePIPCheckIn]:
        return list(
            self.db.scalars(
                select(PerformancePIPCheckIn)
                .where(
                    PerformancePIPCheckIn.company_id == company_id,
                    PerformancePIPCheckIn.pip_id == pip_id,
                    PerformancePIPCheckIn.deleted_at.is_(None),
                )
                .order_by(PerformancePIPCheckIn.created_at.asc())
            ).all()
        )

    def create_decision(self, **kwargs) -> SeparationDecision:
        decision = SeparationDecision(**kwargs)
        self.db.add(decision)
        self.db.flush()
        return decision

    def get_decision_by_pip_id(
        self, company_id: uuid.UUID, pip_id: uuid.UUID
    ) -> SeparationDecision | None:
        return self.db.scalar(
            select(SeparationDecision).where(
                SeparationDecision.company_id == company_id,
                SeparationDecision.pip_id == pip_id,
                SeparationDecision.deleted_at.is_(None),
            )
        )
