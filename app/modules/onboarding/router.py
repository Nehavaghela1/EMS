"""Onboarding routes (package 21). HTTP only: no business rules, no SQL.

Company routes use ``require_permission`` on ``hr.onboarding`` (candidates, their
documents and tasks), ``hr.onboarding_invite`` (invites) or ``hr.onboarding_setup``
(templates). Which candidates come back is the service's job (a manager's team only).

The three ``/onboarding/join/*`` routes are public: the candidate has no account yet.
They take the invite secret in the request BODY, never in the URL (O13), and are
rate-limited per address.
"""

import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_tenant_db, require_permission
from app.core.exceptions import NotFoundError
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.upload_validation import read_upload_file_capped
from app.db.session import get_db
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.onboarding.schemas import (
    CandidateCreate,
    CandidateDetailOut,
    CandidateOut,
    CandidateStatusLiteral,
    CandidateTaskOut,
    CandidateUpdate,
    ConvertRequest,
    ConvertResponse,
    InviteBatchResult,
    InviteOut,
    InviteRequest,
    InviteTemplateIn,
    InviteTemplateList,
    InviteTemplateOut,
    JoinDetailsRequest,
    JoinTokenRequest,
    JoinView,
    OnboardingConfigOut,
    PreviewOut,
    PreviewRequest,
    RejectDocumentRequest,
    TaskStatusRequest,
    TaskTemplateIn,
    TaskTemplateOut,
    WithdrawRequest,
)
from app.modules.onboarding.service import JoinService, OnboardingService

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

VIEW = PermissionLevel.view
OPERATE = PermissionLevel.operate
CONFIGURE = PermissionLevel.configure
OWN = PermissionScope.own
COMPANY = PermissionScope.company

# -- config ---------------------------------------------------------------------------


