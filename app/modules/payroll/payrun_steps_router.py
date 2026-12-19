"""Package 8: Six-step pay run router endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.payroll.payrun_steps_schemas import (
    BonusActionIn,
    BonusCreateIn,
    LopReversalIn,
    LopSummaryIn,
    RecoveryCreateIn,
    UnlockIn,
)
from app.modules.payroll.payrun_steps_service import PayrunStepsService

payrun_steps_router = APIRouter(prefix="/payroll", tags=["payroll-steps"])


@payrun_steps_router.get("/lop-summaries")
def list_lop_summaries(
    year: int,
    month: int,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    svc = PayrunStepsService(db)
    return svc.list_lop_summaries(user.company_id, year, month)


@payrun_steps_router.put("/lop-summaries")
def upsert_lop_summary(
    body: LopSummaryIn,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
        ),
    ],
):
    svc = PayrunStepsService(db)
    return svc.upsert_lop_summary(
        company_id=user.company_id,
        actor_id=user.id,
        period_year=body.period_year,
        period_month=body.period_month,
        employee_id=body.employee_id,
        actual_lop_days=body.actual_lop_days,
        lop_adjustment_days=body.lop_adjustment_days,
        comment=body.comment,
    )


@payrun_steps_router.get("/lop-reversals")
def list_lop_reversals(
    year: int,
    month: int,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    svc = PayrunStepsService(db)
    return svc.list_lop_reversals(user.company_id, year, month)


@payrun_steps_router.post("/lop-reversals", status_code=201)
def create_lop_reversal(
    body: LopReversalIn,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
        ),
    ],
):
    svc = PayrunStepsService(db)
    return svc.create_lop_reversal(
        company_id=user.company_id,
        actor_id=user.id,
        period_year=body.period_year,
        period_month=body.period_month,
        source_period_year=body.source_period_year,
        source_period_month=body.source_period_month,
        employee_id=body.employee_id,
        reversed_days=body.reversed_days,
        comment=body.comment,
    )


@payrun_steps_router.get("/bonuses")
def list_bonuses(
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
    year: int | None = None,
    month: int | None = None,
):
    svc = PayrunStepsService(db)
    return svc.list_bonuses(user.company_id, year, month)


@payrun_steps_router.post("/bonuses", status_code=201)
def create_bonus(
    body: BonusCreateIn,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
        ),
    ],
):
    svc = PayrunStepsService(db)
    return svc.create_bonus(
        company_id=user.company_id,
        employee_id=body.employee_id,
        payout_date=body.payout_date,
        bonus_type=body.bonus_type,
        amount=body.amount,
        comment=body.comment,
        actor_id=user.id,
    )


@payrun_steps_router.post("/bonuses/{bonus_id}/action")
def apply_bonus_action(
    bonus_id: UUID,
    body: BonusActionIn,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
        ),
    ],
):
    svc = PayrunStepsService(db)
    return svc.apply_bonus_action(
        company_id=user.company_id,
        bonus_id=bonus_id,
        pay_action=body.pay_action,
        partial_amount=body.partial_amount,
        partial_percent=body.partial_percent,
        remainder_action=body.remainder_action,
        comment=body.comment,
        actor_id=user.id,
    )


@payrun_steps_router.get("/recoveries")
def list_recoveries(
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    svc = PayrunStepsService(db)
    return svc.list_recoveries(user.company_id)


@payrun_steps_router.post("/recoveries", status_code=201)
def create_recovery(
    body: RecoveryCreateIn,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
        ),
    ],
):
    svc = PayrunStepsService(db)
    return svc.create_recovery(
        company_id=user.company_id,
        employee_id=body.employee_id,
        origin_type=body.origin_type,
        origin_id=body.origin_id,
        total_amount=body.total_amount,
        instalment_count=body.instalment_count,
        remainder_action=body.remainder_action,
        comment=body.comment,
        actor_id=user.id,
    )


@payrun_steps_router.post("/runs/{run_id}/unlock")
def unlock_run(
    run_id: UUID,
    body: UnlockIn,
    response: Response,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.configure, PermissionScope.company)
        ),
    ],
):
    svc = PayrunStepsService(db)
    unlock, code = svc.unlock_run(
        company_id=user.company_id,
        actor_id=user.id,
        run_id=run_id,
        reason=body.reason,
        has_configure_perm=True,
    )
    response.status_code = code
    return unlock


@payrun_steps_router.get("/runs/{run_id}/steps")
def get_run_steps(
    run_id: UUID,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    svc = PayrunStepsService(db)
    return svc.get_steps(user.company_id, run_id)


@payrun_steps_router.get("/runs/{run_id}/steps/{step_key}/records")
def get_step_records(
    run_id: UUID,
    step_key: str,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    """F6 (8.10): the live records each sub-step of one step lists."""
    return PayrunStepsService(db).step_records(user.company_id, run_id, step_key)


@payrun_steps_router.get("/runs/{run_id}/activity")
def get_run_activity(
    run_id: UUID,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    """F7 (P19): the run's activity rail, newest first."""
    return PayrunStepsService(db).run_activity(user.company_id, run_id)


@payrun_steps_router.post("/runs/{run_id}/finalize-aborted", status_code=204)
def record_finalize_aborted(
    run_id: UUID,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
        ),
    ],
) -> Response:
    """P40: keep an aborted Finalize attempt for the activity rail."""
    PayrunStepsService(db).record_finalize_aborted(user.company_id, user.id, run_id)
    return Response(status_code=204)


@payrun_steps_router.post("/runs/{run_id}/steps/{step_key}/complete")
def complete_run_step(
    run_id: UUID,
    step_key: str,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(
            require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
        ),
    ],
):
    svc = PayrunStepsService(db)
    return svc.complete_step(user.company_id, user.id, run_id, step_key)


@payrun_steps_router.get("/runs/{run_id}/summary")
def get_run_summary(
    run_id: UUID,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    return PayrunStepsService(db).get_run_summary(user.company_id, run_id)


@payrun_steps_router.get("/runs/{run_id}/net-salary-review")
def get_net_salary_review(
    run_id: UUID,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    svc = PayrunStepsService(db)
    return svc.get_net_salary_review(user.company_id, run_id)


@payrun_steps_router.get("/runs/{run_id}/compare/{employee_id}")
def get_employee_compare(
    run_id: UUID,
    employee_id: UUID,
    db: Annotated[Session, Depends(get_tenant_db)],
    user: Annotated[
        User,
        Depends(require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)),
    ],
):
    svc = PayrunStepsService(db)
    return svc.get_employee_compare(user.company_id, run_id, employee_id)
