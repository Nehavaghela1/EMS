"""Database queries for running an appraisal cycle (package 10).

Queries only: no business rules, no HTTP, never commits (Spec 6.7). Every query
filters on company_id as the second layer behind RLS.
"""

import uuid
from collections.abc import Iterable
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.modules.hr.models import Department, Employee, EmployeeCustomField
from app.modules.identity.models import User
from app.modules.payroll.models import EmployeeSalary
from app.modules.performance.models import (
    AppraisalForm,
    AppraisalTemplate,
    AppraisalTemplateReviewerLevel,
    AppraisalTemplateSection,
    AppraisalTemplateWeight,
    CycleHike,
    CycleMember,
    CycleReviewer,
    MultiRaterType,
    PerformanceCompetency,
    PerformanceCycle,
    PerformanceCycleQuestion,
    PerformanceGoal,
    PerformanceKRA,
    RatingBand,
    ReviewRater,
)


class CycleRunRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, row: object) -> None:
        self.db.add(row)

    def delete(self, row: object) -> None:
        self.db.delete(row)

    def flush(self) -> None:
        self.db.flush()

    # --- cycles and templates ----------------------------------------------------

    def get_cycle(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> PerformanceCycle | None:
        return self.db.scalar(
            select(PerformanceCycle).where(
                PerformanceCycle.id == cycle_id,
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
                PerformanceCycle.config.is_not(None),
            )
        )

    def get_cycle_for_update(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID
    ) -> PerformanceCycle | None:
        return self.db.scalar(
            select(PerformanceCycle)
            .where(
                PerformanceCycle.id == cycle_id,
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
                PerformanceCycle.config.is_not(None),
            )
            .with_for_update()
        )

    def list_cycles(self, company_id: uuid.UUID) -> list[PerformanceCycle]:
        return list(
            self.db.scalars(
                select(PerformanceCycle)
                .where(
                    PerformanceCycle.company_id == company_id,
                    PerformanceCycle.deleted_at.is_(None),
                    PerformanceCycle.config.is_not(None),
                )
                .order_by(PerformanceCycle.created_at.desc())
            )
        )

    def cycles_due_for_hike_push(self, now: object) -> list[PerformanceCycle]:
        return list(
            self.db.scalars(
                select(PerformanceCycle).where(
                    PerformanceCycle.deleted_at.is_(None),
                    PerformanceCycle.hike_push_at.is_not(None),
                    PerformanceCycle.hike_push_at <= now,
                    PerformanceCycle.hike_pushed_at.is_(None),
                    PerformanceCycle.started_at.is_not(None),
                )
            )
        )

    def cycles_unpublished_started(self) -> list[PerformanceCycle]:
        """Package 25: candidates for automatic publishing (all companies; the
        scheduler binds as platform)."""
        return list(
            self.db.scalars(
                select(PerformanceCycle).where(
                    PerformanceCycle.deleted_at.is_(None),
                    PerformanceCycle.started_at.is_not(None),
                    PerformanceCycle.published_at.is_(None),
                )
            )
        )

    def multi_rater_types(self, company_id: uuid.UUID) -> list[MultiRaterType]:
        return list(
            self.db.scalars(
                select(MultiRaterType)
                .where(
                    MultiRaterType.company_id == company_id,
                    MultiRaterType.deleted_at.is_(None),
                )
                .order_by(MultiRaterType.display_order.asc(), MultiRaterType.name.asc())
            )
        )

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

    def template_sections(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> list[AppraisalTemplateSection]:
        return list(
            self.db.scalars(
                select(AppraisalTemplateSection)
                .where(
                    AppraisalTemplateSection.company_id == company_id,
                    AppraisalTemplateSection.template_id == template_id,
                    AppraisalTemplateSection.deleted_at.is_(None),
                )
                .order_by(AppraisalTemplateSection.display_order)
            )
        )

    def template_levels(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> list[AppraisalTemplateReviewerLevel]:
        return list(
            self.db.scalars(
                select(AppraisalTemplateReviewerLevel)
                .where(
                    AppraisalTemplateReviewerLevel.company_id == company_id,
                    AppraisalTemplateReviewerLevel.template_id == template_id,
                    AppraisalTemplateReviewerLevel.deleted_at.is_(None),
                )
                .order_by(AppraisalTemplateReviewerLevel.level_order)
            )
        )

    def template_weights(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> list[AppraisalTemplateWeight]:
        return list(
            self.db.scalars(
                select(AppraisalTemplateWeight).where(
                    AppraisalTemplateWeight.company_id == company_id,
                    AppraisalTemplateWeight.template_id == template_id,
                    AppraisalTemplateWeight.deleted_at.is_(None),
                )
            )
        )

    def template_bands(self, company_id: uuid.UUID, template_id: uuid.UUID) -> list[RatingBand]:
        return list(
            self.db.scalars(
                select(RatingBand)
                .where(
                    RatingBand.company_id == company_id,
                    RatingBand.template_id == template_id,
                    RatingBand.deleted_at.is_(None),
                )
                .order_by(RatingBand.display_order, RatingBand.min_score)
            )
        )

    # --- employees ----------------------------------------------------------------

    def active_employees(self, company_id: uuid.UUID) -> list[Employee]:
        return list(
            self.db.scalars(
                select(Employee)
                .options(selectinload(Employee.custom_values))
                .where(
                    Employee.company_id == company_id,
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
                .order_by(Employee.first_name, Employee.employee_code)
            )
        )

    def employees_by_ids(
        self, company_id: uuid.UUID, ids: Iterable[uuid.UUID]
    ) -> dict[uuid.UUID, Employee]:
        id_list = list(set(ids))
        if not id_list:
            return {}
        rows = self.db.scalars(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.id.in_(id_list),
                Employee.deleted_at.is_(None),
            )
        )
        return {e.id: e for e in rows}

    def get_employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.id == employee_id,
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.is_active.is_(True),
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

    def user_roles(
        self, company_id: uuid.UUID, user_ids: Iterable[uuid.UUID]
    ) -> dict[uuid.UUID, str]:
        id_list = [u for u in set(user_ids) if u is not None]
        if not id_list:
            return {}
        rows = self.db.execute(
            select(User.id, User.role).where(User.company_id == company_id, User.id.in_(id_list))
        )
        return {uid: (role.value if hasattr(role, "value") else str(role)) for uid, role in rows}

    def get_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> User | None:
        return self.db.scalar(select(User).where(User.id == user_id, User.company_id == company_id))

    def department_head(self, company_id: uuid.UUID, department_id: uuid.UUID) -> uuid.UUID | None:
        return self.db.scalar(
            select(Department.head_employee_id).where(
                Department.id == department_id,
                Department.company_id == company_id,
                Department.deleted_at.is_(None),
            )
        )

    def custom_date_fields(self, company_id: uuid.UUID) -> list[EmployeeCustomField]:
        return list(
            self.db.scalars(
                select(EmployeeCustomField)
                .where(
                    EmployeeCustomField.company_id == company_id,
                    EmployeeCustomField.field_type == "date",
                    EmployeeCustomField.is_active.is_(True),
                    EmployeeCustomField.deleted_at.is_(None),
                )
                .order_by(EmployeeCustomField.display_order)
            )
        )

    def current_salaries(
        self, company_id: uuid.UUID, employee_ids: Iterable[uuid.UUID], on: date
    ) -> dict[uuid.UUID, EmployeeSalary]:
        id_list = list(set(employee_ids))
        if not id_list:
            return {}
        rows = self.db.scalars(
            select(EmployeeSalary).where(
                EmployeeSalary.company_id == company_id,
                EmployeeSalary.employee_id.in_(id_list),
                EmployeeSalary.deleted_at.is_(None),
                EmployeeSalary.effective_from <= on,
                (EmployeeSalary.effective_to.is_(None)) | (EmployeeSalary.effective_to >= on),
            )
        )
        return {s.employee_id: s for s in rows}

    # --- form items ---------------------------------------------------------------

    def active_kras(self, company_id: uuid.UUID) -> list[PerformanceKRA]:
        return list(
            self.db.scalars(
                select(PerformanceKRA)
                .where(
                    PerformanceKRA.company_id == company_id,
                    PerformanceKRA.is_active.is_(True),
                    PerformanceKRA.deleted_at.is_(None),
                )
                .order_by(PerformanceKRA.title)
            )
        )

    def active_competencies(self, company_id: uuid.UUID) -> list[PerformanceCompetency]:
        return list(
            self.db.scalars(
                select(PerformanceCompetency)
                .where(
                    PerformanceCompetency.company_id == company_id,
                    PerformanceCompetency.is_active.is_(True),
                    PerformanceCompetency.deleted_at.is_(None),
                )
                .order_by(PerformanceCompetency.name)
            )
        )

    def employee_goals(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[PerformanceGoal]:
        return list(
            self.db.scalars(
                select(PerformanceGoal)
                .where(
                    PerformanceGoal.company_id == company_id,
                    PerformanceGoal.cycle_id == cycle_id,
                    PerformanceGoal.employee_id == employee_id,
                    PerformanceGoal.deleted_at.is_(None),
                )
                .order_by(PerformanceGoal.created_at)
            )
        )

    def cycle_questions(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID
    ) -> list[PerformanceCycleQuestion]:
        return list(
            self.db.scalars(
                select(PerformanceCycleQuestion)
                .where(
                    PerformanceCycleQuestion.company_id == company_id,
                    PerformanceCycleQuestion.cycle_id == cycle_id,
                    PerformanceCycleQuestion.deleted_at.is_(None),
                )
                .order_by(PerformanceCycleQuestion.display_order)
            )
        )

    # --- roster, reviewers, raters ------------------------------------------------

    def members(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[CycleMember]:
        return list(
            self.db.scalars(
                select(CycleMember).where(
                    CycleMember.company_id == company_id,
                    CycleMember.cycle_id == cycle_id,
                    CycleMember.deleted_at.is_(None),
                )
            )
        )

    def member(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> CycleMember | None:
        return self.db.scalar(
            select(CycleMember).where(
                CycleMember.company_id == company_id,
                CycleMember.cycle_id == cycle_id,
                CycleMember.employee_id == employee_id,
                CycleMember.deleted_at.is_(None),
            )
        )

    def reviewers(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[CycleReviewer]:
        return list(
            self.db.scalars(
                select(CycleReviewer)
                .where(
                    CycleReviewer.company_id == company_id,
                    CycleReviewer.cycle_id == cycle_id,
                    CycleReviewer.deleted_at.is_(None),
                )
                .order_by(CycleReviewer.employee_id, CycleReviewer.level_order)
            )
        )

    def reviewer_rows_for(
        self, company_id: uuid.UUID, reviewer_employee_id: uuid.UUID
    ) -> list[CycleReviewer]:
        return list(
            self.db.scalars(
                select(CycleReviewer).where(
                    CycleReviewer.company_id == company_id,
                    CycleReviewer.reviewer_employee_id == reviewer_employee_id,
                    CycleReviewer.deleted_at.is_(None),
                )
            )
        )

    def raters(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[ReviewRater]:
        return list(
            self.db.scalars(
                select(ReviewRater).where(
                    ReviewRater.company_id == company_id,
                    ReviewRater.cycle_id == cycle_id,
                    ReviewRater.deleted_at.is_(None),
                )
            )
        )

    def rater_rows_for(
        self, company_id: uuid.UUID, rater_employee_id: uuid.UUID
    ) -> list[ReviewRater]:
        return list(
            self.db.scalars(
                select(ReviewRater).where(
                    ReviewRater.company_id == company_id,
                    ReviewRater.rater_id == rater_employee_id,
                    ReviewRater.deleted_at.is_(None),
                    ReviewRater.status != "declined",
                )
            )
        )

    # --- forms ----------------------------------------------------------------------

    def forms(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[AppraisalForm]:
        return list(
            self.db.scalars(
                select(AppraisalForm)
                .options(selectinload(AppraisalForm.entries))
                .where(
                    AppraisalForm.company_id == company_id,
                    AppraisalForm.cycle_id == cycle_id,
                    AppraisalForm.deleted_at.is_(None),
                )
            )
        )

    def forms_for_employee(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[AppraisalForm]:
        return list(
            self.db.scalars(
                select(AppraisalForm)
                .options(selectinload(AppraisalForm.entries))
                .where(
                    AppraisalForm.company_id == company_id,
                    AppraisalForm.cycle_id == cycle_id,
                    AppraisalForm.employee_id == employee_id,
                    AppraisalForm.deleted_at.is_(None),
                )
                .order_by(AppraisalForm.form_type, AppraisalForm.level_order)
            )
        )

    def form_by_author(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        employee_id: uuid.UUID,
        form_type: str,
        author_employee_id: uuid.UUID,
        level_order: int,
    ) -> AppraisalForm | None:
        return self.db.scalar(
            select(AppraisalForm)
            .options(selectinload(AppraisalForm.entries))
            .where(
                AppraisalForm.company_id == company_id,
                AppraisalForm.cycle_id == cycle_id,
                AppraisalForm.employee_id == employee_id,
                AppraisalForm.form_type == form_type,
                AppraisalForm.author_employee_id == author_employee_id,
                AppraisalForm.level_order == level_order,
                AppraisalForm.deleted_at.is_(None),
            )
        )

    def get_form(self, company_id: uuid.UUID, form_id: uuid.UUID) -> AppraisalForm | None:
        return self.db.scalar(
            select(AppraisalForm)
            .options(selectinload(AppraisalForm.entries))
            .where(
                AppraisalForm.id == form_id,
                AppraisalForm.company_id == company_id,
                AppraisalForm.deleted_at.is_(None),
            )
        )

    # --- hikes ----------------------------------------------------------------------

    def hikes(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[CycleHike]:
        return list(
            self.db.scalars(
                select(CycleHike).where(
                    CycleHike.company_id == company_id,
                    CycleHike.cycle_id == cycle_id,
                    CycleHike.deleted_at.is_(None),
                )
            )
        )

    def hike_for_update(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> CycleHike | None:
        return self.db.scalar(
            select(CycleHike)
            .where(
                CycleHike.company_id == company_id,
                CycleHike.cycle_id == cycle_id,
                CycleHike.employee_id == employee_id,
                CycleHike.deleted_at.is_(None),
            )
            .with_for_update()
        )