@router.get("/config", response_model=OnboardingConfigOut)
def get_config(
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    return OnboardingService(db).config(user.company_id)


# -- candidates -----------------------------------------------------------------------


@router.get("/candidates", response_model=list[CandidateOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_candidates(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    status: CandidateStatusLiteral | None = None,
    department_id: uuid.UUID | None = None,
    joining_from: date | None = None,
    joining_to: date | None = None,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    return OnboardingService(db).list_candidates(
        user,
        q=q,
        status=status,
        department_id=department_id,
        joining_from=joining_from,
        joining_to=joining_to,
    )


@router.post("/candidates", response_model=CandidateDetailOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_candidate(
    request: Request,
    data: CandidateCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", OPERATE, COMPANY)),
):
    return OnboardingService(db).create_candidate(user, data)


@router.get("/candidates/{candidate_id}", response_model=CandidateDetailOut)
def get_candidate(
    candidate_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    return OnboardingService(db).get_candidate(user, candidate_id)


@router.patch("/candidates/{candidate_id}", response_model=CandidateDetailOut)
def update_candidate(
    candidate_id: uuid.UUID,
    data: CandidateUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", OPERATE, COMPANY)),
):
    return OnboardingService(db).update_candidate(user, candidate_id, data)


@router.post("/candidates/{candidate_id}/withdraw", response_model=CandidateDetailOut)
def withdraw_candidate(
    candidate_id: uuid.UUID,
    data: WithdrawRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", OPERATE, COMPANY)),
):
    return OnboardingService(db).withdraw(user, candidate_id, data.reason)


@router.post("/candidates/{candidate_id}/convert", response_model=ConvertResponse)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
def convert_candidate(
    request: Request,
    candidate_id: uuid.UUID,
    data: ConvertRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", OPERATE, COMPANY)),
):
    return OnboardingService(db).convert(user, candidate_id, data.confirm_warnings)


# -- documents ------------------------------------------------------------------------
# Verify and reject are guarded at ``view``: the company's ``onboarding.document_verifier``
# setting decides in the service whether the candidate's own manager may verify too
# (box 3). Everyone else is refused there.


@router.post(
    "/candidates/{candidate_id}/documents/{document_id}/verify",
    response_model=CandidateDetailOut,
)
def verify_document(
    candidate_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    return OnboardingService(db).review_document(user, candidate_id, document_id, verified=True)


@router.post(
    "/candidates/{candidate_id}/documents/{document_id}/reject",
    response_model=CandidateDetailOut,
)
def reject_document(
    candidate_id: uuid.UUID,
    document_id: uuid.UUID,
    data: RejectDocumentRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    return OnboardingService(db).review_document(
        user, candidate_id, document_id, verified=False, reason=data.reason
    )


@router.post(
    "/candidates/{candidate_id}/documents/{document_id}/upload",
    response_model=CandidateDetailOut,
)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
async def upload_candidate_document(
    request: Request,
    candidate_id: uuid.UUID,
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", OPERATE, COMPANY)),
):
    data = await read_upload_file_capped(file, request=request)
    return OnboardingService(db).upload_for_candidate(
        user,
        candidate_id,
        document_id,
        file.filename or "document",
        file.content_type or "application/octet-stream",
        data,
    )


@router.get("/candidates/{candidate_id}/documents/{document_id}/file")
def open_candidate_document(
    candidate_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    path, name, content_type = OnboardingService(db).document_file(user, candidate_id, document_id)
    root = Path(settings.UPLOAD_DIR).resolve()
    target = Path(path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFoundError("Document not found.")
    return FileResponse(
        path=str(target),
        filename=name,
        media_type=content_type,
        headers={"Cache-Control": "no-store"},
    )


# -- tasks ----------------------------------------------------------------------------


@router.get("/tasks", response_model=list[CandidateTaskOut])
def list_tasks(
    status: str | None = Query(default=None, pattern="^(open|done|skipped)$"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    return OnboardingService(db).list_tasks(user, status)


@router.put("/tasks/{task_id}/status", response_model=CandidateTaskOut)
def set_task_status(
    task_id: uuid.UUID,
    data: TaskStatusRequest,
    db: Session = Depends(get_tenant_db),
    # A manager may tick their own manager tasks; the service decides (view here).
    user: User = Depends(require_permission("hr.onboarding", VIEW, OWN)),
):
    return OnboardingService(db).set_task_status(user, task_id, data.status)


# -- invites --------------------------------------------------------------------------


@router.post("/invites", response_model=InviteBatchResult)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def invite_candidates(
    request: Request,
    data: InviteRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_invite", OPERATE, COMPANY)),
):
    return OnboardingService(db).invite(user, data)


@router.get("/invites", response_model=list[InviteOut])
def list_invites(
    status: str | None = Query(default=None, pattern="^(scheduled|sent|failed|cancelled)$"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_invite", VIEW, COMPANY)),
):
    return OnboardingService(db).list_invites(user, status)


@router.post("/invites/{invite_id}/cancel", response_model=InviteOut)
def cancel_invite(
    invite_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_invite", OPERATE, COMPANY)),
):
    return OnboardingService(db).cancel_invite(user, invite_id)


# -- invite templates -----------------------------------------------------------------


@router.get("/invite-templates", response_model=InviteTemplateList)
def list_invite_templates(
    db: Session = Depends(get_tenant_db),
    # Anyone who may invite may choose a template.
    user: User = Depends(require_permission("hr.onboarding_invite", VIEW, COMPANY)),
):
    return OnboardingService(db).list_templates(user.company_id)


@router.post("/invite-templates/preview", response_model=PreviewOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def preview_invite_template(
    request: Request,
    data: PreviewRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_invite", VIEW, COMPANY)),
):
    return OnboardingService(db).preview(user, data)


@router.post("/invite-templates", response_model=InviteTemplateOut, status_code=201)
def create_invite_template(
    data: InviteTemplateIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", CONFIGURE, COMPANY)),
):
    return OnboardingService(db).create_template(user, data)


@router.put("/invite-templates/{template_id}", response_model=InviteTemplateOut)
def update_invite_template(
    template_id: uuid.UUID,
    data: InviteTemplateIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", CONFIGURE, COMPANY)),
):
    return OnboardingService(db).update_template(user, template_id, data)


@router.post("/invite-templates/{template_id}/default", response_model=InviteTemplateOut)
def make_invite_template_default(
    template_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", CONFIGURE, COMPANY)),
):
    return OnboardingService(db).make_default(user, template_id)


@router.delete("/invite-templates/{template_id}", status_code=204)
def delete_invite_template(
    template_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", CONFIGURE, COMPANY)),
):
    OnboardingService(db).delete_template(user, template_id)


# -- task templates -------------------------------------------------------------------


@router.get("/task-templates", response_model=list[TaskTemplateOut])
def list_task_templates(
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", VIEW, COMPANY)),
):
    return OnboardingService(db).list_task_templates(user.company_id)


@router.post("/task-templates", response_model=TaskTemplateOut, status_code=201)
def create_task_template(
    data: TaskTemplateIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", CONFIGURE, COMPANY)),
):
    return OnboardingService(db).save_task_template(user, data)


@router.put("/task-templates/{template_id}", response_model=TaskTemplateOut)
def update_task_template(
    template_id: uuid.UUID,
    data: TaskTemplateIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", CONFIGURE, COMPANY)),
):
    return OnboardingService(db).save_task_template(user, data, template_id)


@router.delete("/task-templates/{template_id}", status_code=204)
def delete_task_template(
    template_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.onboarding_setup", CONFIGURE, COMPANY)),
):
    OnboardingService(db).delete_task_template(user, template_id)


# -- the candidate's own pre-joining form (public) -------------------------------------


@router.post("/join/view", response_model=JoinView)
@limiter.limit("20/minute")
def join_view(request: Request, data: JoinTokenRequest, db: Session = Depends(get_db)):
    return JoinService(db).view(data.token)


@router.post("/join/details", response_model=JoinView)
@limiter.limit("10/minute")
def join_details(request: Request, data: JoinDetailsRequest, db: Session = Depends(get_db)):
    return JoinService(db).submit_details(data)


@router.post("/join/upload", response_model=JoinView)
@limiter.limit("10/minute")
async def join_upload(
    request: Request,
    token: str = Form(..., min_length=10, max_length=200),
    document_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    data = await read_upload_file_capped(file, request=request)
    return JoinService(db).upload(
        token,
        document_id,
        file.filename or "document",
        file.content_type or "application/octet-stream",
        data,
    )
