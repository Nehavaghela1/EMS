import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.modules.hr.repository import EmployeeRepository
from app.modules.identity.models import PermissionLevel, PermissionScope, User, UserRole
from app.modules.performance.models import CycleStatus
from app.modules.performance.schemas import (
    AnswerOut,
    AnswersSubmit,
    CycleConfigOut,
    CycleConfigWrite,
    CycleParticipantOut,
    GoalProgressHistoryResponse,
    GoalProgressUpdateRequest,
    GoalRejectRequest,
    GoalsCreateRequest,
    GoalUpdateRequest,
    ManagerReviewRequest,
    PerformanceCycleCreateRequest,
    PerformanceCycleResponse,
    PerformanceCycleUpdateRequest,
    PerformanceGoalResponse,
    PerformancePIPResponse,
    PerformanceReportResponse,
    PerformanceReviewResponse,
    PerformanceSummaryDetailResponse,
    PerformanceSummaryResponse,
    PIPCheckInCreateRequest,
    PIPCheckInResponse,
    PIPCreateRequest,
    PIPEvaluateRequest,
    PIPExtendRequest,
    PIPSeparationDecisionRequest,
    PIPSeparationDecisionResponse,
    QuestionCreate,
    QuestionOrder,
    QuestionOut,
    QuestionUpdate,
    ReviewReopenRequest,
    SelfReviewRequest,
    SummaryFinalizeRequest,
)
from app.modules.performance.service import PerformanceConfigService, PerformanceService

performance_router = APIRouter(prefix="/performance", tags=["Performance Management"])


# --- Routes 67-69: Cycles --------------------------------------------------


@performance_router.get("/cycles", response_model=Page[PerformanceCycleResponse])
def list_performance_cycles(
    status_filter: CycleStatus | None = Query(default=None, alias="status_filter"),
    template_id: uuid.UUID | None = Query(default=None),
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.cycles", PermissionLevel.view)),
):
    service = PerformanceService(db)
    cycles, total, pages = service.list_cycles(user.company_id, params, status_filter, template_id)
    items = [PerformanceCycleResponse.model_validate(c) for c in cycles]
    return Page(
        items=items,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@performance_router.post("/cycles", response_model=PerformanceCycleResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_performance_cycle(
    request: Request,
    data: PerformanceCycleCreateRequest,
    db: Session = Depends(get_tenant_db),
    # 9A F: creating a cycle is running one (operate); changing its settings is configure.
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PerformanceService(db)
    cycle = service.create_cycle(user.company_id, data, user)
    return PerformanceCycleResponse.model_validate(cycle)


@performance_router.put("/cycles/{id}", response_model=PerformanceCycleResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_performance_cycle(
    request: Request,
    id: uuid.UUID,
    data: PerformanceCycleUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
):
    service = PerformanceService(db)
    cycle = service.update_cycle(user.company_id, id, data, user)
    return PerformanceCycleResponse.model_validate(cycle)


# --- WP26: the question bank and each cycle's review settings ---------------

_CONFIGURE_CYCLES = require_permission(
    "performance.cycles", PermissionLevel.configure, PermissionScope.company
)
# 9A F: the question bank is template work, granted apart from running cycles.
_CONFIGURE_TEMPLATES = require_permission(
    "performance.templates", PermissionLevel.configure, PermissionScope.company
)


@performance_router.get("/questions", response_model=list[QuestionOut])
def list_performance_questions(
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.cycles", PermissionLevel.view)),
):
    questions = PerformanceConfigService(db).list_questions(user.company_id)
    return [QuestionOut.model_validate(q) for q in questions]


@performance_router.post("/questions", response_model=QuestionOut, status_code=201)
def create_performance_question(
    data: QuestionCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_CONFIGURE_TEMPLATES),
):
    question = PerformanceConfigService(db).create_question(user.company_id, data, user)
    return QuestionOut.model_validate(question)


@performance_router.put("/questions/order", response_model=list[QuestionOut])
def reorder_performance_questions(
    data: QuestionOrder,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_CONFIGURE_TEMPLATES),
):
    questions = PerformanceConfigService(db).reorder_questions(user.company_id, data.ids, user)
    return [QuestionOut.model_validate(q) for q in questions]


@performance_router.patch("/questions/{question_id}", response_model=QuestionOut)
def update_performance_question(
    question_id: uuid.UUID,
    data: QuestionUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_CONFIGURE_TEMPLATES),
):
    question = PerformanceConfigService(db).update_question(
        user.company_id, question_id, data, user
    )
    return QuestionOut.model_validate(question)


@performance_router.delete("/questions/{question_id}", status_code=204)
def delete_performance_question(
    question_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_CONFIGURE_TEMPLATES),
):
    PerformanceConfigService(db).delete_question(user.company_id, question_id, user)


