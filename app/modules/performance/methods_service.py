"""Service for Parts B, C, F, G (Feedback, Per-Employee Overview, My Data, Extensions)."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.core.time import utcnow
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.performance.models import (
    AppraisalReviewExtension,
    CycleMember,
    CycleReviewer,
    EmployeeSkill,
    PerformanceCycle,
    PerformanceFeedback,
    PerformanceGoal,
    PerformanceKRA,
    PerformanceSkill,
    PerformanceSummary,
)
from app.modules.performance.skills_service import compute_potential_pct
from app.modules.platform.service import AuditService

FeedbackType = Literal["reporting_manager", "peer", "360"]


def feedback_reach_allows(
    *,
    reach_setting: str,
    feedback_type: str,
    giver_department_id: uuid.UUID | None,
    recipient_department_id: uuid.UUID | None,
    giver_is_reporting_manager: bool,
) -> bool:
    """Pure feedback reach check (mutation-tested).

    The reach setting bounds even 360: if ``reach_setting == "department"``,
    both giver and recipient must be in the same non-null department (unless
    the giver is the recipient's reporting manager).
    """
    if feedback_type == "reporting_manager" and not giver_is_reporting_manager:
        return False
    if reach_setting == "department":
        if giver_is_reporting_manager:
            return True
        if giver_department_id is None or recipient_department_id is None:
            return False
        return giver_department_id == recipient_department_id
    return True


class FeedbackCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient_id: uuid.UUID
    feedback_type: FeedbackType
    category: str = Field(min_length=1, max_length=60)
    comment: str = Field(min_length=1, max_length=4000)
    is_anonymous: bool = False


class FeedbackOut(BaseModel):
    id: uuid.UUID
    recipient_id: uuid.UUID
    feedback_type: str
    category: str
    comment: str
    is_anonymous: bool
    created_at: datetime
    giver_id: uuid.UUID | None = None
    giver_name: str | None = None

    @model_serializer(mode="wrap")
    def _omit_anonymous_giver(self, handler: Any) -> dict[str, Any]:
        data = handler(self)
        if self.is_anonymous:
            data.pop("giver_id", None)
            data.pop("giver_name", None)
        return data


class ReviewExtensionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requested_deadline: date
    reason: str = Field(min_length=3, max_length=2000)


class ReviewExtensionDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    decision_note: str | None = Field(default=None, max_length=2000)


class ReviewExtensionOut(BaseModel):
    id: uuid.UUID
    cycle_id: uuid.UUID
    requested_by: uuid.UUID
    requested_deadline: date
    reason: str
    status: str
    reviewed_at: datetime | None
    decision_note: str | None


class AppraisalTabVisibilityOut(BaseModel):
    visible: bool
    is_reviewer: bool
    is_hike_appraiser: bool
    is_multi_rater: bool
    can_select_multi_raters: bool


class EmployeeOverviewOut(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    potential_pct: str
    goals: list[dict[str, Any]]
    kras: list[dict[str, Any]]
    skills: list[dict[str, Any]]
    feedbacks: list[FeedbackOut]
    summaries: list[dict[str, Any]]


class MethodsService:
    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    def give_feedback(
        self,
        company_id: uuid.UUID,
        data: FeedbackCreateIn,
        actor: User,
        *,
        reach_setting: str = "organization",
        anonymity_allowed: bool = True,
    ) -> FeedbackOut:
        recipient = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id, Employee.id == data.recipient_id
            )
        )
        if recipient is None:
            raise NotFoundError("Recipient employee not found.")
        giver = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id, Employee.user_id == actor.id
            )
        )
        if giver is None:
            raise NotFoundError("Giver employee profile not found.")
        if data.is_anonymous and not anonymity_allowed:
            raise ConflictError("Anonymous feedback is disabled by the administrator.")
        allowed = feedback_reach_allows(
            reach_setting=reach_setting,
            feedback_type=data.feedback_type,
            giver_department_id=giver.department_id,
            recipient_department_id=recipient.department_id,
            giver_is_reporting_manager=(recipient.reporting_manager_id == giver.id),
        )
        if not allowed:
            raise ConflictError("Feedback reach setting does not allow this feedback.")

        fb = PerformanceFeedback(
            company_id=company_id,
            recipient_id=recipient.id,
            giver_id=giver.id,
            feedback_type=data.feedback_type,
            category=data.category.strip(),
            comment=data.comment.strip(),
            is_anonymous=data.is_anonymous,
        )
        self.db.add(fb)
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=None if data.is_anonymous else actor,
            action="PERFORMANCE_FEEDBACK_GIVEN",
            entity_type="performance_feedback",
            entity_id=fb.id,
            details={"recipient_id": str(recipient.id), "is_anonymous": data.is_anonymous},
        )
        self.db.commit()
        self.db.refresh(fb)
        return FeedbackOut(
            id=fb.id,
            recipient_id=fb.recipient_id,
            feedback_type=fb.feedback_type,
            category=fb.category,
            comment=fb.comment,
            is_anonymous=fb.is_anonymous,
            created_at=fb.created_at,
            giver_id=None if fb.is_anonymous else fb.giver_id,
            giver_name=(
                None
                if fb.is_anonymous
                else f"{giver.first_name} {giver.last_name or ''}".strip()
            ),
        )

    def list_feedback_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[FeedbackOut]:
        rows = self.db.scalars(
            select(PerformanceFeedback)
            .where(
                PerformanceFeedback.company_id == company_id,
                PerformanceFeedback.recipient_id == employee_id,
            )
            .order_by(PerformanceFeedback.created_at.desc())
        ).all()
        giver_ids = [r.giver_id for r in rows if not r.is_anonymous]
        emps = (
            {
                e.id: f"{e.first_name} {e.last_name or ''}".strip()
                for e in self.db.scalars(
                    select(Employee).where(
                        Employee.company_id == company_id, Employee.id.in_(giver_ids)
                    )
                ).all()
            }
            if giver_ids
            else {}
        )
        return [
            FeedbackOut(
                id=r.id,
                recipient_id=r.recipient_id,
                feedback_type=r.feedback_type,
                category=r.category,
                comment=r.comment,
                is_anonymous=r.is_anonymous,
                created_at=r.created_at,
                giver_id=None if r.is_anonymous else r.giver_id,
                giver_name=None if r.is_anonymous else emps.get(r.giver_id),
            )
            for r in rows
        ]

    def employee_overview(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> EmployeeOverviewOut:
        emp = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id, Employee.id == employee_id
            )
        )
        if emp is None:
            raise NotFoundError("Employee not found.")
        role_str = actor.role.value if hasattr(actor.role, "value") else str(actor.role)
        if role_str == "manager":
            me = self.db.scalar(
                select(Employee).where(
                    Employee.company_id == company_id, Employee.user_id == actor.id
                )
            )
            if me is None or (emp.reporting_manager_id != me.id and emp.id != me.id):
                raise NotFoundError("Employee not found.")

        goals = self.db.scalars(
            select(PerformanceGoal).where(
                PerformanceGoal.company_id == company_id,
                PerformanceGoal.employee_id == employee_id,
            )
        ).all()
        kras = self.db.scalars(
            select(PerformanceKRA).where(
                PerformanceKRA.company_id == company_id, PerformanceKRA.is_active.is_(True)
            )
        ).all()
        skills_rows = self.db.scalars(
            select(EmployeeSkill).where(
                EmployeeSkill.company_id == company_id,
                EmployeeSkill.employee_id == employee_id,
                EmployeeSkill.is_active.is_(True),
            )
        ).all()
        skill_names = {
            s.id: s.name
            for s in self.db.scalars(
                select(PerformanceSkill).where(PerformanceSkill.company_id == company_id)
            ).all()
        }
        potential = compute_potential_pct([s.level for s in skills_rows])
        summaries = self.db.scalars(
            select(PerformanceSummary).where(
                PerformanceSummary.company_id == company_id,
                PerformanceSummary.employee_id == employee_id,
            )
        ).all()
        return EmployeeOverviewOut(
            employee_id=emp.id,
            employee_name=f"{emp.first_name} {emp.last_name or ''}".strip(),
            potential_pct=str(potential),
            goals=[
                {"id": str(g.id), "title": g.title, "progress": g.progress} for g in goals
            ],
            kras=[{"id": str(k.id), "title": k.title} for k in kras],
            skills=[
                {
                    "id": str(s.id),
                    "skill_id": str(s.skill_id),
                    "name": skill_names.get(s.skill_id, "Unknown"),
                    "level": s.level,
                }
                for s in skills_rows
            ],
            feedbacks=self.list_feedback_for_employee(company_id, employee_id),
            summaries=[
                {"id": str(sm.id), "summary": getattr(sm, "summary", "")} for sm in summaries
            ],
        )

    def appraisal_tab_visibility(
        self, company_id: uuid.UUID, actor: User
    ) -> AppraisalTabVisibilityOut:
        me = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id, Employee.user_id == actor.id
            )
        )
        if me is None:
            return AppraisalTabVisibilityOut(
                visible=False,
                is_reviewer=False,
                is_hike_appraiser=False,
                is_multi_rater=False,
                can_select_multi_raters=False,
            )
        is_reviewer = (
            self.db.scalar(
                select(CycleReviewer.id).where(
                    CycleReviewer.company_id == company_id,
                    CycleReviewer.cycle_id.isnot(None),
                    CycleReviewer.employee_id == me.id,
                )
            )
            is not None
        )
        is_hike_appraiser = (
            self.db.scalar(
                select(CycleMember.id).where(
                    CycleMember.company_id == company_id,
                    CycleMember.employee_id == me.id,
                )
            )
            is not None
            and is_reviewer
        )
        is_multi_rater = False
        can_select = actor.role.value in ("hr_admin", "owner", "super_admin")
        visible = is_reviewer or is_hike_appraiser or is_multi_rater or can_select
        return AppraisalTabVisibilityOut(
            visible=visible,
            is_reviewer=is_reviewer,
            is_hike_appraiser=is_hike_appraiser,
            is_multi_rater=is_multi_rater,
            can_select_multi_raters=can_select,
        )

    def request_review_extension(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        data: ReviewExtensionIn,
        actor: User,
    ) -> ReviewExtensionOut:
        cycle = self.db.scalar(
            select(PerformanceCycle).where(
                PerformanceCycle.company_id == company_id, PerformanceCycle.id == cycle_id
            )
        )
        if cycle is None:
            raise NotFoundError("Appraisal cycle not found.")
        me = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id, Employee.user_id == actor.id
            )
        )
        if me is None:
            raise NotFoundError("Employee profile not found.")
        ext = AppraisalReviewExtension(
            company_id=company_id,
            cycle_id=cycle.id,
            requested_by=me.id,
            requested_deadline=data.requested_deadline,
            reason=data.reason.strip(),
            status="pending",
        )
        self.db.add(ext)
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="APPRAISAL_EXTENSION_REQUESTED",
            entity_type="appraisal_review_extension",
            entity_id=ext.id,
            details={"cycle_id": str(cycle.id)},
        )
        self.db.commit()
        self.db.refresh(ext)
        return ReviewExtensionOut(
            id=ext.id,
            cycle_id=ext.cycle_id,
            requested_by=ext.requested_by,
            requested_deadline=ext.requested_deadline,
            reason=ext.reason,
            status=ext.status,
            reviewed_at=ext.reviewed_at,
            decision_note=ext.decision_note,
        )

    def decide_review_extension(
        self,
        company_id: uuid.UUID,
        extension_id: uuid.UUID,
        data: ReviewExtensionDecisionIn,
        actor: User,
    ) -> ReviewExtensionOut:
        ext = self.db.scalar(
            select(AppraisalReviewExtension).where(
                AppraisalReviewExtension.company_id == company_id,
                AppraisalReviewExtension.id == extension_id,
            )
        )
        if ext is None:
            raise NotFoundError("Review extension not found.")
        if ext.status != "pending":
            raise ConflictError("This extension request has already been decided.")
        ext.status = data.decision
        ext.reviewed_by = actor.id
        ext.reviewed_at = utcnow()
        ext.decision_note = data.decision_note
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="APPRAISAL_EXTENSION_DECIDED",
            entity_type="appraisal_review_extension",
            entity_id=ext.id,
            details={"decision": data.decision},
        )
        self.db.commit()
        self.db.refresh(ext)
        return ReviewExtensionOut(
            id=ext.id,
            cycle_id=ext.cycle_id,
            requested_by=ext.requested_by,
            requested_deadline=ext.requested_deadline,
            reason=ext.reason,
            status=ext.status,
            reviewed_at=ext.reviewed_at,
            decision_note=ext.decision_note,
        )
