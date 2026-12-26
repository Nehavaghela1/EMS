"""Router for Continuous Review (Package 12 Part A, D9, spec §9)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.identity.models import User
from app.modules.performance.continuous_schemas import (
    CheckInGenerateIn,
    CheckInOut,
    ExtensionDecisionIn,
    ExtensionOut,
    ExtensionRequestIn,
    ProgramCreate,
    ProgramOut,
    ReviewerSubmitIn,
    SelfReviewSubmitIn,
)
from app.modules.performance.continuous_service import ContinuousReviewService

router = APIRouter(prefix="/performance/continuous-reviews", tags=["performance-continuous-review"])


@router.get("/programs", response_model=list[ProgramOut])
def list_programs(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).list_programs(user.company_id)


@router.post("/programs", response_model=ProgramOut, status_code=status.HTTP_201_CREATED)
def create_program(
    data: ProgramCreate,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).create_program(user.company_id, data, user)


@router.post(
    "/programs/{program_id}/generate",
    response_model=list[CheckInOut],
    status_code=status.HTTP_201_CREATED,
)
def generate_checkins(
    program_id: uuid.UUID,
    data: CheckInGenerateIn,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).generate_checkins(user.company_id, program_id, data, user)


@router.get("/checkins", response_model=list[CheckInOut])
def list_checkins(
    program_id: uuid.UUID | None = Query(default=None),
    employee_id: uuid.UUID | None = Query(default=None),
    reviewer_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).list_checkins(
        user.company_id,
        user,
        program_id=program_id,
        employee_id=employee_id,
        reviewer_id=reviewer_id,
    )


@router.get("/checkins/{checkin_id}", response_model=CheckInOut)
def get_checkin(
    checkin_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).get_checkin(user.company_id, checkin_id, user)


@router.post("/checkins/{checkin_id}/self-review", response_model=CheckInOut)
def submit_self_review(
    checkin_id: uuid.UUID,
    data: SelfReviewSubmitIn,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).submit_self_review(user.company_id, checkin_id, data, user)


@router.post("/checkins/{checkin_id}/reviewer-response", response_model=CheckInOut)
def submit_reviewer_response(
    checkin_id: uuid.UUID,
    data: ReviewerSubmitIn,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.team)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).submit_reviewer_response(
        user.company_id, checkin_id, data, user
    )


@router.post("/checkins/{checkin_id}/publish", response_model=CheckInOut)
def publish_checkin(
    checkin_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.publish", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).publish_checkin(user.company_id, checkin_id, user)


@router.post(
    "/checkins/{checkin_id}/extensions",
    response_model=ExtensionOut,
    status_code=status.HTTP_201_CREATED,
)
def request_extension(
    checkin_id: uuid.UUID,
    data: ExtensionRequestIn,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).request_extension(user.company_id, checkin_id, data, user)


@router.get("/extensions", response_model=list[ExtensionOut])
def list_extensions(
    checkin_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).list_extensions(user.company_id, checkin_id=checkin_id)


@router.post("/extensions/{extension_id}/decide", response_model=ExtensionOut)
def decide_extension(
    extension_id: uuid.UUID,
    data: ExtensionDecisionIn,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ContinuousReviewService(db).decide_extension(user.company_id, extension_id, data, user)