@performance_router.get("/cycles/{id}/config", response_model=CycleConfigOut)
def get_cycle_config(
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.cycles", PermissionLevel.view)),
):
    return PerformanceConfigService(db).config(user.company_id, id)


@performance_router.put("/cycles/{id}/config", response_model=CycleConfigOut)
def update_cycle_config(
    id: uuid.UUID,
    data: CycleConfigWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_CONFIGURE_CYCLES),
):
    return PerformanceConfigService(db).update_config(user.company_id, id, data, user)


@performance_router.get("/cycles/{id}/participants", response_model=list[CycleParticipantOut])
def list_cycle_participants(
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
):
    employees = PerformanceService(db).participants(user.company_id, id)
    return [CycleParticipantOut(employee_id=e.id, hire_date=e.hire_date) for e in employees]


@performance_router.post("/cycles/{id}/answers", response_model=list[AnswerOut], status_code=201)
def submit_cycle_answers(
    id: uuid.UUID,
    data: AnswersSubmit,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.reviews", PermissionLevel.operate)),
):
    return PerformanceConfigService(db).submit_answers(user.company_id, id, data, user)


@performance_router.get("/cycles/{id}/answers/{employee_id}", response_model=list[AnswerOut])
def list_cycle_answers(
    id: uuid.UUID,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.reviews", PermissionLevel.view)),
):
    return PerformanceConfigService(db).list_answers(user.company_id, id, employee_id, user)


# --- Route 77: Report (before {employee_id} wildcard) ----------------------


@performance_router.get("/report", response_model=PerformanceReportResponse)
def get_performance_report(
    cycle_id: uuid.UUID | None = None,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.summaries", PermissionLevel.view, PermissionScope.company)
    ),
):
    service = PerformanceService(db)
    return service.get_report(user.company_id, cycle_id)


# --- Routes 70-74: Goals & Reviews -----------------------------------------


@performance_router.post("/goals", response_model=list[PerformanceGoalResponse], status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def set_performance_goals(
    request: Request,
    data: GoalsCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.goals", PermissionLevel.operate)),
):
    service = PerformanceService(db)
    goals = service.create_goals(user.company_id, data, user)
    return [service.goal_to_response(user.company_id, g) for g in goals]


@performance_router.get("/goals/{employee_id}", response_model=list[PerformanceGoalResponse])
def list_performance_goals(
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.goals", PermissionLevel.view)),
):
    service = PerformanceService(db)

    # Scoping check: employees can only view their own goals;
    # managers can view their own goals or goals of employees in their reporting chain.
    target_emp_id = employee_id
    if user.role == UserRole.employee:
        emp = EmployeeRepository(db).get_by_user_id(user.company_id, user.id)
        if not emp or (emp.id != employee_id and user.id != employee_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Employees can only view their own performance goals.",
            )
        target_emp_id = emp.id
    elif user.role == UserRole.manager:
        emp_repo = EmployeeRepository(db)
        # If employee_id passed was user.id, resolve to employee record
        target_emp = emp_repo.get_by_user_id(user.company_id, employee_id)
        if not target_emp:
            target_emp = emp_repo.get_by_id(employee_id, user.company_id)
        if target_emp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Employee not found.",
            )
        target_emp_id = target_emp.id
        if target_emp.user_id != user.id:
            from app.core.approval_authority import can_approve_for

            can_approve_for(db, user, target_emp)
    else:
        # HR/Admin: verify employee exists in this company
        emp = EmployeeRepository(db).get_by_id(employee_id, user.company_id)
        if emp is None:
            emp_by_user = EmployeeRepository(db).get_by_user_id(user.company_id, employee_id)
            if not emp_by_user:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Employee not found.",
                )
            target_emp_id = emp_by_user.id
        else:
            target_emp_id = emp.id

    return service.list_goals_with_reviews(user.company_id, target_emp_id, user)


