"""HTTP routes for running an appraisal cycle (package 10). No rules, no SQL."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.modules.identity.models import User
from app.modules.performance.cycle_schemas import (
    CycleCreate,
    CycleListItem,
    CycleOut,
    CycleUpdate,
    FormOut,
    FormReturn,
    FormSave,
    FormSubmit,
    FormType,
    FormView,
    HikeApproveIn,
    HikeBudgetIn,
    HikeBudgetOut,
    HikeBudgetStatus,
    HikePropose,
    HikeRow,
    MonitorOut,
    NormalizationRow,
    NormalizeIn,
    QueueRow,
    ReviewerReassign,
    ReviewerRow,
    RosterAdd,
    RosterRow,
    TeamDashboardOut,
)
from app.modules.performance.cycle_service import CycleRunService

router = APIRouter(prefix="/performance", tags=["performance-cycle-run"])

_C = PermissionScope.company
_TEAM = PermissionScope.team
_OWN = PermissionScope.own
_VIEW = PermissionLevel.view
_OP = PermissionLevel.operate
_CONF = PermissionLevel.configure


# --- cycles: the wizard ----------------------------------------------------------------


@router.get("/appraisal-cycles", response_model=list[CycleListItem])
def list_cycles(
    user: User = Depends(require_permission("performance.cycles", _VIEW, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).list_cycles(user.company_id)


@router.post("/appraisal-cycles", response_model=CycleOut, status_code=201)
def create_cycle(
    data: CycleCreate,
    user: User = Depends(require_permission("performance.cycles", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).create_cycle(user.company_id, data, user)


@router.get("/appraisal-cycles/criteria-fields")
def criteria_fields(
    user: User = Depends(require_permission("performance.cycles", _VIEW, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).criteria_fields(user.company_id)


@router.get("/appraisal-cycles/{cycle_id}", response_model=CycleOut)
def get_cycle(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.cycles", _VIEW, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).get_cycle(user.company_id, cycle_id)


@router.patch("/appraisal-cycles/{cycle_id}", response_model=CycleOut)
def update_cycle(
    cycle_id: uuid.UUID,
    data: CycleUpdate,
    user: User = Depends(require_permission("performance.cycles", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).update_cycle(user.company_id, cycle_id, data, user)


@router.post("/appraisal-cycles/{cycle_id}/submit", response_model=CycleOut)
def submit_cycle(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.cycles", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).submit(user.company_id, cycle_id, user)


@router.post("/appraisal-cycles/{cycle_id}/start", response_model=CycleOut)
def start_cycle(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.cycles", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).start(user.company_id, cycle_id, user)


@router.get("/appraisal-cycles/{cycle_id}/monitor", response_model=MonitorOut)
def monitor_cycle(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.cycles", _VIEW, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).monitor(user.company_id, cycle_id)


# --- Manage User and reviewers ---------------------------------------------------------


@router.get("/appraisal-cycles/{cycle_id}/roster", response_model=list[RosterRow])
def get_roster(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.assignment", _VIEW, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).roster(user.company_id, cycle_id)


@router.post("/appraisal-cycles/{cycle_id}/roster", response_model=list[RosterRow])
def add_to_roster(
    cycle_id: uuid.UUID,
    data: RosterAdd,
    user: User = Depends(require_permission("performance.assignment", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).add_member(user.company_id, cycle_id, data.employee_id, user)


@router.delete("/appraisal-cycles/{cycle_id}/roster/{employee_id}", response_model=list[RosterRow])
def remove_from_roster(
    cycle_id: uuid.UUID,
    employee_id: uuid.UUID,
    user: User = Depends(require_permission("performance.assignment", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).remove_member(user.company_id, cycle_id, employee_id, user)


@router.get("/appraisal-cycles/{cycle_id}/reviewers", response_model=list[ReviewerRow])
def list_reviewers(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.assignment", _VIEW, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).list_reviewers(user.company_id, cycle_id)


@router.put(
    "/appraisal-cycles/{cycle_id}/reviewers/{employee_id}", response_model=list[ReviewerRow]
)
def reassign_reviewer(
    cycle_id: uuid.UUID,
    employee_id: uuid.UUID,
    data: ReviewerReassign,
    user: User = Depends(require_permission("performance.assignment", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).reassign_reviewer(
        user.company_id, cycle_id, employee_id, data.level_order, data.reviewer_employee_id, user
    )


# --- hikes ----------------------------------------------------------------------------


@router.post("/appraisal-cycles/{cycle_id}/hike-budget", response_model=HikeBudgetOut)
def hike_budget(
    cycle_id: uuid.UUID,
    data: HikeBudgetIn,
    user: User = Depends(require_permission("performance.hike", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).hike_budget(user.company_id, cycle_id, data.percent)


@router.get("/appraisal-cycles/{cycle_id}/hikes", response_model=list[HikeRow])
def list_hikes(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.hike", _OP, _TEAM)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).list_hikes(user.company_id, cycle_id, user)


@router.put("/appraisal-cycles/{cycle_id}/hikes/{employee_id}", response_model=list[HikeRow])
def propose_hike(
    cycle_id: uuid.UUID,
    employee_id: uuid.UUID,
    data: HikePropose,
    user: User = Depends(require_permission("performance.hike", _OP, _TEAM)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).propose_hike(
        user.company_id, cycle_id, employee_id, data.hike_percent, user
    )


@router.get("/appraisal-cycles/{cycle_id}/hikes/budget-status", response_model=HikeBudgetStatus)
def hike_budget_status(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.hike", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).hike_budget_status(user.company_id, cycle_id)


@router.post("/appraisal-cycles/{cycle_id}/hikes/approve", response_model=list[HikeRow])
def approve_hikes(
    cycle_id: uuid.UUID,
    data: HikeApproveIn | None = None,
    user: User = Depends(require_permission("performance.hike", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).approve_hikes(
        user.company_id, cycle_id, user, data.over_budget_reason if data else None
    )


# --- normalization and publish -----------------------------------------------------------


@router.get("/appraisal-cycles/{cycle_id}/normalization", response_model=list[NormalizationRow])
def get_normalization(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.normalization", _VIEW, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).normalization(user.company_id, cycle_id)


@router.put(
    "/appraisal-cycles/{cycle_id}/normalization/{employee_id}",
    response_model=list[NormalizationRow],
)
def normalize_employee(
    cycle_id: uuid.UUID,
    employee_id: uuid.UUID,
    data: NormalizeIn,
    user: User = Depends(require_permission("performance.normalization", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).normalize(user.company_id, cycle_id, employee_id, data, user)


@router.post("/appraisal-cycles/{cycle_id}/publish", response_model=CycleOut)
def publish_cycle(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.publish", _OP, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).publish(user.company_id, cycle_id, user)


# --- approvals of final reviews ----------------------------------------------------------


@router.get("/appraisal-cycles/{cycle_id}/approvals", response_model=list[FormView])
def approval_queue(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.cycles", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).approval_queue(user.company_id, cycle_id)


@router.post("/appraisal-forms/{form_id}/approve")
def approve_form(
    form_id: uuid.UUID,
    user: User = Depends(require_permission("performance.cycles", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).decide_form(user.company_id, form_id, True, None, user)


@router.post("/appraisal-forms/{form_id}/return")
def return_form(
    form_id: uuid.UUID,
    data: FormReturn,
    user: User = Depends(require_permission("performance.cycles", _CONF, _C)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).decide_form(user.company_id, form_id, False, data, user)


# --- the forms people fill in -------------------------------------------------------------


@router.get("/my-reviews", response_model=list[QueueRow])
def my_reviews(
    user: User = Depends(require_permission("performance.reviews", _OP, _OWN)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).my_queue(user.company_id, user)


@router.get("/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}", response_model=FormOut)
def open_form(
    cycle_id: uuid.UUID,
    form_type: FormType,
    employee_id: uuid.UUID,
    level: int = Query(default=0, ge=0, le=10),
    user: User = Depends(require_permission("performance.reviews", _OP, _OWN)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).open_form(
        user.company_id, cycle_id, employee_id, form_type, level, user
    )


@router.put("/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}", response_model=FormOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def save_form(
    request: Request,
    cycle_id: uuid.UUID,
    form_type: FormType,
    employee_id: uuid.UUID,
    data: FormSave,
    level: int = Query(default=0, ge=0, le=10),
    user: User = Depends(require_permission("performance.reviews", _OP, _OWN)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).save_form(
        user.company_id, cycle_id, employee_id, form_type, level, data, user, submit=False
    )


@router.post(
    "/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}/submit",
    response_model=FormOut,
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def submit_form(
    request: Request,
    cycle_id: uuid.UUID,
    form_type: FormType,
    employee_id: uuid.UUID,
    data: FormSubmit,
    level: int = Query(default=0, ge=0, le=10),
    user: User = Depends(require_permission("performance.reviews", _OP, _OWN)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).save_form(
        user.company_id, cycle_id, employee_id, form_type, level, data, user, submit=True
    )


@router.post("/appraisal-cycles/{cycle_id}/extension-request")
def request_extension(
    cycle_id: uuid.UUID,
    user: User = Depends(require_permission("performance.reviews", _OP, _OWN)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).request_extension(user.company_id, cycle_id, user)


# --- the manager dashboard (E) --------------------------------------------------------------


@router.get("/team-dashboard", response_model=TeamDashboardOut)
def team_dashboard(
    cycle_id: uuid.UUID | None = None,
    user: User = Depends(require_permission("performance.reviews", _VIEW, _TEAM)),
    db: Session = Depends(get_tenant_db),
):
    return CycleRunService(db).team_dashboard(user.company_id, user, cycle_id)
