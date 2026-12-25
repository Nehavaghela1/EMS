"""Support tickets (package 19). HTTP routes only.

``support_router`` is the company admin's: raise a ticket, list and read their own,
reply. ``platform_support_router`` is the super admin's: where tickets go, the message
template, and the desk. A company user calling a platform route gets 404 (S52).
"""

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission, require_platform_role
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.upload_validation import read_upload_file_capped
from app.modules.identity.models import User
from app.modules.platform.support_schemas import (
    PlatformSupportTicketDetailOut,
    PlatformSupportTicketOut,
    PlatformTicketStatusIn,
    SupportCategoryOut,
    SupportConfigOut,
    SupportDestinationIn,
    SupportMessageIn,
    SupportTemplatePreviewIn,
    SupportTemplatePreviewOut,
    SupportTicketDetailOut,
    SupportTicketOut,
)
from app.modules.platform.support_service import (
    SupportPlatformService,
    SupportService,
    SupportUpload,
)

support_router = APIRouter(prefix="/support", tags=["Support"])

_view = require_permission("platform.support", PermissionLevel.view, PermissionScope.company)
_operate = require_permission("platform.support", PermissionLevel.operate, PermissionScope.company)


@support_router.get("/categories", response_model=list[SupportCategoryOut])
def list_support_categories(user: User = Depends(_view)):
    return SupportService.categories()


@support_router.get("/tickets", response_model=list[SupportTicketOut])
def list_support_tickets(
    status: str | None = Query(default=None, max_length=30),
    user: User = Depends(_view),
    db: Session = Depends(get_tenant_db),
):
    return SupportService(db).list_tickets(user, status)


@support_router.get("/tickets/{ticket_id}", response_model=SupportTicketDetailOut)
def get_support_ticket(
    ticket_id: uuid.UUID, user: User = Depends(_view), db: Session = Depends(get_tenant_db)
):
    return SupportService(db).get_ticket(user, ticket_id)


@support_router.post("/tickets", response_model=SupportTicketDetailOut, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
async def raise_support_ticket(
    request: Request,
    subject: str = Form(..., min_length=1, max_length=200),
    description: str = Form(..., min_length=1, max_length=10000),
    category: str = Form(..., max_length=30),
    files: list[UploadFile] = File(default_factory=list),
    user: User = Depends(_operate),
    db: Session = Depends(get_tenant_db),
):
    uploads = [SupportUpload(f.filename or "file", await read_upload_file_capped(f)) for f in files]
    return SupportService(db).raise_ticket(
        user, subject=subject, description=description, category=category, uploads=uploads
    )


@support_router.post("/tickets/{ticket_id}/messages", response_model=SupportTicketDetailOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reply_to_support_ticket(
    request: Request,
    ticket_id: uuid.UUID,
    data: SupportMessageIn,
    user: User = Depends(_operate),
    db: Session = Depends(get_tenant_db),
):
    return SupportService(db).reply(user, ticket_id, data.body)


# -- platform (super admin) -----------------------------------------------------------

platform_support_router = APIRouter(prefix="/platform/support", tags=["Platform support"])

_platform = require_platform_role(hide=True)


@platform_support_router.get("/config", response_model=SupportConfigOut)
def get_support_config(user: User = Depends(_platform), db: Session = Depends(get_tenant_db)):
    return SupportPlatformService(db).config()


@platform_support_router.put("/config", response_model=SupportConfigOut)
def set_support_config(
    data: SupportDestinationIn,
    user: User = Depends(_platform),
    db: Session = Depends(get_tenant_db),
):
    return SupportPlatformService(db).set_platform(user, data)


@platform_support_router.put("/config/companies/{company_id}", response_model=SupportConfigOut)
def set_support_override(
    company_id: uuid.UUID,
    data: SupportDestinationIn,
    user: User = Depends(_platform),
    db: Session = Depends(get_tenant_db),
):
    return SupportPlatformService(db).set_override(user, company_id, data)


@platform_support_router.delete("/config/companies/{company_id}", response_model=SupportConfigOut)
def remove_support_override(
    company_id: uuid.UUID, user: User = Depends(_platform), db: Session = Depends(get_tenant_db)
):
    return SupportPlatformService(db).remove_override(user, company_id)


@platform_support_router.post("/config/preview", response_model=SupportTemplatePreviewOut)
def preview_support_template(data: SupportTemplatePreviewIn, user: User = Depends(_platform)):
    return SupportPlatformService.preview(data.subject_template, data.body_template)


@platform_support_router.get("/tickets", response_model=list[PlatformSupportTicketOut])
def list_platform_support_tickets(
    delivery_status: str | None = Query(default=None, max_length=20),
    status: str | None = Query(default=None, max_length=30),
    user: User = Depends(_platform),
    db: Session = Depends(get_tenant_db),
):
    return SupportPlatformService(db).list_tickets(delivery_status, status)


@platform_support_router.get("/tickets/{ticket_id}", response_model=PlatformSupportTicketDetailOut)
def get_platform_support_ticket(
    ticket_id: uuid.UUID, user: User = Depends(_platform), db: Session = Depends(get_tenant_db)
):
    return SupportPlatformService(db).get_ticket(ticket_id)


@platform_support_router.post(
    "/tickets/{ticket_id}/messages", response_model=PlatformSupportTicketDetailOut
)
def reply_platform_support_ticket(
    ticket_id: uuid.UUID,
    data: SupportMessageIn,
    user: User = Depends(_platform),
    db: Session = Depends(get_tenant_db),
):
    return SupportPlatformService(db).reply(user, ticket_id, data.body)


@platform_support_router.put(
    "/tickets/{ticket_id}/status", response_model=PlatformSupportTicketDetailOut
)
def set_platform_support_ticket_status(
    ticket_id: uuid.UUID,
    data: PlatformTicketStatusIn,
    user: User = Depends(_platform),
    db: Session = Depends(get_tenant_db),
):
    return SupportPlatformService(db).set_status(user, ticket_id, data.status)


@platform_support_router.post(
    "/tickets/{ticket_id}/retry", response_model=PlatformSupportTicketDetailOut
)
def retry_platform_support_ticket(
    ticket_id: uuid.UUID, user: User = Depends(_platform), db: Session = Depends(get_tenant_db)
):
    return SupportPlatformService(db).retry(user, ticket_id)
