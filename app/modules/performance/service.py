import uuid
from collections.abc import Callable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.locale import company_name_formatter
from app.core.pagination import PageParams
from app.core.time import utcnow
from app.core.timezone import company_today
from app.modules.hr.models import Employee
from app.modules.hr.repository import EmployeeRepository
from app.modules.identity.models import User, UserRole
from app.modules.identity.service import SettingsService
from app.modules.performance.models import (
    CycleStatus,
    GoalApproval,
    GoalStatus,
    PerformanceAnswer,
    PerformanceCycle,
    PerformanceGoal,
    PerformancePIP,
    PerformancePIPCheckIn,
    PerformanceQuestion,
    PerformanceReview,
    PerformanceSummary,
    ReviewerRole,
)
from app.modules.performance.repository import (
    PerformanceCycleRepository,
    PerformanceGoalRepository,
    PerformancePIPRepository,
    PerformanceQuestionRepository,
    PerformanceReviewRepository,
    PerformanceSummaryRepository,
)
from app.modules.performance.schemas import (
    AnswerOut,
    AnswersSubmit,
    CycleConfigOut,
    CycleConfigWrite,
    GoalProgressUpdateRequest,
    GoalsCreateRequest,
    GoalUpdateRequest,
    ManagerReviewRequest,
    PerformanceCycleCreateRequest,
    PerformanceCycleResponse,
    PerformanceCycleUpdateRequest,
    PerformanceGoalResponse,
    PerformancePIPResponse,
    PerformanceReportResponse,
    PerformanceSummaryResponse,
    PIPCheckInCreateRequest,
    PIPCreateRequest,
    PIPEvaluateRequest,
    PIPExtendRequest,
    PIPSeparationDecisionRequest,
    QuestionCreate,
    QuestionOut,
    QuestionUpdate,
    SelfReviewRequest,
    SummaryFinalizeRequest,
)
from app.modules.platform.service import AuditService, NotificationService


class WeightageSumError(AppError):
    status_code = 400
    code = "invalid_weightage_sum"


# -- WP26: how a cycle reviews people -------------------------------------------

#: The words shown on each rating point until the owner edits them (display text,
#: not a business threshold).
DEFAULT_RATING_LABELS: dict[str, list[str]] = {
    "one_to_five": [
        "Needs improvement",
        "Below expectations",
        "Meets expectations",
        "Exceeds expectations",
        "Outstanding",
    ],
    "one_to_ten": [str(point) for point in range(1, 11)],
    "labels": ["Needs improvement", "Meets expectations", "Exceeds expectations"],
}
#: How many points each scale has; None means "as many as it has labels".
SCALE_POINTS: dict[str, int | None] = {"one_to_five": 5, "one_to_ten": 10, "labels": None}


def cycle_labels(cycle: PerformanceCycle) -> list[str]:
    return list(cycle.rating_labels or DEFAULT_RATING_LABELS[cycle.rating_scale])


def role_allowed(cycle: PerformanceCycle, role: str) -> bool:
    """Whether this cycle has reviews from this reviewer role at all."""
    if role == "self":
        return cycle.self_review_enabled and cycle.reviewers in ("self", "both")
    return cycle.reviewers in ("manager", "both")


def meets_min_service(cycle: PerformanceCycle, employee: Employee) -> bool:
    """Whether the employee had served the cycle's minimum months by its start date."""
    if not cycle.min_service_months:
        return True
    return employee.hire_date + relativedelta(months=cycle.min_service_months) <= cycle.start_date


def weightage_total(cycle: PerformanceCycle) -> int:
    return sum(int(v) for v in (cycle.section_weightages or {}).values())