@performance_router.put("/goals/{id}", response_model=PerformanceGoalResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_performance_goal(
    request: Request,
    id: uuid.UUID,
    data: GoalUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.goals", PermissionLevel.operate)),
):
    service = PerformanceService(db)
    updated = service.update_goal(user.company_id, id, data, user)
    return service.goal_to_response(user.company_id, updated)


@performance_router.put("/goals/{id}/progress", response_model=PerformanceGoalResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_goal_progress(
    request: Request,
    id: uuid.UUID,
    data: GoalProgressUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.goals", PermissionLevel.operate)),
):
    service = PerformanceService(db)
    updated = service.update_goal_progress(user.company_id, id, data, user)
    return service.goal_to_response(user.company_id, updated)


@performance_router.get("/goals/{id}/history", response_model=list[GoalProgressHistoryResponse])
def get_goal_progress_history(
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.goals", PermissionLevel.view)),
):
    service = PerformanceService(db)
    history = service.get_goal_progress_history(user.company_id, id, user)
    return [GoalProgressHistoryResponse.model_validate(h) for h in history]


@performance_router.post("/goals/{id}/send-for-approval", response_model=PerformanceGoalResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def send_goal_for_approval(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.goals", PermissionLevel.operate)),
):
    service = PerformanceService(db)
    goal = service.send_goal_for_approval(user.company_id, id, user)
    return service.goal_to_response(user.company_id, goal)


@performance_router.post("/goals/{id}/approve", response_model=PerformanceGoalResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def approve_performance_goal(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    goal = service.approve_goal(user.company_id, id, user)
    return service.goal_to_response(user.company_id, goal)


@performance_router.post("/goals/{id}/reject", response_model=PerformanceGoalResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reject_performance_goal(
    request: Request,
    id: uuid.UUID,
    data: GoalRejectRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    goal = service.reject_goal(user.company_id, id, data.reason, user)
    return service.goal_to_response(user.company_id, goal)


@performance_router.post("/goals/{goal_id}/self-review", response_model=PerformanceReviewResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def submit_self_review(
    request: Request,
    goal_id: uuid.UUID,
    data: SelfReviewRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.reviews", PermissionLevel.operate)),
):
    service = PerformanceService(db)
    review = service.submit_self_review(user.company_id, goal_id, data, user)
    return PerformanceReviewResponse.model_validate(review)


@performance_router.post(
    "/goals/{goal_id}/manager-review", response_model=PerformanceReviewResponse
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def submit_manager_review(
    request: Request,
    goal_id: uuid.UUID,
    data: ManagerReviewRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    review = service.submit_manager_review(user.company_id, goal_id, data, user)
    return PerformanceReviewResponse.model_validate(review)


@performance_router.get("/goals/{goal_id}/reviews", response_model=list[PerformanceReviewResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_goal_reviews(
    request: Request,
    goal_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.reviews", PermissionLevel.view)),
):
    service = PerformanceService(db)
    reviews = service.list_goal_reviews(user.company_id, goal_id, user)
    return [PerformanceReviewResponse.model_validate(r) for r in reviews]


@performance_router.get("/reviews/{id}", response_model=PerformanceReviewResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_performance_review(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.reviews", PermissionLevel.view)),
):
    service = PerformanceService(db)
    review = service.get_review_by_id(user.company_id, id, user)
    return PerformanceReviewResponse.model_validate(review)


@performance_router.post("/reviews/{id}/reopen", response_model=PerformanceReviewResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reopen_performance_review(
    request: Request,
    id: uuid.UUID,
    data: ReviewReopenRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PerformanceService(db)
    review = service.reopen_review(user.company_id, id, data.reason, user)
    return PerformanceReviewResponse.model_validate(review)


# --- Routes 75-76: Summaries -----------------------------------------------


@performance_router.get(
    "/summary/{employee_id}", response_model=PerformanceSummaryDetailResponse | None
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_performance_summary(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.summaries", PermissionLevel.view)),
):
    service = PerformanceService(db)
    summary = service.get_summary(user.company_id, employee_id, actor=user)
    if summary is None:
        return None
    return PerformanceSummaryDetailResponse(**summary)


@performance_router.get("/summaries", response_model=Page[PerformanceSummaryResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_performance_summaries(
    request: Request,
    cycle_id: uuid.UUID = Query(...),
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.summaries", PermissionLevel.view, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    items, total, pages = service.list_summaries_with_details(
        user.company_id, cycle_id, params, actor=user
    )
    return Page(
        items=items,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@performance_router.post("/summary/{employee_id}", response_model=PerformanceSummaryResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def finalize_performance_summary(
    request: Request,
    employee_id: uuid.UUID,
    data: SummaryFinalizeRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "performance.summaries", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    service = PerformanceService(db)
    summary = service.finalize_summary(user.company_id, employee_id, data, user)
    return PerformanceSummaryResponse.model_validate(summary)


# --- Performance Improvement Plan (PIP) Endpoints ---


@performance_router.post("/pips", response_model=PerformancePIPResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def initiate_pip(
    request: Request,
    data: PIPCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.pips", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    return service.create_pip(user.company_id, data, user)


@performance_router.post("/pips/{pip_id}/activate", response_model=PerformancePIPResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def activate_pip(
    request: Request,
    pip_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.pips", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    return service.activate_pip(user.company_id, pip_id, user)


@performance_router.post("/pips/{pip_id}/extend", response_model=PerformancePIPResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def extend_pip(
    request: Request,
    pip_id: uuid.UUID,
    data: PIPExtendRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.pips", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    return service.extend_pip(user.company_id, pip_id, data, user)


@performance_router.post(
    "/pips/{pip_id}/check-ins", response_model=PIPCheckInResponse, status_code=201
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def add_pip_checkin(
    request: Request,
    pip_id: uuid.UUID,
    data: PIPCheckInCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.pips", PermissionLevel.operate)),
):
    service = PerformanceService(db)
    checkin = service.add_pip_checkin(user.company_id, pip_id, data, user)
    return PIPCheckInResponse.model_validate(checkin)


@performance_router.get("/pips/{pip_id}/check-ins", response_model=list[PIPCheckInResponse])
def list_pip_checkins(
    pip_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.pips", PermissionLevel.view)),
):
    service = PerformanceService(db)
    checkins = service.list_pip_checkins(user.company_id, pip_id, user)
    return [PIPCheckInResponse.model_validate(c) for c in checkins]


@performance_router.get("/pips", response_model=list[PerformancePIPResponse])
def list_pips(
    employee_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.pips", PermissionLevel.view)),
):
    # Employees see their own, managers their reporting chain, HR level everyone.
    return PerformanceService(db).list_pips_for(user.company_id, user, employee_id, status_filter)


@performance_router.get("/pips/active/{employee_id}", response_model=PerformancePIPResponse | None)
def get_active_pip(
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("performance.pips", PermissionLevel.view)),
):
    return PerformanceService(db).get_active_pip_for(user.company_id, user, employee_id)


@performance_router.post("/pips/{pip_id}/evaluate", response_model=PerformancePIPResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def evaluate_pip(
    request: Request,
    pip_id: uuid.UUID,
    data: PIPEvaluateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.pips", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = PerformanceService(db)
    return service.evaluate_pip(user.company_id, pip_id, data, user)


@performance_router.post(
    "/pips/{pip_id}/separation-decision", response_model=PIPSeparationDecisionResponse
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def decide_pip_separation(
    request: Request,
    pip_id: uuid.UUID,
    data: PIPSeparationDecisionRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("performance.pips", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PerformanceService(db)
    return service.decide_pip_separation(user.company_id, pip_id, data, user)
