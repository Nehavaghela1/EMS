"""Router for Parts B, C, F, G (Feedback, Per-Employee Overview, My Data, Extensions)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.identity.models import User
from app.modules.performance.methods_service import (
    AppraisalTabVisibilityOut,
    EmployeeOverviewOut,
    FeedbackCreateIn,
    FeedbackOut,
    MethodsService,
    ReviewExtensionDecisionIn,
    ReviewExtensionIn,
    ReviewExtensionOut,
)

router = APIRouter(prefix="/performance", tags=["performance-methods"])


@router.post("/feedback", response_model=FeedbackOut, status_code=status.HTTP_201_CREATED)
def give_feedback(
    data: FeedbackCreateIn,
    reach_setting: str = Query(default="organization"),
    anonymity_allowed: bool = Query(default=True),
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return MethodsService(db).give_feedback(
        user.company_id,
        data,
        user,
        reach_setting=reach_setting,
        anonymity_allowed=anonymity_allowed,
    )


@router.get("/feedback/employee/{employee_id}", response_model=list[FeedbackOut])
def list_feedback_for_employee(
    employee_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return MethodsService(db).list_feedback_for_employee(user.company_id, employee_id)


@router.get("/employees/{employee_id}/overview", response_model=EmployeeOverviewOut)
def employee_overview(
    employee_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.view, PermissionScope.team)
    ),
    db: Session = Depends(get_tenant_db),
):
    return MethodsService(db).employee_overview(user.company_id, employee_id, user)


@router.get("/my-data/appraisal-tab-visible", response_model=AppraisalTabVisibilityOut)
def appraisal_tab_visible(
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return MethodsService(db).appraisal_tab_visibility(user.company_id, user)


@router.post(
    "/review-extensions/{cycle_id}",
    response_model=ReviewExtensionOut,
    status_code=status.HTTP_201_CREATED,
)
def request_review_extension(
    cycle_id: uuid.UUID,
    data: ReviewExtensionIn,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return MethodsService(db).request_review_extension(user.company_id, cycle_id, data, user)


@router.post("/review-extensions/{extension_id}/decide", response_model=ReviewExtensionOut)
def decide_review_extension(
    extension_id: uuid.UUID,
    data: ReviewExtensionDecisionIn,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return MethodsService(db).decide_review_extension(user.company_id, extension_id, data, user)