class PerformanceService:
    def __init__(self, db: Session):
        self.db = db
        self.cycle_repo = PerformanceCycleRepository(db)
        self.goal_repo = PerformanceGoalRepository(db)
        self.review_repo = PerformanceReviewRepository(db)
        self.summary_repo = PerformanceSummaryRepository(db)
        self.pip_repo = PerformancePIPRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.audit = AuditService(db)
        self.notifications = NotificationService(db)

    # 1. Cycles
    # -- 9.4: a cycle for one group -------------------------------------------

    def _check_group(self, company_id: uuid.UUID, group_id: uuid.UUID | None) -> None:
        if group_id is None:
            return
        from app.modules.hr.service import GroupService

        GroupService(self.db)._get(company_id, group_id)  # 404 when not this company's

    def participant_ids(self, cycle: PerformanceCycle) -> set[uuid.UUID] | None:
        """The employees this cycle is for: its group's members now; None = everyone."""
        if cycle.group_id is None:
            return None
        from app.modules.hr.service import GroupService

        return GroupService(self.db).member_ids(cycle.company_id, cycle.group_id)

    def _require_participant(self, cycle: PerformanceCycle, employee_id: uuid.UUID) -> None:
        members = self.participant_ids(cycle)
        if members is not None and employee_id not in members:
            raise ConflictError(f"This employee is not in the group of the cycle '{cycle.name}'.")
        employee = self.employee_repo.get_by_id(employee_id, cycle.company_id)
        if employee is not None and not meets_min_service(cycle, employee):
            raise ConflictError(
                f"This employee has not served the {cycle.min_service_months} months "
                f"the cycle '{cycle.name}' needs."
            )

    def participants(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[Employee]:
        """WP26: who the cycle includes: active staff, in its group, with enough service."""
        cycle = self.cycle_repo.get_by_id(cycle_id, company_id)
        if cycle is None:
            raise NotFoundError("Performance cycle not found.")
        return self._participants(cycle)

    def _participants(self, cycle: PerformanceCycle) -> list[Employee]:
        from sqlalchemy import select

        employees = self.db.scalars(
            select(Employee)
            .where(
                Employee.company_id == cycle.company_id,
                Employee.is_active.is_(True),
                Employee.deleted_at.is_(None),
            )
            .order_by(Employee.employee_code)
        ).all()
        members = self.participant_ids(cycle)
        return [
            emp
            for emp in employees
            if (members is None or emp.id in members) and meets_min_service(cycle, emp)
        ]

    # -- 10.3: several cycles at once, never two for one employee ------------

    def _share_people(
        self, company_id: uuid.UUID, group_a: uuid.UUID | None, group_b: uuid.UUID | None
    ) -> bool:
        """Whether two cycles' audiences have anyone in common. A cycle for everyone
        shares people with every other cycle."""
        if group_a is None or group_b is None:
            return True
        if group_a == group_b:
            return True
        from app.modules.hr.service import GroupService

        groups = GroupService(self.db)
        return bool(groups.member_ids(company_id, group_a) & groups.member_ids(company_id, group_b))

    def _check_date_clash(
        self,
        company_id: uuid.UUID,
        start: date,
        end: date,
        group_id: uuid.UUID | None,
        exclude_id: uuid.UUID | None = None,
    ) -> None:
        for clash in self.cycle_repo.overlapping_cycles(company_id, start, end, exclude_id):
            if self._share_people(company_id, group_id, clash.group_id):
                raise ConflictError(
                    f"Cycle dates clash with existing cycle '{clash.name}' "
                    f"({clash.start_date} to {clash.end_date}) for some of the same employees."
                )

    def cycle_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> PerformanceCycle | None:
        """The active cycle this employee is in: the most recently started one whose
        audience holds them (a cycle without a group holds everyone)."""
        employee = self.employee_repo.get_by_id(employee_id, company_id)
        for cycle in self.cycle_repo.active_cycles(company_id):
            members = self.participant_ids(cycle)
            if members is not None and employee_id not in members:
                continue
            if employee is not None and not meets_min_service(cycle, employee):
                continue
            return cycle
        return None

    def create_cycle(
        self, company_id: uuid.UUID, data: PerformanceCycleCreateRequest, actor: User
    ) -> PerformanceCycle:
        self._check_group(company_id, data.group_id)
        self._check_date_clash(company_id, data.start_date, data.end_date, data.group_id)
        cycle = self.cycle_repo.create(
            company_id=company_id,
            group_id=data.group_id,
            name=data.name,
            cycle_type=data.cycle_type,
            start_date=data.start_date,
            end_date=data.end_date,
            status=CycleStatus.draft,
            self_review_deadline=data.self_review_deadline,
            manager_review_deadline=data.manager_review_deadline,
            rating_labels=list(DEFAULT_RATING_LABELS["one_to_five"]),
        )
        # WP26: a new cycle starts with the bank's ticked questions, in the bank's order.
        PerformanceConfigService(self.db).attach_ticked_questions(cycle)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_CYCLE_CREATED",
            entity_type="performance_cycle",
            entity_id=cycle.id,
            details={
                "name": cycle.name,
                "type": cycle.cycle_type.value,
                "group_id": str(cycle.group_id) if cycle.group_id else None,
            },
        )
        self.db.commit()
        return cycle

    def update_cycle(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        data: PerformanceCycleUpdateRequest,
        actor: User,
    ) -> PerformanceCycle:
        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            raise ForbiddenError("Only HR administrators and owners can update performance cycles.")

        cycle = self.cycle_repo.get_by_id(cycle_id, company_id)
        if cycle is None:
            raise NotFoundError("Performance cycle not found.")

        # Status transition checks
        if cycle.status == CycleStatus.closed:
            raise ConflictError("A closed performance cycle cannot be reopened or edited.")

        update_fields: dict[str, Any] = {}

        # 0. The group (9.4): only while the cycle is a draft; null means everyone.
        if "group_id" in data.model_fields_set and data.group_id != cycle.group_id:
            if cycle.status != CycleStatus.draft:
                raise ConflictError("The group can only be changed while the cycle is a draft.")
            self._check_group(company_id, data.group_id)
            self._check_date_clash(
                company_id, cycle.start_date, cycle.end_date, data.group_id, exclude_id=cycle.id
            )
            update_fields["group_id"] = data.group_id

        # 1. Update deadlines if provided
        if data.self_review_deadline is not None or data.manager_review_deadline is not None:
            new_self = (
                data.self_review_deadline
                if data.self_review_deadline is not None
                else cycle.self_review_deadline
            )
            new_mgr = (
                data.manager_review_deadline
                if data.manager_review_deadline is not None
                else cycle.manager_review_deadline
            )

            # Ordering rules: start_date <= self <= manager <= cycle end date
            if new_self is not None:
                if not (cycle.start_date <= new_self <= cycle.end_date):
                    raise ValidationError(
                        "self_review_deadline must be between start_date and end_date."
                    )
            if new_mgr is not None:
                if new_self is not None:
                    if not (new_self <= new_mgr <= cycle.end_date):
                        raise ValidationError(
                            "manager_review_deadline must be between "
                            "self_review_deadline and end_date."
                        )
                elif not (cycle.start_date <= new_mgr <= cycle.end_date):
                    raise ValidationError(
                        "manager_review_deadline must be between start_date and end_date."
                    )

            if data.self_review_deadline is not None:
                update_fields["self_review_deadline"] = data.self_review_deadline
            if data.manager_review_deadline is not None:
                update_fields["manager_review_deadline"] = data.manager_review_deadline

        # 2. Update status if provided
        status_changed = False
        if data.status is not None and data.status != cycle.status:
            if cycle.status == CycleStatus.draft:
                if data.status == CycleStatus.closed:
                    raise ConflictError(
                        "A draft cycle cannot be closed directly; it must be activated first."
                    )
                elif data.status == CycleStatus.active:
                    # WP26: the section weightages must total 100 before a cycle opens.
                    total = weightage_total(cycle)
                    if total != 100:
                        raise WeightageSumError(
                            f"Section weightages total {total}; they must total 100 "
                            "before the cycle can open."
                        )
                    if not cycle.rating_labels:
                        update_fields["rating_labels"] = cycle_labels(cycle)
                    # 10.3: other cycles may be active too, never for the same employee.
                    group_after = update_fields.get("group_id", cycle.group_id)
                    for existing_active in self.cycle_repo.active_cycles(company_id):
                        if existing_active.id != cycle.id and self._share_people(
                            company_id, group_after, existing_active.group_id
                        ):
                            raise ConflictError(
                                f"Cannot activate cycle: '{existing_active.name}' is already "
                                "active for some of the same employees."
                            )
                    update_fields["status"] = data.status
                    status_changed = True
            elif cycle.status == CycleStatus.active:
                if data.status == CycleStatus.draft:
                    raise ConflictError("An active performance cycle cannot be reverted to draft.")
                elif data.status == CycleStatus.closed:
                    update_fields["status"] = data.status
                    status_changed = True

        if update_fields:
            self.cycle_repo.update(cycle, **update_fields)

        # Audit logging
        audit_details: dict[str, Any] = {}
        if status_changed and data.status is not None:
            audit_details["status"] = data.status.value
        if "self_review_deadline" in update_fields:
            audit_details["self_review_deadline"] = str(update_fields["self_review_deadline"])
        if "manager_review_deadline" in update_fields:
            audit_details["manager_review_deadline"] = str(update_fields["manager_review_deadline"])
        if "group_id" in update_fields:
            gid = update_fields["group_id"]
            audit_details["group_id"] = str(gid) if gid else None

        action = (
            f"PERFORMANCE_CYCLE_{data.status.value.upper()}"
            if status_changed and data.status is not None
            else "PERFORMANCE_CYCLE_UPDATED"
        )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=action,
            entity_type="performance_cycle",
            entity_id=cycle.id,
            details=audit_details,
        )

        # Notification on activation
        if status_changed and data.status == CycleStatus.active:
            from sqlalchemy import select

            from app.modules.hr.models import Employee

            employees = list(
                self.db.scalars(
                    select(Employee).where(
                        Employee.company_id == company_id,
                        Employee.is_active.is_(True),
                        Employee.deleted_at.is_(None),
                    )
                ).all()
            )
            members = self.participant_ids(cycle)
            for emp in employees:
                if members is not None and emp.id not in members:
                    continue
                if not meets_min_service(cycle, emp):
                    continue
                if emp.user_id:
                    self.notifications.notify(
                        company_id=company_id,
                        user_id=emp.user_id,
                        type="performance_cycle_activated",
                        title=f"Performance Cycle Activated: {cycle.name}",
                        message=(
                            f"Performance cycle '{cycle.name}' is now active. "
                            "Please set your goals."
                        ),
                        entity_type="performance_cycle",
                        entity_id=cycle.id,
                        action_url="/performance/goals",
                    )

        self.db.commit()
        return cycle

    def list_cycles(
        self,
        company_id: uuid.UUID,
        page_params: PageParams,
        status: CycleStatus | None = None,
        template_id: uuid.UUID | None = None,
    ) -> tuple[list[PerformanceCycle], int, int]:
        return self.cycle_repo.list_cycles(
            company_id, page_params, status=status, template_id=template_id
        )

    # 2. Goals
    def create_goals(
        self, company_id: uuid.UUID, data: GoalsCreateRequest, actor: User
    ) -> list[PerformanceGoal]:
        cycle = self.cycle_repo.get_by_id(data.cycle_id, company_id)
        if cycle is None:
            raise NotFoundError("Performance cycle not found.")
        if cycle.status != CycleStatus.active:
            raise ConflictError("Goals can only be submitted for active performance cycles.")

        emp = None
        if data.employee_id:
            emp = self.employee_repo.get_by_id(data.employee_id, company_id)
            if emp is None:
                raise NotFoundError("Specified employee profile not found.")
        else:
            emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if emp is None:
                raise NotFoundError(
                    "Employee profile not found for current user. Admin or manager "
                    "accounts must select an employee profile when creating goals."
                )
        self._require_participant(cycle, emp.id)

        # Scoping permission check
        # Employee sets own; manager sets for people in reporting chain; HR any; others 403
        current_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_hr = actor.role in (UserRole.hr_admin, UserRole.owner)
        if not is_hr:
            if current_emp is None:
                raise ForbiddenError("You do not have permission to set goals.")
            if current_emp.id == emp.id:
                pass  # Employee setting own goals
            elif actor.role == UserRole.manager:
                from app.core.approval_authority import can_approve_for

                try:
                    can_approve_for(self.db, actor, emp)
                except Exception as err:
                    raise ForbiddenError(
                        "Managers can only set goals for employees in their reporting chain."
                    ) from err
            else:
                raise ForbiddenError("Employees can only set goals for themselves.")

        # Determine starting approval state:
        # - employee creates for themselves -> pending_approval
        # - manager, hr_admin or owner creates -> approved immediately
        is_self = current_emp is not None and current_emp.id == emp.id and not is_hr
        # Package 25, phase 2: performance.goal_approval "none" lets a person's own goal
        # stand without approval.
        needs_approval = self._goal_approval(company_id) != "none"
        initial_approval = (
            GoalApproval.pending_approval if is_self and needs_approval else GoalApproval.approved
        )

        # 7C: 100% weightage total sums APPROVED goals only; pending and rejected ones are excluded.
        # Validate the 100% cap at approval time for pending goals, but for immediately approved
        # goals validate now.
        # Additionally, drafting goals (pending or approved) cannot cause an employee's total
        # unrejected weightage to exceed 100%, matching 6.2 R4 ("Total weightage per employee
        # per cycle cannot exceed 100%").
        existing_goals = self.goal_repo.list_by_employee_and_cycle(company_id, emp.id, cycle.id)
        approved_existing = [
            g for g in existing_goals if g.approval_status == GoalApproval.approved
        ]
        active_unrejected_existing = [
            g for g in existing_goals if g.approval_status != GoalApproval.rejected
        ]
        current_approved_sum = sum((g.weightage for g in approved_existing), Decimal("0.00"))
        current_active_sum = sum((g.weightage for g in active_unrejected_existing), Decimal("0.00"))
        new_items_sum = sum((item.weightage for item in data.goals), Decimal("0.00"))

        if initial_approval == GoalApproval.approved:
            if current_approved_sum + new_items_sum > Decimal("100.00"):
                raise WeightageSumError(
                    f"Total goal weightage cannot exceed 100.00%. "
                    f"Current sum: {current_approved_sum}%, attempting to add: {new_items_sum}%"
                )
        else:
            if current_active_sum + new_items_sum > Decimal("100.00"):
                raise WeightageSumError(
                    f"Total goal weightage cannot exceed 100.00%. Current active/pending sum: "
                    f"{current_active_sum}%, attempting to add: {new_items_sum}%"
                )

        created = []
        for item in data.goals:
            goal = self.goal_repo.create(
                company_id=company_id,
                employee_id=emp.id,
                cycle_id=cycle.id,
                title=item.title,
                description=item.description,
                weightage=item.weightage,
                target_value=item.target_value,
                status=GoalStatus.in_progress,
                approval_status=initial_approval,
                progress=0,
            )
            created.append(goal)
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="PERFORMANCE_GOAL_CREATED",
                entity_type="performance_goal",
                entity_id=goal.id,
                details={
                    "title": goal.title,
                    "weightage": str(goal.weightage),
                    "approval_status": goal.approval_status.value,
                },
            )

        # If someone else created/modified goals for the employee, notify the employee and manager
        if current_emp is None or current_emp.id != emp.id:
            if emp.user_id:
                self.notifications.notify(
                    company_id=company_id,
                    user_id=emp.user_id,
                    type="employee_goals_updated",
                    title="Employee Goals Updated",
                    message=f"Goals for you were created by {actor.email}.",
                    entity_type="employee",
                    entity_id=emp.id,
                    action_url="/performance/goals",
                )
            if emp.reporting_manager_id:
                mgr = self.employee_repo.get_by_id(emp.reporting_manager_id, company_id)
                if mgr and mgr.user_id:
                    self.notifications.notify(
                        company_id=company_id,
                        user_id=mgr.user_id,
                        type="employee_goals_updated",
                        recipient="manager",
                        title="Employee Goals Updated",
                        message=(
                            f"Goals for employee "
                            f"{company_name_formatter(self.db, company_id)(emp)} "
                            f"were updated by {actor.email}."
                        ),
                        entity_type="employee",
                        entity_id=emp.id,
                        action_url="/performance/reviews",
                    )

        self.db.commit()
        return created

    def update_goal(
        self,
        company_id: uuid.UUID,
        goal_id: uuid.UUID,
        data: GoalUpdateRequest,
        actor: User,
    ) -> PerformanceGoal:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        # Cycle lock check
        cycle = self.cycle_repo.get_by_id(goal.cycle_id, company_id)
        if cycle is None or cycle.status != CycleStatus.active:
            raise ConflictError(
                "Goals cannot be modified when the performance cycle is not active."
            )

        # Self-review submission freeze check
        existing_self_rev = self.review_repo.get_by_goal_and_role(
            company_id, goal.id, ReviewerRole.self
        )
        if existing_self_rev is not None:
            raise ConflictError("Goals are locked after self-review has been submitted.")

        emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_owner = emp and goal.employee_id == emp.id
        is_hr = actor.role in (UserRole.hr_admin, UserRole.owner)

        if not (is_owner or is_hr):
            raise ForbiddenError("You do not have permission to update this performance goal.")

        # Status rules: completed goal changed only by HR with reason
        if goal.status == GoalStatus.completed and not is_hr:
            raise ConflictError("Completed goals can only be modified by HR.")

        if goal.status == GoalStatus.completed and is_hr and not data.reason:
            raise ConflictError("A reason is required to modify a completed goal.")

        # If weightage is updated, check sum (APPROVED goals only)
        if data.weightage is not None and data.weightage != goal.weightage:
            emp_goals = self.goal_repo.list_by_employee_and_cycle(
                company_id, goal.employee_id, goal.cycle_id
            )
            other_sum = sum(
                (
                    g.weightage
                    for g in emp_goals
                    if g.id != goal.id and g.approval_status == GoalApproval.approved
                ),
                Decimal("0.00"),
            )
            if (
                goal.approval_status == GoalApproval.approved
                and other_sum + data.weightage > Decimal("100.00")
            ):
                raise WeightageSumError("Total goal weightage cannot exceed 100.00%.")

        new_status = data.status if data.status is not None else goal.status
        new_progress = 100 if new_status == GoalStatus.completed else goal.progress

        updated = self.goal_repo.update(
            goal,
            title=data.title if data.title is not None else goal.title,
            description=data.description if data.description is not None else goal.description,
            weightage=data.weightage if data.weightage is not None else goal.weightage,
            target_value=data.target_value if data.target_value is not None else goal.target_value,
            status=new_status,
            progress=new_progress,
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_GOAL_UPDATED",
            entity_type="performance_goal",
            entity_id=goal.id,
            details={"title": updated.title, "status": updated.status.value},
        )
        # If someone else updated the goal, notify employee and manager
        if not is_owner:
            target_emp = self.employee_repo.get_by_id(goal.employee_id, company_id)
            if target_emp:
                if target_emp.user_id:
                    self.notifications.notify(
                        company_id=company_id,
                        user_id=target_emp.user_id,
                        type="employee_goals_updated",
                        title="Employee Goals Updated",
                        message=f"Goals for you were updated by {actor.email}.",
                        entity_type="employee",
                        entity_id=target_emp.id,
                        action_url="/performance/goals",
                    )
                if target_emp.reporting_manager_id:
                    mgr = self.employee_repo.get_by_id(target_emp.reporting_manager_id, company_id)
                    if mgr and mgr.user_id:
                        self.notifications.notify(
                            company_id=company_id,
                            user_id=mgr.user_id,
                            type="employee_goals_updated",
                            recipient="manager",
                            title="Employee Goals Updated",
                            message=(
                                f"Goals for employee {target_emp.first_name} "
                                f"{target_emp.last_name or ''} were updated by {actor.email}."
                            ),
                            entity_type="employee",
                            entity_id=target_emp.id,
                            action_url="/performance/reviews",
                        )

        self.db.commit()
        return updated

    def update_goal_progress(
        self,
        company_id: uuid.UUID,
        goal_id: uuid.UUID,
        data: GoalProgressUpdateRequest,
        actor: User,
    ) -> PerformanceGoal:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        # Cycle lock check
        cycle = self.cycle_repo.get_by_id(goal.cycle_id, company_id)
        if cycle is None or cycle.status != CycleStatus.active:
            raise ConflictError(
                "Goals cannot be modified when the performance cycle is not active."
            )

        # Self-review submission freeze check
        existing_self_rev = self.review_repo.get_by_goal_and_role(
            company_id, goal.id, ReviewerRole.self
        )
        if existing_self_rev is not None:
            raise ConflictError("Goals are locked after self-review has been submitted.")

        emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_owner = emp and goal.employee_id == emp.id
        is_hr = actor.role in (UserRole.hr_admin, UserRole.owner)

        if not (is_owner or is_hr):
            raise ForbiddenError("Employees can only update progress on their own goals.")

        if data.progress == 100:
            goal.status = GoalStatus.completed

        old_progress = goal.progress
        self.goal_repo.update(goal, progress=data.progress)
        self.goal_repo.add_progress_history(
            company_id=company_id,
            goal_id=goal.id,
            updated_by_id=actor.id,
            old_progress=old_progress,
            new_progress=data.progress,
            notes=data.notes,
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_GOAL_PROGRESS_UPDATED",
            entity_type="performance_goal",
            entity_id=goal.id,
            details={"old_progress": str(old_progress), "new_progress": str(data.progress)},
        )
        self.db.commit()
        return goal

    def goal_to_response(
        self, company_id: uuid.UUID, goal: PerformanceGoal
    ) -> PerformanceGoalResponse:
        self_rev = self.review_repo.get_by_goal_and_role(company_id, goal.id, ReviewerRole.self)
        status = self_rev.status if self_rev else None
        rev_id = self_rev.id if self_rev else None
        resp = PerformanceGoalResponse.model_validate(goal)
        resp.self_review_status = status
        resp.self_review_id = rev_id
        return resp

    def get_goal_progress_history(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, actor: User
    ) -> list[Any]:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")
        return self.goal_repo.get_progress_history(company_id, goal.id)

    def list_goals(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> list[PerformanceGoal]:
        active_cycle = self.cycle_for_employee(company_id, employee_id)
        if active_cycle is None:
            return []
        return self.goal_repo.list_by_employee_and_cycle(company_id, employee_id, active_cycle.id)

    def list_goals_with_reviews(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> list[PerformanceGoalResponse]:
        goals = self.list_goals(company_id, employee_id, actor)
        return [self.goal_to_response(company_id, g) for g in goals]

    def _goal_approval(self, company_id: uuid.UUID) -> str:
        return str(SettingsService(self.db).value(company_id, "performance.goal_approval"))

    def _verify_goal_approval_authority(
        self, company_id: uuid.UUID, actor: User, target_employee: Employee
    ) -> None:
        """Verify actor has authority to approve or reject goals for target_employee.

        Only reporting manager, hr_admin or owner of the company may approve/reject.
        A different manager gets 403.
        """
        if actor.role in (UserRole.hr_admin, UserRole.owner):
            return

        # performance.goal_approval "hr": HR approves goals, not the manager.
        if actor.role == UserRole.manager and self._goal_approval(company_id) == "hr":
            raise ForbiddenError("Goals in this company are approved by HR.")

        if actor.role == UserRole.manager:
            caller_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if caller_emp is None:
                raise ForbiddenError("You do not have permission to approve goals.")
            if target_employee.reporting_manager_id == caller_emp.id:
                return
            raise ForbiddenError("Only the employee's reporting manager or HR can approve goals.")

        raise ForbiddenError("You do not have permission to approve or reject goals.")

    def _goal_request(
        self, company_id: uuid.UUID, goal: PerformanceGoal, target: Employee, actor: User
    ) -> Any:
        """The approval-engine request deciding this goal (phase 9, package 9.3; form
        ``goal``), locked, started the first time a pending goal is decided. Who may decide
        comes from the company's flow for goals; the shipped one is the direct reporting
        manager, plus HR, exactly the rule before the engine, with the same messages."""
        from app.modules.platform.service import ApprovalEngine
        from app.modules.time_leave.service import approval_request_for

        # Package 25, phase 2: performance.goal_approval "hr" narrows any flow to HR.
        if (
            actor.role not in (UserRole.hr_admin, UserRole.owner)
            and self._goal_approval(company_id) == "hr"
        ):
            raise ForbiddenError("Goals in this company are approved by HR.")
        request = approval_request_for(
            self.db,
            company_id,
            "goal",
            goal.id,
            target,
            pending=goal.approval_status == GoalApproval.pending_approval,
        )
        if request is None or not ApprovalEngine(self.db).may_act(actor, request):
            # The rule's own messages for anyone it refuses; someone it would accept but
            # the company's flow does not name gets the general refusal.
            self._verify_goal_approval_authority(company_id, actor, target)
            if request is not None:
                raise ForbiddenError("You are not an approver of this goal.")
        return request

    def _goal_decision(
        self, actor: User, goal: PerformanceGoal, request: Any, approve: bool, comment: str | None
    ) -> bool:
        """Record the decision in the engine. True when the goal is settled now; False when
        it moved on to the next approval level (nothing else changes yet)."""
        from app.modules.platform.models import ApprovalStatus
        from app.modules.platform.service import ApprovalEngine, ApprovalOutcome

        if request is None or request.status != ApprovalStatus.pending:
            # Only a goal waiting for approval goes through the engine; any other change
            # follows the rule it always did.
            return True
        outcome = ApprovalEngine(self.db).decide(actor, request, approve, comment)
        if outcome == ApprovalOutcome.ADVANCED:
            self.audit.record(
                company_id=goal.company_id,
                actor=actor,
                action="PERFORMANCE_GOAL_APPROVAL_ADVANCED",
                entity_type="performance_goal",
                entity_id=goal.id,
                details={"level": request.current_level},
            )
            self.db.commit()
            return False
        return True

    def send_goal_for_approval(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, actor: User
    ) -> PerformanceGoal:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        caller_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_hr = actor.role in (UserRole.hr_admin, UserRole.owner)
        if not (is_hr or (caller_emp and caller_emp.id == goal.employee_id)):
            raise ForbiddenError("You can only send your own goals for approval.")

        if goal.approval_status != GoalApproval.pending_approval:
            # If rejected, resubmitting sets it back to pending_approval
            if goal.approval_status == GoalApproval.rejected:
                goal.approval_status = GoalApproval.pending_approval
                goal.rejection_reason = None
                self.goal_repo.update(goal)
            else:
                raise ConflictError("Goal is already approved.")

        target_emp = self.employee_repo.get_by_id(goal.employee_id, company_id)
        # Notify approver: reporting manager or HR
        if target_emp:
            approver_user_id = None
            if target_emp.reporting_manager_id:
                mgr = self.employee_repo.get_by_id(target_emp.reporting_manager_id, company_id)
                if mgr and mgr.user_id:
                    approver_user_id = mgr.user_id
            if approver_user_id:
                self.notifications.notify(
                    company_id=company_id,
                    user_id=approver_user_id,
                    type="goal_approval_requested",
                    title="Goal Approval Requested",
                    message=f"Goal '{goal.title}' submitted for approval.",
                    entity_type="performance_goal",
                    entity_id=goal.id,
                    action_url="/performance/team-goals",
                )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_GOAL_SUBMITTED_FOR_APPROVAL",
            entity_type="performance_goal",
            entity_id=goal.id,
            details={"title": goal.title},
        )
        self.db.commit()
        return goal

    def approve_goal(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, actor: User
    ) -> PerformanceGoal:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        target_emp = self.employee_repo.get_by_id(goal.employee_id, company_id)
        if target_emp is None:
            raise NotFoundError("Employee profile not found.")

        if goal.approval_status == GoalApproval.approved:
            self._verify_goal_approval_authority(company_id, actor, target_emp)
            raise ConflictError("Goal is already approved.")
        request = self._goal_request(company_id, goal, target_emp, actor)

        # 7C: Validate the 100% cap at APPROVAL time, not creation time
        emp_goals = self.goal_repo.list_by_employee_and_cycle(
            company_id, goal.employee_id, goal.cycle_id
        )
        approved_sum = sum(
            (
                g.weightage
                for g in emp_goals
                if g.id != goal.id and g.approval_status == GoalApproval.approved
            ),
            Decimal("0.00"),
        )
        if approved_sum + goal.weightage > Decimal("100.00"):
            raise WeightageSumError(
                f"Approving this goal would exceed the 100.00% cap. "
                f"Currently approved: {approved_sum}%, goal weightage: {goal.weightage}%"
            )

        if not self._goal_decision(actor, goal, request, True, None):
            return goal
        goal.approval_status = GoalApproval.approved
        goal.rejection_reason = None
        self.goal_repo.update(goal)

        if target_emp.user_id:
            self.notifications.notify(
                company_id=company_id,
                user_id=target_emp.user_id,
                type="goal_approved",
                title="Goal Approved",
                message=f"Your goal '{goal.title}' has been approved.",
                entity_type="performance_goal",
                entity_id=goal.id,
                action_url="/performance/goals",
            )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_GOAL_APPROVED",
            entity_type="performance_goal",
            entity_id=goal.id,
            details={"title": goal.title, "weightage": str(goal.weightage)},
        )
        self.db.commit()
        return goal

    def reject_goal(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, reason: str, actor: User
    ) -> PerformanceGoal:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        target_emp = self.employee_repo.get_by_id(goal.employee_id, company_id)
        if target_emp is None:
            raise NotFoundError("Employee profile not found.")

        request = self._goal_request(company_id, goal, target_emp, actor)

        cleaned_reason = (reason or "").strip()
        if not cleaned_reason:
            raise ValidationError(
                "A rejection reason of 1 to 1000 characters is required.",
                details={"field": "reason"},
            )

        if not self._goal_decision(actor, goal, request, False, cleaned_reason):
            return goal
        goal.approval_status = GoalApproval.rejected
        goal.rejection_reason = cleaned_reason
        self.goal_repo.update(goal)

        if target_emp.user_id:
            self.notifications.notify(
                company_id=company_id,
                user_id=target_emp.user_id,
                type="goal_rejected",
                title="Goal Rejected",
                message=f"Your goal '{goal.title}' was rejected: {cleaned_reason}",
                entity_type="performance_goal",
                entity_id=goal.id,
                action_url="/performance/goals",
            )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_GOAL_REJECTED",
            entity_type="performance_goal",
            entity_id=goal.id,
            details={"title": goal.title, "reason": cleaned_reason},
        )
        self.db.commit()
        return goal

    # 3. Reviews & Invariants
    def submit_self_review(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, data: SelfReviewRequest, actor: User
    ) -> PerformanceReview:
        name_of = company_name_formatter(self.db, company_id)
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        # Cycle active check
        cycle = self.cycle_repo.get_by_id(goal.cycle_id, company_id)
        if cycle is None or cycle.status != CycleStatus.active:
            raise ConflictError(
                "Reviews can only be submitted while the performance cycle is active."
            )
        if not role_allowed(cycle, "self"):
            raise ConflictError(f"Self review is switched off for the cycle '{cycle.name}'.")

        # Review deadline check
        if cycle.self_review_deadline is not None:
            now_date = company_today(self.db, company_id, now=utcnow())
            if now_date > cycle.self_review_deadline:
                raise ConflictError(
                    f"Self-review deadline ({cycle.self_review_deadline}) has passed."
                )

        emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        if emp is None or goal.employee_id != emp.id:
            raise ForbiddenError("Employees can only submit self-reviews for their own goals.")

        # 7C: self-review stays blocked while any of the employee's goals are pending approval,
        # with a message naming how many are waiting and with whom
        emp_goals = self.goal_repo.list_by_employee_and_cycle(
            company_id, goal.employee_id, goal.cycle_id
        )
        pending_goals = [g for g in emp_goals if g.approval_status == GoalApproval.pending_approval]
        if pending_goals:
            count = len(pending_goals)
            approver_name = "HR Admin"
            if emp.reporting_manager_id:
                mgr = self.employee_repo.get_by_id(emp.reporting_manager_id, company_id)
                if mgr:
                    approver_name = f"manager {name_of(mgr)}"
            plural = "goal is" if count == 1 else "goals are"
            msg = (
                f"Self-review is blocked while {count} {plural} pending "
                f"approval with {approver_name}."
            )
            raise ConflictError(msg)

        # Check total weightages sum for this employee in this cycle == 100 (APPROVED goals only)
        approved_goals = [g for g in emp_goals if g.approval_status == GoalApproval.approved]
        total_weightage = sum((g.weightage for g in approved_goals), Decimal("0.00"))
        if total_weightage != Decimal("100.00"):
            raise WeightageSumError(
                f"Goal weightages for this cycle sum to {total_weightage}%, "
                "but must equal exactly 100.00% before self-review can be submitted."
            )

        existing = self.review_repo.get_by_goal_and_role(company_id, goal.id, ReviewerRole.self)
        if existing is not None:
            if existing.status == "draft":
                # Re-submitting an HR-reopened review
                self.review_repo.update(
                    existing,
                    rating=data.rating,
                    comments=data.comments,
                    status="submitted",
                    submitted_at=utcnow(),
                )
                review = existing
            else:
                raise ConflictError("Self-review for this goal has already been submitted.")
        else:
            review = self.review_repo.create(
                company_id=company_id,
                goal_id=goal.id,
                reviewer_id=actor.id,
                reviewer_role=ReviewerRole.self,
                rating=data.rating,
                comments=data.comments,
                status="submitted",
                submitted_at=utcnow(),
            )

        self.goal_repo.update(goal, self_rating=data.rating, self_comments=data.comments)

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_REVIEW_SELF_SUBMITTED",
            entity_type="performance_review",
            entity_id=review.id,
            details={"goal_id": str(goal.id)},
        )

        # Notify reporting manager if present
        if emp.reporting_manager_id:
            mgr = self.employee_repo.get_by_id(emp.reporting_manager_id, company_id)
            if mgr and mgr.user_id:
                emp_full_name = name_of(emp)
                self.notifications.notify(
                    company_id=company_id,
                    user_id=mgr.user_id,
                    type="self_review_submitted",
                    title="Self-Review Submitted",
                    message=f"Employee {emp_full_name} submitted a self-review.",
                    entity_type="performance_review",
                    entity_id=review.id,
                    action_url="/performance/reviews",
                )

        self.db.commit()
        return review

    def submit_manager_review(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, data: ManagerReviewRequest, actor: User
    ) -> PerformanceReview:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        target_emp = self.employee_repo.get_by_id(goal.employee_id, company_id)
        if not target_emp:
            raise NotFoundError("Employee profile not found.")

        if actor.role in (UserRole.hr_admin, UserRole.owner):
            mgr_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if mgr_emp is not None and mgr_emp.id == target_emp.id:
                raise ForbiddenError("You cannot submit a manager review for your own goal.")
            if target_emp.reporting_manager_id is not None:
                if not mgr_emp or target_emp.reporting_manager_id != mgr_emp.id:
                    raise ForbiddenError(
                        "HR administrators cannot submit manager reviews on behalf of managers."
                    )
        elif actor.role == UserRole.manager:
            mgr_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if not mgr_emp:
                raise ForbiddenError("Manager profile not found.")
            if target_emp.reporting_manager_id != mgr_emp.id:
                raise ForbiddenError("Managers can only review goals for their direct reports.")
        else:
            raise ForbiddenError("Only reporting managers can submit manager reviews.")

        # Cycle active check
        cycle = self.cycle_repo.get_by_id(goal.cycle_id, company_id)
        if cycle is None or cycle.status != CycleStatus.active:
            raise ConflictError(
                "Reviews can only be submitted while the performance cycle is active."
            )
        if not role_allowed(cycle, "manager"):
            raise ConflictError(f"The cycle '{cycle.name}' has no manager reviews.")

        # Review deadline check
        if cycle.manager_review_deadline is not None:
            now_date = company_today(self.db, company_id, now=utcnow())
            if now_date > cycle.manager_review_deadline:
                raise ConflictError(
                    f"Manager review deadline ({cycle.manager_review_deadline}) has passed."
                )

        # Prerequisite: employee must have submitted self-review for this goal
        # (only when the cycle has self reviews at all, WP26).
        self_rev = self.review_repo.get_by_goal_and_role(company_id, goal.id, ReviewerRole.self)
        if role_allowed(cycle, "self") and (self_rev is None or self_rev.status != "submitted"):
            raise ConflictError(
                "Employee must submit their self-review before manager review can be submitted."
            )

        existing = self.review_repo.get_by_goal_and_role(company_id, goal.id, ReviewerRole.manager)
        if existing is not None:
            if existing.status == "draft":
                self.review_repo.update(
                    existing,
                    rating=data.rating,
                    comments=data.comments,
                    status="submitted",
                    submitted_at=utcnow(),
                )
                review = existing
            else:
                raise ConflictError("Manager review for this goal has already been submitted.")
        else:
            review = self.review_repo.create(
                company_id=company_id,
                goal_id=goal.id,
                reviewer_id=actor.id,
                reviewer_role=ReviewerRole.manager,
                rating=data.rating,
                comments=data.comments,
                status="submitted",
                submitted_at=utcnow(),
            )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_REVIEW_MANAGER_SUBMITTED",
            entity_type="performance_review",
            entity_id=review.id,
            details={"goal_id": str(goal.id)},
        )

        # Notify employee
        if target_emp and target_emp.user_id:
            self.notifications.notify(
                company_id=company_id,
                user_id=target_emp.user_id,
                type="manager_review_submitted",
                title="Manager Review Submitted",
                message="Your manager has submitted a review for your goal.",
                entity_type="performance_review",
                entity_id=review.id,
                action_url="/performance/goals",
            )

        self.db.commit()
        return review

    def reopen_review(
        self,
        company_id: uuid.UUID,
        review_id: uuid.UUID,
        reason: str,
        actor: User,
    ) -> PerformanceReview:
        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            raise ForbiddenError("Only HR administrators and company owners can reopen reviews.")

        if not reason or not reason.strip():
            raise ValidationError("Reopening a review requires a non-empty reason.")

        review = self.review_repo.get_by_id(review_id, company_id)
        if review is None:
            raise NotFoundError("Performance review not found.")

        if review.status == "draft":
            raise ConflictError("Review is already in draft status.")

        self.review_repo.update(
            review,
            status="draft",
            reopened_at=utcnow(),
            reopened_by_id=actor.id,
            reopen_reason=reason.strip(),
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_REVIEW_REOPENED",
            entity_type="performance_review",
            entity_id=review.id,
            details={"reason": reason.strip(), "review_id": str(review.id)},
        )
        self.db.commit()
        return review

    def get_review_by_id(
        self, company_id: uuid.UUID, review_id: uuid.UUID, actor: User
    ) -> PerformanceReview:
        review = self.review_repo.get_by_id(review_id, company_id)
        if review is None:
            raise NotFoundError("Performance review not found.")

        # Scoping: HR, owner, reviewer, or the reviewed employee
        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            goal = self.goal_repo.get_by_id(review.goal_id, company_id)
            emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            is_reviewer = review.reviewer_id == actor.id
            is_reviewed_emp = emp and goal and goal.employee_id == emp.id
            if not (is_reviewer or is_reviewed_emp):
                raise ForbiddenError("You are not authorized to view this review.")
            # Same blind-review rule as the goal's review list: the reviewed employee
            # never sees a manager review that is not submitted (BUG-062). 404, so a
            # draft looks the same as a missing review.
            if (
                is_reviewed_emp
                and not is_reviewer
                and review.reviewer_role == ReviewerRole.manager
                and review.status != "submitted"
            ):
                raise NotFoundError("Performance review not found.")

        return review

    def list_goal_reviews(
        self, company_id: uuid.UUID, goal_id: uuid.UUID, actor: User
    ) -> list[PerformanceReview]:
        goal = self.goal_repo.get_by_id(goal_id, company_id)
        if goal is None:
            raise NotFoundError("Performance goal not found.")

        reviews = self.review_repo.list_by_goal(company_id, goal_id)
        emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_goal_owner = emp and goal.employee_id == emp.id

        # Blind review gating: Employee cannot see manager review if unsubmitted
        if is_goal_owner:
            reviews = [
                r
                for r in reviews
                if not (r.reviewer_role == ReviewerRole.manager and r.status != "submitted")
            ]

        return reviews

    def get_summary(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User | None = None
    ) -> dict[str, Any] | None:
        target_emp = self.employee_repo.get_by_id(employee_id, company_id)
        if target_emp is None:
            # Check if employee_id belongs to another company or doesn't exist
            raise NotFoundError("Employee profile not found.")

        # Scoping permission check
        if actor is not None:
            current_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            is_hr_or_owner = actor.role in (UserRole.hr_admin, UserRole.owner)
            if not is_hr_or_owner:
                if current_emp is None:
                    raise ForbiddenError("Not authorized to view performance summary.")
                if current_emp.id == target_emp.id:
                    pass  # Employee viewing own summary
                elif actor.role == UserRole.manager:
                    # Direct reports only or reporting chain
                    team_ids = self.employee_repo.list_direct_report_ids(company_id, current_emp.id)
                    if target_emp.id not in team_ids:
                        raise ForbiddenError(
                            "Managers can only view summaries for their direct reports."
                        )
                else:
                    raise ForbiddenError("Employees can only view their own performance summary.")

        active_cycle = self.cycle_for_employee(company_id, employee_id)
        if active_cycle is None:
            return None

        # Gather goals for active cycle
        goals = self.goal_repo.list_by_employee_and_cycle(company_id, employee_id, active_cycle.id)

        # Active PIP status
        active_pip = self.pip_repo.get_active_pip_for_employee(company_id, employee_id)
        on_pip = active_pip is not None

        # Existing finalized summary if any
        finalized_summ = self.summary_repo.get_by_employee_and_cycle(
            company_id, employee_id, active_cycle.id
        )

        # Calculate weighted progress: sum(progress * weightage / 100)
        weighted_progress = Decimal("0.00")
        for g in goals:
            weighted_progress += Decimal(str(g.progress)) * (g.weightage / Decimal("100.00"))
        weighted_progress = weighted_progress.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        # Check reviews
        completed_reviews_count = 0
        weighted_manager_rating: Decimal | None = None
        has_pending_mgr_review = False
        manager_ratings_sum = Decimal("0.00")
        total_mgr_weightage = Decimal("0.00")

        for g in goals:
            mgr_rev = self.review_repo.get_by_goal_and_role(company_id, g.id, ReviewerRole.manager)
            if mgr_rev and mgr_rev.status == "submitted":
                completed_reviews_count += 1
                manager_ratings_sum += mgr_rev.rating * (g.weightage / Decimal("100.00"))
                total_mgr_weightage += g.weightage
            else:
                has_pending_mgr_review = True

        if (
            completed_reviews_count > 0
            and not has_pending_mgr_review
            and total_mgr_weightage > Decimal("0.00")
        ):
            weighted_manager_rating = manager_ratings_sum.quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        elif completed_reviews_count > 0 and actor and actor.role != UserRole.employee:
            # Managers and HR can see partial weighted manager rating if any
            if total_mgr_weightage == Decimal("100.00"):
                weighted_manager_rating = manager_ratings_sum.quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )

        mgr_review_status = (
            "completed" if (completed_reviews_count == len(goals) and len(goals) > 0) else "pending"
        )

        # Blind review gating for employee viewing:
        emp_actor = self.employee_repo.get_by_user_id(company_id, actor.id) if actor else None
        if (
            actor
            and actor.role == UserRole.employee
            and emp_actor
            and emp_actor.id == target_emp.id
        ):
            # If not all reviews submitted, manager rating is hidden
            if has_pending_mgr_review:
                weighted_manager_rating = None

        goal_responses = [self.goal_to_response(company_id, g) for g in goals]

        return {
            "employee_id": employee_id,
            "cycle_id": active_cycle.id,
            "goals": goal_responses,
            "weighted_progress": weighted_progress,
            "weighted_manager_rating": weighted_manager_rating,
            "manager_review_status": mgr_review_status,
            "completed_reviews_count": completed_reviews_count,
            "on_pip": on_pip,
            "final_rating": finalized_summ.final_rating if finalized_summ else None,
            "overall_comments": finalized_summ.overall_comments if finalized_summ else None,
            "finalized_at": finalized_summ.finalized_at if finalized_summ else None,
        }

    def list_summaries(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, page_params: PageParams, actor: User
    ) -> tuple[list[PerformanceSummary], int, int]:
        if actor.role not in (
            UserRole.hr_admin,
            UserRole.owner,
            UserRole.manager,
        ):
            raise ForbiddenError("Not authorized to list performance summaries.")
        return self.summary_repo.list_summaries(company_id, cycle_id, page_params)

    def list_summaries_with_details(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, page_params: PageParams, actor: User
    ) -> tuple[list[PerformanceSummaryResponse], int, int]:
        name_of = company_name_formatter(self.db, company_id)
        summaries, total, pages = self.list_summaries(company_id, cycle_id, page_params, actor)
        items: list[PerformanceSummaryResponse] = []
        for s in summaries:
            emp = self.employee_repo.get_by_id_any_status(s.employee_id, company_id)
            rev_user = self.db.get(User, s.reviewed_by)
            rev_name: str | None = None
            if rev_user is not None:
                rev_emp = self.employee_repo.get_by_user_id(company_id, rev_user.id)
                if rev_emp:
                    rev_name = name_of(rev_emp)
                else:
                    rev_name = rev_user.email
            resp = PerformanceSummaryResponse(
                id=s.id,
                employee_id=s.employee_id,
                employee_name=name_of(emp) if emp else None,
                employee_code=emp.employee_code if emp else None,
                cycle_id=s.cycle_id,
                final_rating=s.final_rating,
                overall_comments=s.overall_comments,
                salary_revision_recommended=s.salary_revision_recommended,
                recommended_increment_percent=s.recommended_increment_percent,
                reviewed_by=s.reviewed_by,
                reviewed_by_name=rev_name,
                finalized_at=s.finalized_at,
            )
            items.append(resp)
        return items, total, pages

    def finalize_summary(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        data: SummaryFinalizeRequest,
        actor: User,
    ) -> PerformanceSummary:
        cycle = self.cycle_repo.get_by_id(data.cycle_id, company_id)
        if cycle is None:
            raise NotFoundError("Performance cycle not found.")

        self._require_participant(cycle, employee_id)
        existing = self.summary_repo.get_by_employee_and_cycle(company_id, employee_id, cycle.id)
        if existing is not None:
            return existing

        goals = self.goal_repo.list_by_employee_and_cycle(company_id, employee_id, cycle.id)
        if not goals:
            raise ConflictError("Cannot finalize summary for employee with no goals.")

        # A final rating decides an appraisal, so every goal must carry a real
        # manager rating: a missing one used to fall back to the self rating or
        # a flat 3.0, which put an invented number on someone's record.
        missing = [
            g
            for g in goals
            if (
                rev := self.review_repo.get_by_goal_and_role(company_id, g.id, ReviewerRole.manager)
            )
            is None
            or rev.status != "submitted"
            or rev.rating is None
        ]
        if missing:
            titles = ", ".join(g.title for g in missing[:3])
            more = f" and {len(missing) - 3} more" if len(missing) > 3 else ""
            raise ConflictError(
                f"{len(missing)} of {len(goals)} goals still have no submitted manager "
                f"review ({titles}{more}). Finalize the summary once every goal is rated."
            )

        # Calculate weighted average from manager reviews
        weighted_sum = Decimal("0.00")
        for g in goals:
            mgr_rev = self.review_repo.get_by_goal_and_role(company_id, g.id, ReviewerRole.manager)
            assert mgr_rev is not None and mgr_rev.rating is not None  # checked above
            weighted_sum += mgr_rev.rating * (g.weightage / Decimal("100.00"))

        final_rating = weighted_sum.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

        summary = self.summary_repo.create(
            company_id=company_id,
            employee_id=employee_id,
            cycle_id=cycle.id,
            final_rating=final_rating,
            overall_comments=data.overall_comments,
            salary_revision_recommended=data.salary_revision_recommended,
            recommended_increment_percent=data.recommended_increment_percent,
            reviewed_by=actor.id,
            finalized_at=utcnow(),
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_SUMMARY_FINALIZED",
            entity_type="performance_summary",
            entity_id=summary.id,
            details={"final_rating": str(summary.final_rating)},
        )
        self.db.commit()
        return summary

    def get_report(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID | None = None
    ) -> PerformanceReportResponse:
        """10.3: the report for one cycle: the one asked for, else the most recently started
        active cycle."""
        if cycle_id is not None:
            active_cycle = self.cycle_repo.get_by_id(cycle_id, company_id)
            if active_cycle is None:
                raise NotFoundError("Performance cycle not found.")
        else:
            actives = self.cycle_repo.active_cycles(company_id)
            active_cycle = actives[0] if actives else None
        if active_cycle is None:
            return PerformanceReportResponse(
                active_cycle=None,
                total_employees=0,
                completed_reviews=0,
                completion_rate_percent=Decimal("0.00"),
                rating_distribution={},
            )

        employees, total_emp, _ = self.employee_repo.list_employees(
            company_id=company_id,
            q=None,
            department_id=None,
            is_active=True,
            level=None,
            employment_type=None,
            reporting_manager_id=None,
            sort=None,
            page_params=PageParams(page=1, limit=1000),
        )

        members = self.participant_ids(active_cycle)
        if members is not None:  # 9.4: a cycle for one group counts only its members
            employees = [e for e in employees if e.id in members]
            total_emp = len(employees)

        completed_count = 0
        distribution: dict[str, int] = {"1-2": 0, "2-3": 0, "3-4": 0, "4-5": 0}

        for emp in employees:
            summ = self.summary_repo.get_by_employee_and_cycle(company_id, emp.id, active_cycle.id)
            if summ is not None:
                completed_count += 1
                r = float(summ.final_rating)
                if r < 2.0:
                    distribution["1-2"] += 1
                elif r < 3.0:
                    distribution["2-3"] += 1
                elif r < 4.0:
                    distribution["3-4"] += 1
                else:
                    distribution["4-5"] += 1

        rate = (
            Decimal(completed_count * 100 / total_emp).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if total_emp > 0
            else Decimal("0.00")
        )

        return PerformanceReportResponse(
            active_cycle=PerformanceCycleResponse.model_validate(active_cycle),
            total_employees=total_emp,
            completed_reviews=completed_count,
            completion_rate_percent=rate,
            rating_distribution=distribution,
        )

    # 6. Performance Improvement Plans (PIP)
    def _pip_to_response(
        self,
        pip: PerformancePIP,
        company_id: uuid.UUID,
        name_of: Callable[[Employee], str] | None = None,
    ) -> PerformancePIPResponse:
        """``name_of``: the company's name formatter, passed in by list callers so it is
        read once per request."""
        if name_of is None:
            name_of = company_name_formatter(self.db, company_id)
        emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
        mentor = (
            self.employee_repo.get_by_id_any_status(pip.mentor_id, company_id)
            if pip.mentor_id
            else None
        )
        evaluator_name = None
        if pip.evaluated_by:
            eval_emp = self.employee_repo.get_by_user_id(company_id, pip.evaluated_by)
            if eval_emp:
                evaluator_name = name_of(eval_emp)

        return PerformancePIPResponse(
            id=pip.id,
            employee_id=pip.employee_id,
            employee_name=name_of(emp) if emp else None,
            employee_code=emp.employee_code if emp else None,
            mentor_id=pip.mentor_id,
            mentor_name=name_of(mentor) if mentor else None,
            title=pip.title,
            description=pip.description,
            milestones_kpis=pip.milestones_kpis,
            start_date=pip.start_date,
            end_date=pip.end_date,
            previous_end_date=pip.previous_end_date,
            extension_reason=pip.extension_reason,
            status=pip.status,
            outcome_notes=pip.outcome_notes,
            evaluated_at=pip.evaluated_at,
            evaluated_by=pip.evaluated_by,
            evaluated_by_name=evaluator_name,
            created_at=pip.created_at,
        )

    def create_pip(
        self, company_id: uuid.UUID, data: PIPCreateRequest, actor: User
    ) -> PerformancePIPResponse:
        emp = self.employee_repo.get_by_id(data.employee_id, company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")

        # Authority check before checking active PIP state
        from app.core.approval_authority import can_approve_for

        can_approve_for(self.db, actor, emp)

        # Validate mentor if provided: must exist in same company and be active
        mentor = None
        if data.mentor_id is not None:
            mentor = self.employee_repo.get_by_id_any_status(data.mentor_id, company_id)
            if mentor is None:
                raise NotFoundError("Mentor employee not found.")
            if not mentor.is_active:
                raise ConflictError("Mentor employee is inactive.")

        # Check if already has an open PIP (draft, active, or extended)
        existing = self.pip_repo.get_open_pip_for_employee(company_id, data.employee_id)
        if existing is not None:
            raise ConflictError(
                "Employee already has an active Performance Improvement Plan (PIP)."
            )

        pip = self.pip_repo.create(
            company_id=company_id,
            employee_id=data.employee_id,
            mentor_id=data.mentor_id,
            title=data.title,
            description=data.description,
            milestones_kpis=data.milestones_kpis,
            start_date=data.start_date,
            end_date=data.end_date,
            status="draft",
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PIP_INITIATED",
            entity_type="performance_pip",
            entity_id=pip.id,
            details={"employee_id": str(data.employee_id), "end_date": str(data.end_date)},
        )

        # Notify employee and mentor
        if emp.user_id:
            self.notifications.notify(
                company_id=company_id,
                user_id=emp.user_id,
                type="pip_created",
                title="Performance Improvement Plan Initiated",
                message=f"A Performance Improvement Plan '{pip.title}' has been initiated.",
                entity_type="performance_pip",
                entity_id=pip.id,
                action_url="/performance",
            )
        if mentor and mentor.user_id:
            self.notifications.notify(
                company_id=company_id,
                user_id=mentor.user_id,
                type="pip_created",
                recipient="mentor",
                title="Assigned as PIP Mentor",
                message=(
                    f"You have been assigned as mentor for {emp.first_name}'s PIP '{pip.title}'."
                ),
                entity_type="performance_pip",
                entity_id=pip.id,
                action_url="/performance",
            )

        self.db.commit()
        return self._pip_to_response(pip, company_id)

    def activate_pip(
        self, company_id: uuid.UUID, pip_id: uuid.UUID, actor: User
    ) -> PerformancePIPResponse:
        pip = self.pip_repo.get_by_id(pip_id, company_id)
        if pip is None:
            raise NotFoundError("PIP not found.")

        emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
        from app.core.approval_authority import can_approve_for

        if not emp or not can_approve_for(self.db, actor, emp):
            raise ForbiddenError("Not authorized to activate this PIP.")

        if pip.status != "draft":
            raise ConflictError(f"Cannot activate PIP with status '{pip.status}'.")

        existing = self.pip_repo.get_active_pip_for_employee(company_id, pip.employee_id)
        if existing is not None and existing.id != pip.id:
            raise ConflictError(
                "Employee already has an active Performance Improvement Plan (PIP)."
            )

        self.pip_repo.update(pip, status="active")
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PIP_ACTIVATED",
            entity_type="performance_pip",
            entity_id=pip.id,
            details={"employee_id": str(pip.employee_id)},
        )
        self.db.commit()
        return self._pip_to_response(pip, company_id)

    def extend_pip(
        self,
        company_id: uuid.UUID,
        pip_id: uuid.UUID,
        data: PIPExtendRequest,
        actor: User,
    ) -> PerformancePIPResponse:
        pip = self.pip_repo.get_by_id(pip_id, company_id)
        if pip is None:
            raise NotFoundError("PIP not found.")

        emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
        from app.core.approval_authority import can_approve_for

        if not emp or not can_approve_for(self.db, actor, emp):
            raise ForbiddenError("Not authorized to extend this PIP.")

        if pip.status not in ("active", "extended"):
            raise ConflictError(f"Cannot extend PIP with status '{pip.status}'.")

        if not data.reason or not data.reason.strip():
            raise ValidationError("Extension reason is required.")

        if data.new_end_date <= pip.end_date:
            raise ValidationError("New end date must be later than current end date.")

        prev_end = pip.end_date
        self.pip_repo.update(
            pip,
            status="extended",
            previous_end_date=prev_end,
            end_date=data.new_end_date,
            extension_reason=data.reason.strip(),
        )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PIP_EXTENDED",
            entity_type="performance_pip",
            entity_id=pip.id,
            details={
                "previous_end_date": str(prev_end),
                "new_end_date": str(data.new_end_date),
                "reason": data.reason.strip(),
            },
        )
        self.db.commit()
        return self._pip_to_response(pip, company_id)

    def list_pips(
        self, company_id: uuid.UUID, employee_id: uuid.UUID | None = None, status: str | None = None
    ) -> list[PerformancePIPResponse]:
        pips = self.pip_repo.list_pips(company_id, employee_id, status)
        name_of = company_name_formatter(self.db, company_id)
        return [self._pip_to_response(p, company_id, name_of) for p in pips]

    def _can_see_pips_of(self, company_id: uuid.UUID, actor: User, employee: Employee) -> bool:
        """HR level sees every PIP; anyone sees their own; a manager sees PIPs of
        employees whose reporting chain they are in (BUG-069)."""
        if actor.role in (UserRole.hr_admin, UserRole.owner):
            return True
        own = self.employee_repo.get_by_user_id(company_id, actor.id)
        if own is not None and own.id == employee.id:
            return True
        if actor.role != UserRole.manager:
            return False
        from app.core.approval_authority import can_approve_for

        try:
            return can_approve_for(self.db, actor, employee)
        except ForbiddenError:
            return False

    def list_pips_for(
        self,
        company_id: uuid.UUID,
        actor: User,
        employee_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> list[PerformancePIPResponse]:
        pips = self.pip_repo.list_pips(company_id, employee_id, status)
        visible = []
        cache: dict[uuid.UUID, bool] = {}
        for pip in pips:
            if pip.employee_id not in cache:
                emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
                cache[pip.employee_id] = bool(emp and self._can_see_pips_of(company_id, actor, emp))
            if cache[pip.employee_id]:
                visible.append(pip)
        name_of = company_name_formatter(self.db, company_id)
        return [self._pip_to_response(p, company_id, name_of) for p in visible]

    def get_active_pip_for(
        self, company_id: uuid.UUID, actor: User, employee_id: uuid.UUID
    ) -> PerformancePIPResponse | None:
        """Another company's (or a missing) employee is 404; one the caller may not
        see is 403 (rule 6.4 R4)."""
        emp = self.employee_repo.get_by_id_any_status(employee_id, company_id)
        if emp is None:
            raise NotFoundError("Employee profile not found.")
        if not self._can_see_pips_of(company_id, actor, emp):
            raise ForbiddenError("You can only view PIPs of yourself or your team.")
        return self.get_active_pip(company_id, employee_id)

    def get_active_pip(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> PerformancePIPResponse | None:
        p = self.pip_repo.get_active_pip_for_employee(company_id, employee_id)
        if p is None:
            return None
        return self._pip_to_response(p, company_id)

    def evaluate_pip(
        self, company_id: uuid.UUID, pip_id: uuid.UUID, data: PIPEvaluateRequest, actor: User
    ) -> PerformancePIPResponse:
        pip = self.pip_repo.get_by_id(pip_id, company_id)
        if pip is None:
            raise NotFoundError("PIP record not found.")

        from app.core.approval_authority import can_approve_for

        emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
        if not emp or not can_approve_for(self.db, actor, emp):
            raise ForbiddenError("Not authorized to approve this request.")

        if pip.status == "draft":
            raise ConflictError("Draft PIP cannot be evaluated. It must be activated first.")

        if pip.status in ("passed", "failed", "cancelled"):
            raise ConflictError(f"PIP has already been evaluated (current status: {pip.status}).")

        if pip.status not in ("active", "extended"):
            raise ConflictError(f"Cannot evaluate PIP with status '{pip.status}'.")

        self.pip_repo.update(
            pip,
            status=data.outcome,
            outcome_notes=data.outcome_notes,
            evaluated_at=utcnow(),
            evaluated_by=actor.id,
        )

        if data.outcome == "failed" and emp:
            self.employee_repo.update(
                emp,
                pending_separation=True,
            )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=f"PIP_{data.outcome.upper()}",
            entity_type="performance_pip",
            entity_id=pip.id,
            details={"outcome": data.outcome, "notes": data.outcome_notes},
        )

        if data.outcome != "failed" and emp and emp.user_id:
            self.notifications.notify(
                company_id=company_id,
                user_id=emp.user_id,
                type="pip_evaluated",
                title="Performance Improvement Plan Evaluated",
                message=f"Your PIP '{pip.title}' has been evaluated: {data.outcome}.",
                entity_type="performance_pip",
                entity_id=pip.id,
                action_url="/performance",
            )

        self.db.commit()
        return self._pip_to_response(pip, company_id)

    def add_pip_checkin(
        self,
        company_id: uuid.UUID,
        pip_id: uuid.UUID,
        data: PIPCheckInCreateRequest,
        actor: User,
    ) -> PerformancePIPCheckIn:
        pip = self.pip_repo.get_by_id(pip_id, company_id)
        if pip is None:
            raise NotFoundError("PIP not found.")

        emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
        if not emp:
            raise NotFoundError("Employee not found.")

        # Authority: Only the PIP's manager, the mentor, hr_admin and owner can add one
        actor_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_mentor = (
            pip.mentor_id is not None and actor_emp is not None and actor_emp.id == pip.mentor_id
        )

        if not is_mentor:
            from app.core.approval_authority import can_approve_for

            can_approve_for(self.db, actor, emp)

        if not data.note or not data.note.strip():
            raise ValidationError("Check-in note cannot be empty.")
        if len(data.note.strip()) > 2000:
            raise ValidationError("Check-in note exceeds 2000 characters.")

        checkin = self.pip_repo.create_checkin(
            company_id=company_id,
            pip_id=pip.id,
            note=data.note.strip(),
            created_by=actor.id,
        )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PIP_CHECKIN_ADDED",
            entity_type="performance_pip_checkin",
            entity_id=checkin.id,
            details={"pip_id": str(pip.id)},
        )
        self.db.commit()
        return checkin

    def list_pip_checkins(
        self, company_id: uuid.UUID, pip_id: uuid.UUID, actor: User
    ) -> list[PerformancePIPCheckIn]:
        pip = self.pip_repo.get_by_id(pip_id, company_id)
        if pip is None:
            raise NotFoundError("PIP not found.")

        emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
        if not emp:
            raise NotFoundError("Employee not found.")

        actor_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_own = actor_emp is not None and actor_emp.id == pip.employee_id
        is_mentor = (
            pip.mentor_id is not None and actor_emp is not None and actor_emp.id == pip.mentor_id
        )

        if not (is_own or is_mentor):
            from app.core.approval_authority import can_approve_for

            can_approve_for(self.db, actor, emp)

        return self.pip_repo.list_checkins(company_id, pip.id)

    def decide_pip_separation(
        self,
        company_id: uuid.UUID,
        pip_id: uuid.UUID,
        data: PIPSeparationDecisionRequest,
        actor: User,
    ) -> Any:
        from app.modules.hr.models import ResignationStatus
        from app.modules.hr.service import EmployeeService

        pip = self.pip_repo.get_by_id(pip_id, company_id)
        if pip is None:
            raise NotFoundError("PIP record not found.")

        if pip.status != "failed":
            raise ConflictError(
                f"PIP has status '{pip.status}', must be 'failed' to make a separation decision."
            )

        # Second-approver rule: evaluator cannot confirm separation
        if pip.evaluated_by == actor.id and actor.role != UserRole.owner:
            raise ForbiddenError("Evaluator cannot decide separation for this PIP.")

        emp = self.employee_repo.get_by_id_any_status(pip.employee_id, company_id)
        if not emp:
            raise NotFoundError("Employee not found.")

        today = company_today(self.db, company_id, now=utcnow())
        notes = data.reason
        lwd: date | None = None
        notice_choice: str | None = None

        if data.decision == "separate":
            if data.last_working_date is None:
                raise ValidationError("last_working_date is required for separation.")
            if data.last_working_date < today:
                raise ValidationError("last_working_date cannot be in the past.")
            if data.last_working_date > today + timedelta(days=180):
                raise ValidationError(
                    "last_working_date cannot be more than 180 days in the future."
                )

            notice_choice = data.notice_choice or "served"
            if notice_choice not in ("served", "waived", "pay_in_lieu"):
                raise ValidationError(f"Invalid notice_choice: {notice_choice}")

            lwd = data.last_working_date
            notice_waived = notice_choice == "waived"

            self.employee_repo.update(
                emp,
                resignation_status=ResignationStatus.approved,
                separation_type="pip_failed",
                termination_reason=f"Failed Performance Improvement Plan: {pip.title}",
                last_working_date=lwd,
                notice_waived=notice_waived,
                notice_recovery_days=0,
                pending_separation=False,
            )
            if lwd == today:
                EmployeeService(self.db).apply_exit(company_id, emp.id, actor=actor, commit=False)

        elif data.decision == "extend":
            if not data.reason or len(data.reason.strip()) < 1 or len(data.reason) > 500:
                raise ValidationError("Reason is required for extend (1 to 500 characters).")
            if data.new_end_date is None:
                raise ValidationError("new_end_date is required to extend PIP.")
            if data.new_end_date <= pip.end_date:
                raise ValidationError("new_end_date must be later than the current PIP end date.")

            notes = data.reason.strip()
            self.pip_repo.update(
                pip,
                status="extended",
                previous_end_date=pip.end_date,
                end_date=data.new_end_date,
                extension_reason=notes,
            )
            self.employee_repo.update(
                emp,
                pending_separation=False,
            )

        elif data.decision == "retain":
            if not data.reason or len(data.reason.strip()) < 1 or len(data.reason) > 500:
                raise ValidationError("Reason is required for retain (1 to 500 characters).")

            notes = data.reason.strip()
            self.employee_repo.update(
                emp,
                pending_separation=False,
            )

        else:
            raise ValidationError(
                f"Invalid decision '{data.decision}'. Must be separate, extend, or retain."
            )

        decision_row = self.pip_repo.create_decision(
            company_id=company_id,
            pip_id=pip.id,
            decision=data.decision,
            decided_by=actor.id,
            decided_at=utcnow(),
            last_working_date=lwd,
            notice_choice=notice_choice,
            notes=notes,
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PIP_SEPARATION_DECISION",
            entity_type="performance_pip",
            entity_id=pip.id,
            details={
                "decision": data.decision,
                "notes": notes,
                "last_working_date": str(lwd) if lwd else None,
                "notice_choice": notice_choice,
            },
        )

        self.db.commit()

        # Notify employee after commit
        if emp and emp.user_id:
            try:
                self.notifications.notify(
                    company_id=company_id,
                    user_id=emp.user_id,
                    type="pip_separation_decision",
                    title="PIP Decision Update",
                    message=(
                        f"A decision of '{data.decision}' has been made for your PIP '{pip.title}'."
                    ),
                    entity_type="performance_pip",
                    entity_id=pip.id,
                    action_url="/performance",
                )
                self.db.commit()
            except Exception:
                pass

        return decision_row


