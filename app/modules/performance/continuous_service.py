"""Service for Continuous Review (Package 12 Part A, D9, spec §9)."""

import uuid
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.performance.continuous_repository import ContinuousReviewRepository
from app.modules.performance.continuous_schemas import (
    CheckInGenerateIn,
    CheckInOut,
    ExtensionDecisionIn,
    ExtensionOut,
    ExtensionRequestIn,
    LiveGoalOut,
    LiveKRAOut,
    ProgramCreate,
    ProgramOut,
    ReviewerSubmitIn,
    SelfReviewSubmitIn,
)
from app.modules.performance.models import (
    ContinuousReviewCheckIn,
    ContinuousReviewExtension,
    ContinuousReviewProgram,
)
from app.modules.platform.service import AuditService


def _emp_name(emp: Employee | None) -> str:
    if emp is None:
        return "Unknown"
    return f"{emp.first_name} {emp.last_name or ''}".strip()


def compute_period_window(
    frequency: str, custom_interval_days: int | None, ref: date
) -> tuple[date, date]:
    """Compute (period_start, period_end) for a recurring frequency."""
    if frequency == "weekly":
        start = ref - timedelta(days=ref.weekday())
        return start, start + timedelta(days=6)
    if frequency == "fortnightly":
        start = ref - timedelta(days=ref.weekday())
        return start, start + timedelta(days=13)
    if frequency == "monthly":
        start = ref.replace(day=1)
        next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, next_month - timedelta(days=1)
    if frequency == "quarterly":
        q_month = ((ref.month - 1) // 3) * 3 + 1
        start = ref.replace(month=q_month, day=1)
        end_month = q_month + 2
        end_base = ref.replace(month=end_month, day=28)
        next_m = (end_base + timedelta(days=4)).replace(day=1)
        return start, next_m - timedelta(days=1)
    days = custom_interval_days or 30
    return ref, ref + timedelta(days=days - 1)


class ContinuousReviewService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ContinuousReviewRepository(db)
        self.audit = AuditService(db)

    def _audit(self, actor: User, action: str, target_id: uuid.UUID, **meta: object) -> None:
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action=action,
            entity_type="continuous_review",
            entity_id=target_id,
            details=meta,
        )

    def list_programs(self, company_id: uuid.UUID) -> list[ProgramOut]:
        return [ProgramOut.model_validate(p) for p in self.repo.list_programs(company_id)]

    def create_program(
        self, company_id: uuid.UUID, data: ProgramCreate, actor: User
    ) -> ProgramOut:
        prog = ContinuousReviewProgram(
            company_id=company_id,
            name=data.name.strip(),
            frequency=data.frequency,
            custom_interval_days=data.custom_interval_days,
            self_review_enabled=data.self_review_enabled,
            publish_enabled=data.publish_enabled,
            rating_scale_max=data.rating_scale_max,
            is_active=True,
            created_by=actor.id,
        )
        self.repo.add(prog)
        self.db.flush()
        self._audit(actor, "CONTINUOUS_REVIEW_PROGRAM_CREATED", prog.id, frequency=prog.frequency)
        self.db.commit()
        self.db.refresh(prog)
        return ProgramOut.model_validate(prog)

    def generate_checkins(
        self,
        company_id: uuid.UUID,
        program_id: uuid.UUID,
        data: CheckInGenerateIn,
        actor: User,
    ) -> list[CheckInOut]:
        prog = self.repo.get_program(company_id, program_id)
        if prog is None:
            raise NotFoundError("Continuous review program not found.")
        today = utcnow().date()
        default_start, default_end = compute_period_window(
            prog.frequency, prog.custom_interval_days, today
        )
        p_start = data.period_start or default_start
        p_end = data.period_end or default_end
        if p_start > p_end:
            raise ValidationError("Period end must be on or after period start.")
        deadline = data.deadline or p_end

        employees = self.repo.active_employees(company_id)
        if data.employee_ids is not None:
            wanted = set(data.employee_ids)
            employees = [e for e in employees if e.id in wanted]

        created: list[ContinuousReviewCheckIn] = []
        for emp in employees:
            checkin = ContinuousReviewCheckIn(
                company_id=company_id,
                program_id=prog.id,
                employee_id=emp.id,
                reviewer_id=emp.reporting_manager_id,
                period_start=p_start,
                period_end=p_end,
                deadline=deadline,
                status="open",
            )
            self.repo.add(checkin)
            created.append(checkin)
        self.db.flush()
        self._audit(
            actor,
            "CONTINUOUS_REVIEW_CHECKINS_GENERATED",
            prog.id,
            count=len(created),
            period_start=p_start.isoformat(),
            period_end=p_end.isoformat(),
        )
        self.db.commit()
        return [self._checkin_out(company_id, c, prog) for c in created]

    def list_checkins(
        self,
        company_id: uuid.UUID,
        *,
        program_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
        reviewer_id: uuid.UUID | None = None,
    ) -> list[CheckInOut]:
        rows = self.repo.list_checkins(
            company_id,
            program_id=program_id,
            employee_id=employee_id,
            reviewer_id=reviewer_id,
        )
        progs: dict[uuid.UUID, ContinuousReviewProgram] = {}
        out: list[CheckInOut] = []
        for c in rows:
            prog = progs.get(c.program_id) or self.repo.get_program(company_id, c.program_id)
            if prog is not None:
                progs[c.program_id] = prog
                out.append(self._checkin_out(company_id, c, prog))
        return out

    def get_checkin(self, company_id: uuid.UUID, checkin_id: uuid.UUID) -> CheckInOut:
        c = self.repo.get_checkin(company_id, checkin_id)
        if c is None:
            raise NotFoundError("Continuous review check-in not found.")
        prog = self.repo.get_program(company_id, c.program_id)
        if prog is None:
            raise NotFoundError("Continuous review program not found.")
        return self._checkin_out(company_id, c, prog)

    def submit_self_review(
        self,
        company_id: uuid.UUID,
        checkin_id: uuid.UUID,
        data: SelfReviewSubmitIn,
        actor: User,
    ) -> CheckInOut:
        c = self.repo.get_checkin(company_id, checkin_id)
        if c is None:
            raise NotFoundError("Continuous review check-in not found.")
        if c.status not in ("open", "self_submitted"):
            raise ConflictError("This check-in has already been reviewed.")
        c.self_entries = [e.model_dump(mode="json") for e in data.entries]
        c.self_overall_comment = data.overall_comment
        c.self_submitted_at = utcnow()
        c.status = "self_submitted"
        self._audit(actor, "CONTINUOUS_REVIEW_SELF_SUBMITTED", c.id)
        self.db.commit()
        self.db.refresh(c)
        prog = self.repo.get_program(company_id, c.program_id)
        assert prog is not None
        return self._checkin_out(company_id, c, prog)

    def submit_reviewer_response(
        self,
        company_id: uuid.UUID,
        checkin_id: uuid.UUID,
        data: ReviewerSubmitIn,
        actor: User,
    ) -> CheckInOut:
        c = self.repo.get_checkin(company_id, checkin_id)
        if c is None:
            raise NotFoundError("Continuous review check-in not found.")
        if c.status == "published":
            raise ConflictError("This check-in is already published.")
        c.reviewer_entries = [e.model_dump(mode="json") for e in data.entries]
        c.reviewer_overall_rating = data.overall_rating
        c.reviewer_overall_comment = data.overall_comment
        c.reviewed_at = utcnow()
        c.status = "reviewed"
        self._audit(actor, "CONTINUOUS_REVIEW_REVIEWED", c.id)
        self.db.commit()
        self.db.refresh(c)
        prog = self.repo.get_program(company_id, c.program_id)
        assert prog is not None
        return self._checkin_out(company_id, c, prog)

    def publish_checkin(
        self, company_id: uuid.UUID, checkin_id: uuid.UUID, actor: User
    ) -> CheckInOut:
        c = self.repo.get_checkin(company_id, checkin_id)
        if c is None:
            raise NotFoundError("Continuous review check-in not found.")
        prog = self.repo.get_program(company_id, c.program_id)
        if prog is None:
            raise NotFoundError("Continuous review program not found.")
        if not prog.publish_enabled:
            raise ConflictError("Publishing is disabled for this continuous review program.")
        if c.status != "reviewed":
            raise ConflictError("Only a reviewed check-in can be published.")
        c.published_at = utcnow()
        c.status = "published"
        self._audit(actor, "CONTINUOUS_REVIEW_PUBLISHED", c.id)
        self.db.commit()
        self.db.refresh(c)
        return self._checkin_out(company_id, c, prog)

    def request_extension(
        self,
        company_id: uuid.UUID,
        checkin_id: uuid.UUID,
        data: ExtensionRequestIn,
        actor: User,
    ) -> ExtensionOut:
        c = self.repo.get_checkin(company_id, checkin_id)
        if c is None:
            raise NotFoundError("Continuous review check-in not found.")
        if data.requested_deadline <= c.deadline:
            raise ValidationError("Requested deadline must be after the current deadline.")
        me = self.repo.employee_for_user(company_id, actor.id)
        requester_id = me.id if me is not None else c.employee_id
        ext = ContinuousReviewExtension(
            company_id=company_id,
            checkin_id=c.id,
            requested_by=requester_id,
            requested_deadline=data.requested_deadline,
            reason=data.reason.strip(),
            status="pending",
        )
        self.repo.add(ext)
        self.db.flush()
        self._audit(
            actor,
            "CONTINUOUS_REVIEW_EXTENSION_REQUESTED",
            ext.id,
            checkin_id=str(c.id),
            requested_deadline=data.requested_deadline.isoformat(),
        )
        self.db.commit()
        self.db.refresh(ext)
        return self._extension_out(company_id, ext)

    def list_extensions(
        self, company_id: uuid.UUID, checkin_id: uuid.UUID | None = None
    ) -> list[ExtensionOut]:
        rows = self.repo.list_extensions(company_id, checkin_id=checkin_id)
        return [self._extension_out(company_id, r) for r in rows]

    def decide_extension(
        self,
        company_id: uuid.UUID,
        extension_id: uuid.UUID,
        data: ExtensionDecisionIn,
        actor: User,
    ) -> ExtensionOut:
        ext = self.repo.get_extension(company_id, extension_id)
        if ext is None:
            raise NotFoundError("Extension request not found.")
        if ext.status != "pending":
            raise ConflictError("This extension request has already been decided.")
        me = self.repo.employee_for_user(company_id, actor.id)
        ext.status = data.decision
        ext.reviewed_by = me.id if me is not None else None
        ext.reviewed_at = utcnow()
        ext.decision_note = data.decision_note
        if data.decision == "approved":
            c = self.repo.get_checkin(company_id, ext.checkin_id)
            if c is not None:
                c.deadline = ext.requested_deadline
        self._audit(
            actor,
            "CONTINUOUS_REVIEW_EXTENSION_DECIDED",
            ext.id,
            decision=data.decision,
        )
        self.db.commit()
        self.db.refresh(ext)
        return self._extension_out(company_id, ext)

    def _checkin_out(
        self,
        company_id: uuid.UUID,
        c: ContinuousReviewCheckIn,
        prog: ContinuousReviewProgram,
    ) -> CheckInOut:
        ids = [c.employee_id] + ([c.reviewer_id] if c.reviewer_id else [])
        emps = self.repo.employees_by_ids(company_id, ids)
        # Live goals and KRAs — never snapshotted (D9, Prompt 12 Part A).
        goals = self.repo.live_goals_for_employee(company_id, c.employee_id)
        kras = self.repo.live_kras(company_id)
        return CheckInOut(
            id=c.id,
            program_id=c.program_id,
            program_name=prog.name,
            employee_id=c.employee_id,
            employee_name=_emp_name(emps.get(c.employee_id)),
            reviewer_id=c.reviewer_id,
            reviewer_name=_emp_name(emps.get(c.reviewer_id)) if c.reviewer_id else None,
            period_start=c.period_start,
            period_end=c.period_end,
            deadline=c.deadline,
            status=c.status,  # type: ignore[arg-type]
            publish_enabled=prog.publish_enabled,
            rating_scale_max=prog.rating_scale_max,
            self_entries=list(c.self_entries or []),
            self_overall_comment=c.self_overall_comment,
            self_submitted_at=c.self_submitted_at,
            reviewer_entries=list(c.reviewer_entries or []),
            reviewer_overall_rating=c.reviewer_overall_rating,
            reviewer_overall_comment=c.reviewer_overall_comment,
            reviewed_at=c.reviewed_at,
            published_at=c.published_at,
            live_goals=[
                LiveGoalOut(
                    id=g.id,
                    title=g.title,
                    description=g.description,
                    weightage=g.weightage,
                    progress_pct=g.progress,
                    status=g.status.value if hasattr(g.status, "value") else str(g.status),
                    due_date=None,
                )
                for g in goals
            ],
            live_kras=[
                LiveKRAOut(
                    id=k.id,
                    title=k.title,
                    description=k.description,
                    weightage=k.weightage,
                )
                for k in kras
            ],
        )

    def _extension_out(
        self, company_id: uuid.UUID, ext: ContinuousReviewExtension
    ) -> ExtensionOut:
        emps = self.repo.employees_by_ids(company_id, [ext.requested_by])
        return ExtensionOut(
            id=ext.id,
            checkin_id=ext.checkin_id,
            requested_by=ext.requested_by,
            requested_by_name=_emp_name(emps.get(ext.requested_by)),
            requested_deadline=ext.requested_deadline,
            reason=ext.reason,
            status=ext.status,  # type: ignore[arg-type]
            reviewed_by=ext.reviewed_by,
            reviewed_at=ext.reviewed_at,
            decision_note=ext.decision_note,
            created_at=ext.created_at,
        )