class PerformanceConfigService:
    """WP26: the company's question bank and each cycle's review settings.

    Question versioning: a question version that a non-draft cycle asks is frozen.
    Changing its wording, competency, answer type or audience writes a new version
    (same ``root_id``, version + 1) that becomes the bank's current one; draft cycles
    move to the new version, active and closed cycles keep the one they opened with,
    and their answers keep pointing at it. Ticking, unticking and reordering only
    change the bank, never what a past review asked, so they never make a version."""

    CONTENT_FIELDS = ("text", "competency", "answer_type", "applies_to")

    def __init__(self, db: Session):
        self.db = db
        self.repo = PerformanceQuestionRepository(db)
        self.cycle_repo = PerformanceCycleRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.audit = AuditService(db)

    # -- the bank -------------------------------------------------------------

    def _ensure_bank(self, company_id: uuid.UUID) -> bool:
        from app.db.seed.performance_questions import seed_performance_questions

        return seed_performance_questions(self.db, company_id) > 0

    def list_questions(self, company_id: uuid.UUID) -> list[PerformanceQuestion]:
        if self._ensure_bank(company_id):
            self.db.commit()
        return self.repo.current_questions(company_id)

    def _get(self, company_id: uuid.UUID, question_id: uuid.UUID) -> PerformanceQuestion:
        question = self.repo.get_current(company_id, question_id)
        if question is None:
            raise NotFoundError("Question not found.")
        return question

    def create_question(
        self, company_id: uuid.UUID, data: QuestionCreate, actor: User
    ) -> PerformanceQuestion:
        self._ensure_bank(company_id)
        new_id = uuid.uuid4()
        question = PerformanceQuestion(
            id=new_id,
            company_id=company_id,
            root_id=new_id,
            version=1,
            is_current=True,
            text=data.text.strip(),
            competency=data.competency.strip(),
            answer_type=data.answer_type,
            applies_to=data.applies_to,
            # "+ Write my own" adds at the bottom of the bank.
            display_order=self.repo.max_order(company_id) + 1,
            is_active=data.is_active,
        )
        self.repo.add(question)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_QUESTION_CREATED",
            entity_type="performance_question",
            entity_id=question.id,
            details={"competency": question.competency, "answer_type": question.answer_type},
        )
        self.db.commit()
        return question

    def update_question(
        self, company_id: uuid.UUID, question_id: uuid.UUID, data: QuestionUpdate, actor: User
    ) -> PerformanceQuestion:
        question = self._get(company_id, question_id)
        changes: dict[str, Any] = {}
        for field in self.CONTENT_FIELDS:
            value = getattr(data, field)
            if value is None:
                continue
            if isinstance(value, str):
                value = value.strip()
            if value != getattr(question, field):
                changes[field] = value

        result = question
        versioned = False
        if changes:
            links = self.repo.links_for_question(company_id, [question.id])
            frozen = any(status != CycleStatus.draft for _, status in links)
            if frozen:
                # A cycle that has opened asked this version: keep it, write the next one.
                result = PerformanceQuestion(
                    id=uuid.uuid4(),
                    company_id=company_id,
                    root_id=question.root_id,
                    version=question.version + 1,
                    is_current=True,
                    text=question.text,
                    competency=question.competency,
                    answer_type=question.answer_type,
                    applies_to=question.applies_to,
                    display_order=question.display_order,
                    is_active=question.is_active,
                )
                for field, value in changes.items():
                    setattr(result, field, value)
                question.is_current = False
                self.db.flush()
                self.repo.add(result)
                # Draft cycles have not asked anything yet: they move to the new wording.
                for link, status in links:
                    if status == CycleStatus.draft:
                        link.question_id = result.id
                self.db.flush()
                versioned = True
            else:
                for field, value in changes.items():
                    setattr(question, field, value)
        if data.is_active is not None:
            result.is_active = data.is_active
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_QUESTION_UPDATED",
            entity_type="performance_question",
            entity_id=result.root_id,
            details={
                "fields": sorted(changes) + (["is_active"] if data.is_active is not None else []),
                "new_version": result.version if versioned else None,
            },
        )
        self.db.commit()
        return result

    def delete_question(self, company_id: uuid.UUID, question_id: uuid.UUID, actor: User) -> None:
        question = self._get(company_id, question_id)
        versions = self.repo.versions(company_id, question.root_id)
        if self.repo.links_for_question(company_id, [v.id for v in versions]):
            raise ConflictError(
                "A cycle asks this question, so it cannot be deleted. Untick it instead."
            )
        now = utcnow()
        for version in versions:
            version.deleted_at = now
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_QUESTION_DELETED",
            entity_type="performance_question",
            entity_id=question.root_id,
            details={},
        )
        self.db.commit()

    def reorder_questions(
        self, company_id: uuid.UUID, ids: list[uuid.UUID], actor: User
    ) -> list[PerformanceQuestion]:
        current = {q.id: q for q in self.repo.current_questions(company_id)}
        if len(ids) != len(set(ids)) or set(ids) != set(current):
            raise ValidationError("Send every question in the bank exactly once.")
        for order, question_id in enumerate(ids, start=1):
            current[question_id].display_order = order
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_QUESTIONS_REORDERED",
            entity_type="performance_question",
            entity_id=None,
            details={"count": len(ids)},
        )
        self.db.commit()
        return self.repo.current_questions(company_id)

    # -- a cycle's settings ---------------------------------------------------

    def attach_ticked_questions(self, cycle: PerformanceCycle) -> None:
        """Give a new cycle the bank's ticked questions. Flushes, never commits."""
        self._ensure_bank(cycle.company_id)
        ticked = [q.id for q in self.repo.current_questions(cycle.company_id) if q.is_active]
        self.repo.replace_cycle_links(cycle.company_id, cycle.id, ticked)

    def _cycle(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> PerformanceCycle:
        cycle = self.cycle_repo.get_by_id(cycle_id, company_id)
        if cycle is None:
            raise NotFoundError("Performance cycle not found.")
        return cycle

    def config(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> CycleConfigOut:
        cycle = self._cycle(company_id, cycle_id)
        return self._config_out(cycle)

    def _config_out(self, cycle: PerformanceCycle) -> CycleConfigOut:
        links = self.repo.cycle_links(cycle.company_id, cycle.id)
        return CycleConfigOut(
            cycle_id=cycle.id,
            status=cycle.status,
            cycle_type=cycle.cycle_type,
            rating_scale=cycle.rating_scale,
            rating_labels=cycle_labels(cycle),
            self_review_enabled=cycle.self_review_enabled,
            reviewers=cycle.reviewers,
            min_service_months=cycle.min_service_months,
            section_weightages={k: int(v) for k, v in (cycle.section_weightages or {}).items()},
            weightage_total=weightage_total(cycle),
            questions=[QuestionOut.model_validate(link.question) for link in links],
        )

    def update_config(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, data: CycleConfigWrite, actor: User
    ) -> CycleConfigOut:
        cycle = self._cycle(company_id, cycle_id)
        if cycle.status != CycleStatus.draft:
            raise ConflictError(
                "A cycle's review settings can only be changed while it is a draft."
            )
        sent = data.model_fields_set

        scale = data.rating_scale or cycle.rating_scale
        if "rating_labels" in sent and data.rating_labels is not None:
            labels = [label.strip() for label in data.rating_labels]
        elif data.rating_scale is not None and data.rating_scale != cycle.rating_scale:
            labels = list(DEFAULT_RATING_LABELS[scale])
        else:
            labels = cycle_labels(cycle)
        if any(not label or len(label) > 50 for label in labels):
            raise ValidationError("Each rating label needs 1 to 50 characters.")
        points = SCALE_POINTS[scale]
        if points is not None and len(labels) != points:
            raise ValidationError(f"This rating scale has {points} points: give {points} labels.")

        self_on = (
            data.self_review_enabled
            if data.self_review_enabled is not None
            else cycle.self_review_enabled
        )
        reviewers = data.reviewers or cycle.reviewers
        if reviewers == "self" and not self_on:
            raise ValidationError("Self review is off, so the reviewers cannot be self only.")

        weightages = cycle.section_weightages
        if data.section_weightages is not None:
            cleaned: dict[str, int] = {}
            for name, weight in data.section_weightages.items():
                key = name.strip()
                if not key or len(key) > 50:
                    raise ValidationError("Each section name needs 1 to 50 characters.")
                if not 0 <= weight <= 100:
                    raise ValidationError("Each section weightage must be between 0 and 100.")
                if key in cleaned:
                    raise ValidationError(f"The section '{key}' is listed twice.")
                cleaned[key] = weight
            weightages = cleaned

        if data.question_ids is not None:
            if len(data.question_ids) != len(set(data.question_ids)):
                raise ValidationError("A question can be in a cycle only once.")
            for question_id in data.question_ids:
                if self.repo.get_current(company_id, question_id) is None:
                    raise ValidationError("A chosen question is not in the question bank.")
            self.repo.replace_cycle_links(company_id, cycle.id, data.question_ids)

        if data.cycle_type is not None:
            cycle.cycle_type = data.cycle_type
        cycle.rating_scale = scale
        cycle.rating_labels = labels
        cycle.self_review_enabled = self_on
        cycle.reviewers = reviewers
        if data.min_service_months is not None:
            cycle.min_service_months = data.min_service_months
        cycle.section_weightages = weightages
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_CYCLE_SETTINGS_UPDATED",
            entity_type="performance_cycle",
            entity_id=cycle.id,
            details={"fields": sorted(sent)},
        )
        self.db.commit()
        return self._config_out(cycle)

    # -- answers --------------------------------------------------------------

    def submit_answers(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, data: AnswersSubmit, actor: User
    ) -> list[AnswerOut]:
        cycle = self._cycle(company_id, cycle_id)
        employee = self.employee_repo.get_by_id(data.employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        role = data.reviewer_role
        actor_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        if role == "self":
            if actor_emp is None or actor_emp.id != employee.id:
                raise ForbiddenError("A self review can only be written by that employee.")
        else:
            is_manager = actor_emp is not None and employee.reporting_manager_id == actor_emp.id
            hr_without_manager = (
                actor.role in (UserRole.hr_admin, UserRole.owner)
                and employee.reporting_manager_id is None
                and (actor_emp is None or actor_emp.id != employee.id)
            )
            if not (is_manager or hr_without_manager):
                raise ForbiddenError("Only the employee's reporting manager can write this review.")
        if cycle.status != CycleStatus.active:
            raise ConflictError("Answers can only be given while the cycle is active.")
        if not role_allowed(cycle, role):
            raise ConflictError(
                "Self review is switched off for this cycle."
                if role == "self"
                else "This cycle has no manager reviews."
            )
        PerformanceService(self.db)._require_participant(cycle, employee.id)
        deadline = cycle.self_review_deadline if role == "self" else cycle.manager_review_deadline
        if deadline is not None and company_today(self.db, company_id, now=utcnow()) > deadline:
            raise ConflictError(f"The review deadline ({deadline}) has passed.")

        asked = {
            link.question_id: link.question for link in self.repo.cycle_links(company_id, cycle.id)
        }
        done = self.repo.answered_question_ids(company_id, cycle.id, employee.id, role)
        points = len(cycle_labels(cycle))
        seen: set[uuid.UUID] = set()
        now = utcnow()
        for item in data.answers:
            question = asked.get(item.question_id)
            if question is None:
                raise ValidationError("This cycle does not ask one of the questions answered.")
            if item.question_id in seen:
                raise ValidationError("A question is answered twice.")
            seen.add(item.question_id)
            if question.applies_to not in (role, "both"):
                raise ValidationError(f"The question '{question.text}' is not for a {role} review.")
            if item.question_id in done:
                raise ConflictError(f"The question '{question.text}' is already answered.")
            if question.answer_type == "rating":
                if item.rating is None or not 1 <= item.rating <= points:
                    raise ValidationError(f"Rate '{question.text}' from 1 to {points}.")
                value: dict[str, Any] = {"rating": item.rating}
            elif question.answer_type == "yes_no":
                if item.yes_no is None:
                    raise ValidationError(f"Answer '{question.text}' with yes or no.")
                value = {"yes_no": item.yes_no}
            else:
                if not item.text or not item.text.strip():
                    raise ValidationError(f"Write an answer to '{question.text}'.")
                value = {"text_answer": item.text.strip()}
            self.repo.add(
                PerformanceAnswer(
                    company_id=company_id,
                    cycle_id=cycle.id,
                    employee_id=employee.id,
                    reviewer_id=actor.id,
                    reviewer_role=role,
                    question_id=question.id,
                    submitted_at=now,
                    **value,
                )
            )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PERFORMANCE_ANSWERS_SUBMITTED",
            entity_type="performance_cycle",
            entity_id=cycle.id,
            details={"employee_id": str(employee.id), "role": role, "count": len(seen)},
        )
        self.db.commit()
        return self._answers_out(company_id, cycle.id, employee.id)

    def list_answers(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> list[AnswerOut]:
        self._cycle(company_id, cycle_id)
        employee = self.employee_repo.get_by_id(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            actor_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            allowed = actor_emp is not None and (
                actor_emp.id == employee.id or employee.reporting_manager_id == actor_emp.id
            )
            if not allowed:
                # Not allowed reads the same as missing.
                raise NotFoundError("Employee not found.")
        return self._answers_out(company_id, cycle_id, employee_id)

    def _answers_out(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[AnswerOut]:
        return [
            AnswerOut(
                question_id=answer.question_id,
                question_version=answer.question.version,
                question_text=answer.question.text,
                competency=answer.question.competency,
                answer_type=answer.question.answer_type,
                reviewer_role=answer.reviewer_role,
                rating=answer.rating,
                yes_no=answer.yes_no,
                text=answer.text_answer,
                submitted_at=answer.submitted_at,
            )
            for answer in self.repo.answers(company_id, cycle_id, employee_id)
        ]
