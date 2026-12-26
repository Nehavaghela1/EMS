import logging
import os
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import (
    get_tenant_db,
    require_permission,
    require_platform_role,
)
from app.core.exceptions import (
    ConflictError,
    ExportTooLargeError,
    ForbiddenError,
    NotFoundError,
    PayloadTooLargeError,
    ValidationError,
)
from app.core.import_catalogue import MAX_IMPORT_BYTES
from app.core.jobs import authorize_export_job
from app.core.pagination import Page, PageParams, page_params
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.roles import HR_LEVEL_ROLES
from app.core.upload_validation import read_upload_file_capped, validate_document_upload
from app.db.session import get_db
from app.modules.hr.repository import EmployeeRepository
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.platform.models import AuditLog, FileObject, Notification
from app.modules.platform.repository import EmployeeDocumentRepository, FileRepository
from app.modules.platform.schemas import (
    VALID_DOCUMENT_TYPES,
    AnnouncementCreate,
    AnnouncementResponse,
    ApprovalDecisionIn,
    ApprovalDecisionOut,
    ApprovalFlowOut,
    ApprovalFlowWrite,
    ApprovalFormOut,
    ApprovalInboxItem,
    AuditLogExportRequest,
    AuditLogResponse,
    CalendarEventCreate,
    CalendarEventOut,
    CalendarEventUpdate,
    CompanyActivityStats,
    CompanyMonthlyPayrollStats,
    CompanyStatsItem,
    DashboardLayoutIn,
    DashboardLayoutOut,
    DashboardResponse,
    DashboardType,
    DelegationIn,
    DelegationOut,
    EmployeeDocumentResponse,
    FileUploadResponse,
    GlobalSearchResponse,
    ImportFormOut,
    ImportResultOut,
    JobQueuedResponse,
    JobStatusResponse,
    MarkAllReadResponse,
    NotificationEventOut,
    NotificationListResponse,
    NotificationResponse,
    NotificationSwitchesUpdate,
    PayrollMonthStats,
    PlatformHealthStats,
    PlatformStatsOverview,
    QuietHoursState,
    RateDraftApprove,
    RateDraftCreate,
    RateDraftDetail,
    RateDraftListItem,
    RateDraftReject,
    RateDraftStatus,
    RateDraftUpdate,
    RateDraftVerify,
    RateSourceCreate,
    RateSourceResponse,
    RateSourceUpdate,
    RegionResponse,
    SavedViewCreate,
    SavedViewEntity,
    SavedViewExportIn,
    SavedViewOut,
    SavedViewUpdate,
    SignedUrlResponse,
    TemplateOut,
    TemplatePreviewOut,
    TemplateWrite,
)
from app.modules.platform.service import (
    AnnouncementService,
    ApprovalDelegationService,
    ApprovalFlowService,
    ApprovalInboxService,
    AuditService,
    CalendarService,
    DashboardLayoutService,
    DashboardService,
    EmployeeDocumentService,
    FileService,
    GlobalSearchService,
    ImportExportService,
    IndustryPresetService,
    NotificationRegistry,
    NotificationService,
    PayrollStatsService,
    PlatformStatsService,
    RateDraftService,
    RateSourceService,
    RegionService,
    SavedViewService,
    TemplateService,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/jobs", tags=["Jobs"])
dashboard_router = APIRouter(tags=["Dashboard"])
audit_logs_router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])
notifications_router = APIRouter(prefix="/notifications", tags=["Notifications"])
industry_presets_router = APIRouter(prefix="/industry-presets", tags=["Industry Presets"])


@industry_presets_router.get("", response_model=list[str])
def list_industry_presets(db: Session = Depends(get_db)):
    """Public, no tenant context (`industry_presets` has no RLS — Spec
    7.8, global seed data). Names only, not the full
    `departments_json`/`leave_types_json` payloads a caller has no use
    for before a company even exists. No route number is assigned to
    this in Section 10's table — see RECONCILIATION.md's spec gaps."""
    return IndustryPresetService(db).list_names()


JobState = Literal["queued", "started", "success", "failure"]

# Celery's own task states map onto route 136's four-value contract.
_STATE_MAP: dict[str, JobState] = {
    "PENDING": "queued",
    "RECEIVED": "queued",
    "STARTED": "started",
    "RETRY": "started",
    "SUCCESS": "success",
    "FAILURE": "failure",
}


def _safe_result(result: Any) -> dict[str, Any] | None:
    if isinstance(result, dict):
        return {k: v for k, v in result.items() if k in {"row_count", "expires_at"}}
    return None


@router.get("/{job_id}", response_model=JobStatusResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_job_status(
    job_id: str,
    request: Request,
    user: User = Depends(require_permission("platform.jobs", PermissionLevel.view)),
) -> JobStatusResponse:
    authorize_export_job(job_id, user, not_found_message="Job not found.")

    async_result = celery_app.AsyncResult(job_id)
    status = _STATE_MAP.get(async_result.state, "queued")
    result = async_result.result if status == "success" else None

    safe_result = _safe_result(result)

    safe_error = None
    if status == "failure":
        task_err = async_result.result
        logger.error("Job %s failed: %s", job_id, repr(task_err))
        if isinstance(task_err, ExportTooLargeError):
            safe_error = str(task_err)
        elif isinstance(task_err, Exception):
            if type(task_err).__name__ == "ExportTooLargeError" or "ExportTooLargeError" in str(
                type(task_err)
            ):
                safe_error = str(task_err)
            else:
                safe_error = "Export failed. Please try again."
        elif isinstance(task_err, str) and "ExportTooLargeError" in task_err:
            safe_error = task_err
        else:
            safe_error = "Export failed. Please try again."

    return JobStatusResponse(
        job_id=job_id,
        status=status,
        result=safe_result,
        error=safe_error,
    )


@dashboard_router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard(
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.dashboard", PermissionLevel.view)),
):
    payload = DashboardService(db).get_dashboard(user.company_id, user)
    return DashboardResponse(**payload)


def _to_audit_log_response(log: AuditLog) -> AuditLogResponse:
    return AuditLogResponse.model_validate(log)


@audit_logs_router.get("", response_model=Page[AuditLogResponse])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def list_audit_logs(
    request: Request,
    action: str | None = Query(default=None, max_length=100),
    actor_email: str | None = Query(default=None, max_length=255),
    entity_type: str | None = Query(default=None, max_length=50),
    date_from: date | None = None,
    date_to: date | None = None,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.audit_logs", PermissionLevel.view, PermissionScope.company)
    ),
):
    if date_from and date_to and date_from > date_to:
        raise ValidationError("date_from cannot be after date_to.")

    items, total, pages = AuditService(db).list_audit_logs(
        user.company_id,
        action=action,
        actor_email=actor_email,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        page_params=params,
    )
    return Page(
        items=[_to_audit_log_response(log) for log in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@audit_logs_router.post("/export", response_model=JobQueuedResponse, status_code=202)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def export_audit_logs(
    request: Request,
    data: AuditLogExportRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.audit_logs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    job_id = AuditService(db).queue_export(
        user.company_id,
        actor=user,
        action=data.action,
        actor_email=data.actor_email,
        entity_type=data.entity_type,
        date_from=data.date_from,
        date_to=data.date_to,
    )
    return JobQueuedResponse(job_id=job_id)


@audit_logs_router.get("/export/{job_id}/download")
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def download_audit_logs_export(
    job_id: str,
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.audit_logs", PermissionLevel.view, PermissionScope.company)
    ),
):
    authorize_export_job(job_id, user, not_found_message="Export not found.")

    async_result = celery_app.AsyncResult(job_id)
    if async_result.state != "SUCCESS":
        raise NotFoundError("Export not found or still processing.")

    result = async_result.result
    if not isinstance(result, dict):
        raise NotFoundError("Export data not found.")

    file_path = result.get("file_path")
    expires_at_str = result.get("expires_at")
    if expires_at_str:
        expires_at = datetime.fromisoformat(expires_at_str)
        if datetime.now(UTC) > expires_at:
            if file_path and os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except OSError:
                    pass
            raise NotFoundError("Export file has expired.")

    if not file_path or not os.path.exists(file_path):
        raise NotFoundError("Export file not found on disk.")

    resolved_path = Path(file_path).resolve()
    export_dir_resolved = Path(settings.EXPORT_DIR).resolve()
    if not resolved_path.is_relative_to(export_dir_resolved):
        raise NotFoundError("Export not found.")

    file_name = f"audit_logs_{datetime.now(UTC).strftime('%Y-%m-%d')}.csv"

    AuditService(db).record(
        company_id=user.company_id,
        actor=user,
        action="AUDIT_EXPORT_DOWNLOADED",
        entity_type="audit_log",
        entity_id=None,
        details={"job_id": job_id, "file_name": file_name},
    )
    db.commit()

    return FileResponse(
        path=str(resolved_path),
        filename=file_name,
        media_type="text/csv",
        headers={"Cache-Control": "no-store"},
    )


def _to_notification_response(notification: Notification) -> NotificationResponse:
    return NotificationResponse.model_validate(notification)


@notifications_router.get("", response_model=NotificationListResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_notifications(
    request: Request,
    unread_only: bool = False,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.notifications", PermissionLevel.view)),
):
    items, total, pages, unread_count = NotificationService(db).list_notifications(
        user.company_id, user.id, unread_only=unread_only, page_params=params
    )
    return NotificationListResponse(
        items=[_to_notification_response(n) for n in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
        unread_count=unread_count,
    )


@notifications_router.get("/quiet-hours", response_model=QuietHoursState)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def my_quiet_hours(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.notifications", PermissionLevel.view)),
):
    """Package 23 (box 16): the caller's own quiet hours, on the caller's own clock."""
    return NotificationService(db).quiet_hours(user)


@notifications_router.put("/read-all", response_model=MarkAllReadResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def mark_all_notifications_read(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.notifications", PermissionLevel.operate)),
):
    count = NotificationService(db).mark_all_read(user.company_id, user.id)
    return MarkAllReadResponse(marked_read=count)


@notifications_router.put("/{notification_id}/read", response_model=NotificationResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def mark_notification_read(
    notification_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.notifications", PermissionLevel.operate)),
):
    notification = NotificationService(db).mark_read(user.company_id, user.id, notification_id)
    return _to_notification_response(notification)


# ── Announcements (routes 122-124) ──────────────────────────────
announcements_router = APIRouter(prefix="/announcements", tags=["Announcements"])


@announcements_router.get("", response_model=list[AnnouncementResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_announcements(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.announcements", PermissionLevel.view)),
):
    return AnnouncementService(db).list_active(user.company_id, user)


@announcements_router.post("", response_model=AnnouncementResponse, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def create_announcement(
    request: Request,
    data: AnnouncementCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.announcements", PermissionLevel.operate, PermissionScope.team)
    ),
):
    return AnnouncementService(db).create(user.company_id, user, data)


@announcements_router.delete("/{announcement_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_announcement(
    announcement_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.announcements", PermissionLevel.operate, PermissionScope.team)
    ),
):
    AnnouncementService(db).delete(user.company_id, announcement_id, user)


# ── File Uploads & Signed URLs (routes 130-131) ─────────────────
files_router = APIRouter(prefix="/files", tags=["Files"])


@files_router.post("/upload", response_model=FileUploadResponse, status_code=201)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.files", PermissionLevel.operate)),
):
    from app.core.upload_validation import read_upload_file_capped

    file_bytes = await read_upload_file_capped(file, request=request)

    file_obj = FileService(db).upload_file(
        user.company_id,
        user.id,
        file.filename or "file",
        file.content_type or "application/octet-stream",
        file_bytes,
        actor=user,
    )
    return FileUploadResponse(
        file_object_id=file_obj.id,
        file_name=file_obj.file_name,
        file_type=file_obj.file_type,
        file_size=file_obj.file_size,
    )


@files_router.get("/{file_id}/url", response_model=SignedUrlResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_file_signed_url(
    file_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.files", PermissionLevel.view)),
):
    return FileService(db).generate_signed_url(user.company_id, file_id, user=user)


@files_router.get("/download/{file_id}")
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def download_file(
    file_id: uuid.UUID,
    expires: int,
    signature: str,
    request: Request,
    db: Session = Depends(get_db),
):
    import hashlib
    import hmac

    from app.db.rls import bind_tenant_to_session

    # 1. Check expiration
    if int(datetime.now(UTC).timestamp()) > expires:
        raise ForbiddenError("Signed URL has expired.")

    # 2. Get file object from db directly (public signed route)
    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    file_obj = db.query(FileObject).filter(FileObject.id == file_id).first()

    # 3. Verify signature (always run compare_digest and return identical 404 on any failure
    #    so an unauthenticated caller cannot distinguish a real file_id from a fake one)
    company_part = str(file_obj.company_id) if file_obj else "00000000-0000-0000-0000-000000000000"
    signature_payload = f"{company_part}:{file_id}:{expires}".encode()
    expected_sig = hmac.new(
        settings.SECRET_KEY.encode(), signature_payload, hashlib.sha256
    ).hexdigest()
    sig_valid = hmac.compare_digest(expected_sig, signature)
    if not file_obj or not sig_valid:
        raise NotFoundError("File object not found.")

    # 4. Containment and disk check
    from app.modules.projects.models import ProjectDocument

    # If the file belongs to a ProjectDocument that has been soft-deleted, it cannot be downloaded
    is_deleted_project_doc = (
        db.query(ProjectDocument)
        .filter(
            ProjectDocument.file_id == file_id,
            ProjectDocument.deleted_at.is_not(None),
        )
        .first()
        is not None
    )
    if is_deleted_project_doc:
        raise NotFoundError("File object not found.")

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    resolved_path = Path(file_obj.storage_path).resolve()
    if not resolved_path.is_relative_to(upload_root):
        raise NotFoundError("File not found on disk.")

    if not resolved_path.exists():
        raise NotFoundError("File not found on disk.")

    return FileResponse(
        path=str(resolved_path),
        filename=file_obj.file_name,
        media_type=file_obj.file_type,
        content_disposition_type="attachment",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


# ── Employee Documents (routes 132-133) ─────────────────────────
documents_router = APIRouter(prefix="/documents", tags=["Employee Documents"])


@documents_router.get("/{employee_id}", response_model=list[EmployeeDocumentResponse])
def list_employee_documents(
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employee_documents", PermissionLevel.view)),
):
    return EmployeeDocumentService(db).list_documents(user.company_id, employee_id, user)


@documents_router.post("/{employee_id}", response_model=EmployeeDocumentResponse, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def upload_employee_document(
    request: Request,
    employee_id: uuid.UUID,
    file: UploadFile = File(...),
    document_type: str = Form(...),
    name: str = Form(...),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employee_documents", PermissionLevel.operate)),
):
    # 1. Access check
    is_hr_level = user.role in HR_LEVEL_ROLES
    if not is_hr_level:
        caller_emp = EmployeeRepository(db).get_by_user_id(user.company_id, user.id)
        if caller_emp is None or caller_emp.id != employee_id:
            raise ForbiddenError(
                "You do not have permission to upload documents for this employee."
            )

    # 2. Validate document_type and name
    clean_type = document_type.strip()
    if clean_type not in VALID_DOCUMENT_TYPES:
        valid_str = ", ".join(sorted(VALID_DOCUMENT_TYPES))
        raise ValidationError(
            f"Invalid document_type '{document_type}'. Must be one of: {valid_str}"
        )

    clean_doc_name = name.strip()
    if not clean_doc_name or len(clean_doc_name) > 255:
        raise ValidationError("Document name must be between 1 and 255 characters.")

    # 3. Early size check: Content-Length header
    max_mb = getattr(settings, "MAX_UPLOAD_MB", 10)
    max_bytes = max_mb * 1024 * 1024
    content_length_header = request.headers.get("content-length")
    if content_length_header:
        try:
            cl = int(content_length_header)
            if cl > (max_mb + 1) * 1024 * 1024:
                raise PayloadTooLargeError(
                    f"File size exceeds maximum upload limit of {max_mb} MB."
                )
        except ValueError:
            pass

    # Read file in 1 MB chunks and abort if exceeding max_bytes
    chunks = []
    total_read = 0
    file_obj_stream = file.file
    while True:
        chunk = file_obj_stream.read(1024 * 1024)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_bytes:
            raise PayloadTooLargeError(f"File size exceeds maximum upload limit of {max_mb} MB.")
        chunks.append(chunk)

    file_bytes = b"".join(chunks)

    # 4. Content & magic-byte validation
    clean_filename, extension, canonical_content_type = validate_document_upload(
        file.filename or "file", file_bytes
    )

    # 5. Lock employee row and verify tenant
    emp_repo = EmployeeRepository(db)
    target_emp = emp_repo.get_by_id_for_update(employee_id, user.company_id, allow_inactive=True)
    if target_emp is None:
        if not is_hr_level:
            raise ForbiddenError(
                "You do not have permission to upload documents for this employee."
            )
        raise NotFoundError("Employee not found.")

    # 6. Check cap 30 non-deleted documents
    doc_repo = EmployeeDocumentRepository(db)
    active_count = doc_repo.count_active_for_employee(user.company_id, employee_id)
    if active_count >= 30:
        raise ConflictError("Employee has reached maximum document limit of 30.")

    # 7. Write file to disk under random uuid4 hex name
    docs_base_path = Path(
        getattr(settings, "EMPLOYEE_DOCS_DIR", "var/employee_documents")
    ).resolve()
    company_docs_dir = docs_base_path / str(user.company_id)
    company_docs_dir.mkdir(parents=True, exist_ok=True)

    random_file_name = f"{uuid.uuid4().hex}.{extension}"
    target_path = (company_docs_dir / random_file_name).resolve()

    # Containment check where file is written
    if not target_path.is_relative_to(docs_base_path):
        logger.warning("Attempted path traversal when writing employee document")
        raise ForbiddenError("Invalid file destination path.")

    storage_path = str(target_path)

    written_to_disk = False
    try:
        with open(storage_path, "wb") as f:
            f.write(file_bytes)
        written_to_disk = True

        file_repo = FileRepository(db)
        file_obj = file_repo.create(
            company_id=user.company_id,
            uploaded_by=user.id,
            file_name=clean_filename,
            file_type=canonical_content_type,
            file_size=len(file_bytes),
            storage_path=storage_path,
        )

        doc = doc_repo.create(
            company_id=user.company_id,
            employee_id=employee_id,
            file_object_id=file_obj.id,
            document_type=clean_type,
            name=clean_doc_name,
        )

        AuditService(db).record(
            company_id=user.company_id,
            actor=user,
            action="EMPLOYEE_DOCUMENT_UPLOADED",
            entity_type="employee_document",
            entity_id=doc.id,
            details={
                "employee_id": str(employee_id),
                "document_id": str(doc.id),
                "document_type": clean_type,
            },
        )
        db.commit()
        db.refresh(doc)

        resp = EmployeeDocumentResponse.model_validate(doc)
        resp.download_url = f"/api/v1/documents/{employee_id}/{doc.id}/download"
        return resp
    except Exception:
        db.rollback()
        if written_to_disk and os.path.exists(storage_path):
            try:
                os.remove(storage_path)
            except OSError:
                pass
        raise


@documents_router.get(
    "/{employee_id}/{document_id}/download",
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_employee_document(
    request: Request,
    employee_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employee_documents", PermissionLevel.view)),
):
    # Access check (same as viewing)
    is_hr_level = user.role in HR_LEVEL_ROLES
    if not is_hr_level:
        caller_emp = EmployeeRepository(db).get_by_user_id(user.company_id, user.id)
        if caller_emp is None or caller_emp.id != employee_id:
            raise ForbiddenError(
                "You do not have permission to download this employee's documents."
            )

    target_emp = EmployeeRepository(db).get_by_id_any_status(employee_id, user.company_id)
    if target_emp is None:
        if not is_hr_level:
            raise ForbiddenError(
                "You do not have permission to download this employee's documents."
            )
        raise NotFoundError("Employee not found.")

    doc_repo = EmployeeDocumentRepository(db)
    doc = doc_repo.get_by_id(user.company_id, employee_id, document_id)
    if not doc:
        raise NotFoundError("Document not found.")

    file_obj = FileRepository(db).get_by_id(user.company_id, doc.file_object_id)
    if not file_obj or not os.path.exists(file_obj.storage_path):
        raise NotFoundError("Document file not found.")

    # Path traversal protection: ensure stored path is strictly inside EMPLOYEE_DOCS_DIR
    docs_base_path = Path(
        getattr(settings, "EMPLOYEE_DOCS_DIR", "var/employee_documents")
    ).resolve()
    resolved_path = Path(file_obj.storage_path).resolve()
    if not resolved_path.is_relative_to(docs_base_path):
        logger.warning("Potential path traversal detected in employee document download")
        raise NotFoundError("Document not found.")

    # Audit download before returning
    AuditService(db).record(
        company_id=user.company_id,
        actor=user,
        action="EMPLOYEE_DOCUMENT_DOWNLOADED",
        entity_type="employee_document",
        entity_id=doc.id,
        details={
            "employee_id": str(employee_id),
            "document_id": str(doc.id),
            "document_type": doc.document_type,
        },
    )
    db.commit()

    return FileResponse(
        path=resolved_path,
        filename=file_obj.file_name,
        media_type=file_obj.file_type,
        content_disposition_type="attachment",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@documents_router.delete(
    "/{employee_id}/{document_id}",
    status_code=204,
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_employee_document(
    request: Request,
    employee_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.employee_documents", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    target_emp = EmployeeRepository(db).get_by_id_any_status(employee_id, user.company_id)
    if target_emp is None:
        raise NotFoundError("Employee not found.")

    doc_repo = EmployeeDocumentRepository(db)
    doc = doc_repo.get_by_id(user.company_id, employee_id, document_id)
    if not doc:
        raise NotFoundError("Document not found.")

    doc.deleted_at = datetime.now(UTC)

    AuditService(db).record(
        company_id=user.company_id,
        actor=user,
        action="EMPLOYEE_DOCUMENT_DELETED",
        entity_type="employee_document",
        entity_id=doc.id,
        details={
            "employee_id": str(employee_id),
            "document_id": str(doc.id),
            "document_type": doc.document_type,
        },
    )
    db.commit()


# ── Countries and states: the one shared list (5.2) ─────────────
regions_router = APIRouter(prefix="/regions", tags=["Regions"])


@regions_router.get("", response_model=list[RegionResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_regions(
    request: Request,
    user: User = Depends(require_permission("platform.regions", PermissionLevel.view)),
):
    return RegionService.list_regions()


# ── Platform payroll statistics, super admin only (5.8) ─────────
platform_router = APIRouter(prefix="/platform", tags=["Platform"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@platform_router.get("/payroll-stats", response_model=list[PayrollMonthStats])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def payroll_stats(
    request: Request,
    from_month: str = Query(..., alias="from", pattern=_MONTH_PATTERN),
    to_month: str = Query(..., alias="to", pattern=_MONTH_PATTERN),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return PayrollStatsService(db).stats(from_month, to_month)


# ── Platform statistics surface, super admin only (PART B) ──────


@platform_router.get("/stats/overview", response_model=PlatformStatsOverview)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_stats_overview(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return PlatformStatsService(db).get_overview(user)


@platform_router.get("/stats/companies", response_model=Page[CompanyStatsItem])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_stats_companies(
    request: Request,
    search: str | None = Query(default=None, max_length=100),
    status: str | None = Query(default=None, max_length=50),
    sort_by: str = Query(default="name", pattern="^(name|code|created_at|headcount)$"),
    sort_dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    items, total, pages = PlatformStatsService(db).list_companies(
        user,
        params,
        search=search,
        status_filter=status,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return Page(
        items=items,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@platform_router.get("/stats/payroll", response_model=Page[CompanyMonthlyPayrollStats])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_stats_payroll(
    request: Request,
    company_id: uuid.UUID | None = None,
    from_month: str | None = Query(default=None, alias="from", pattern=_MONTH_PATTERN),
    to_month: str | None = Query(default=None, alias="to", pattern=_MONTH_PATTERN),
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    items, total, pages = PlatformStatsService(db).list_payroll(
        user,
        params,
        company_id=company_id,
        from_month=from_month,
        to_month=to_month,
    )
    return Page(
        items=items,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@platform_router.get("/stats/activity", response_model=Page[CompanyActivityStats])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_stats_activity(
    request: Request,
    company_id: uuid.UUID | None = None,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    items, total, pages = PlatformStatsService(db).list_activity(
        user,
        params,
        company_id=company_id,
    )
    return Page(
        items=items,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@platform_router.get("/stats/platform-health", response_model=PlatformHealthStats)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_stats_platform_health(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return PlatformStatsService(db).get_platform_health(user)


# ── Platform rate updates, super admin only (5.9) ───────────────
# Sources the daily check reads; drafts a person fills in, verifies and approves. Only an
# approval changes live rates.


@platform_router.get("/rate-sources", response_model=Page[RateSourceResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_rate_sources(
    request: Request,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    items, total, pages = RateSourceService(db).list_sources(params)
    return Page(
        items=[RateSourceResponse.model_validate(s) for s in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@platform_router.post("/rate-sources", response_model=RateSourceResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_rate_source(
    request: Request,
    data: RateSourceCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateSourceResponse.model_validate(RateSourceService(db).create(data, user))


@platform_router.patch("/rate-sources/{source_id}", response_model=RateSourceResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_rate_source(
    request: Request,
    source_id: uuid.UUID,
    data: RateSourceUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateSourceResponse.model_validate(RateSourceService(db).update(source_id, data, user))


@platform_router.get("/rate-drafts", response_model=Page[RateDraftListItem])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_rate_drafts(
    request: Request,
    status: RateDraftStatus | None = None,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    items, total, pages = RateDraftService(db).list_drafts(params, status)
    return Page(
        items=[RateDraftListItem.model_validate(d) for d in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@platform_router.post("/rate-drafts", response_model=RateDraftDetail, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_rate_draft(
    request: Request,
    data: RateDraftCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateDraftService(db).create(data, user)


@platform_router.get("/rate-drafts/{draft_id}", response_model=RateDraftDetail)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_rate_draft(
    request: Request,
    draft_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateDraftService(db).detail(draft_id)


@platform_router.put("/rate-drafts/{draft_id}", response_model=RateDraftDetail)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_rate_draft(
    request: Request,
    draft_id: uuid.UUID,
    data: RateDraftUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateDraftService(db).update(draft_id, data, user)


@platform_router.post("/rate-drafts/{draft_id}/verify", response_model=RateDraftDetail)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def verify_rate_draft(
    request: Request,
    draft_id: uuid.UUID,
    data: RateDraftVerify,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateDraftService(db).verify(draft_id, data, user)


@platform_router.post("/rate-drafts/{draft_id}/approve", response_model=RateDraftDetail)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def approve_rate_draft(
    request: Request,
    draft_id: uuid.UUID,
    data: RateDraftApprove,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateDraftService(db).approve(draft_id, user)


@platform_router.post("/rate-drafts/{draft_id}/reject", response_model=RateDraftDetail)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reject_rate_draft(
    request: Request,
    draft_id: uuid.UUID,
    data: RateDraftReject,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    return RateDraftService(db).reject(draft_id, data, user)


# ── Global Search (route 134) ───────────────────────────────────
search_router = APIRouter(prefix="/search", tags=["Global Search"])


@search_router.get("", response_model=GlobalSearchResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def global_search(
    request: Request,
    q: str = Query(..., min_length=2, max_length=100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.search", PermissionLevel.view)),
):
    return GlobalSearchService(db).search(user.company_id, user, q)


# --- Approvals (phase 4, package 4.1) ---

approval_forms_router = APIRouter(prefix="/approval-forms", tags=["Approvals"])
approval_flows_router = APIRouter(prefix="/approval-flows", tags=["Approvals"])


@approval_forms_router.get("", response_model=list[ApprovalFormOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_approval_forms(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.approvals", PermissionLevel.view, PermissionScope.company)
    ),
):
    return ApprovalFlowService(db).list_forms(user.company_id)


@approval_flows_router.post("", response_model=ApprovalFlowOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_approval_flow(
    request: Request,
    data: ApprovalFlowWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.approvals", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return ApprovalFlowService(db).create_flow(user, data)


@approval_flows_router.put("/{flow_id}", response_model=ApprovalFlowOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_approval_flow(
    request: Request,
    flow_id: uuid.UUID,
    data: ApprovalFlowWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.approvals", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return ApprovalFlowService(db).update_flow(user, flow_id, data)


@approval_flows_router.delete("/{flow_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_approval_flow(
    request: Request,
    flow_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.approvals", PermissionLevel.configure, PermissionScope.company)
    ),
):
    ApprovalFlowService(db).delete_flow(user, flow_id)
    return Response(status_code=204)


approvals_router = APIRouter(prefix="/approvals", tags=["Approvals"])


@approvals_router.get("/inbox", response_model=list[ApprovalInboxItem])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def approval_inbox(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.approval_inbox", PermissionLevel.view)),
):
    return ApprovalInboxService(db).inbox(user)


# --- Approval delegation (SETTINGS_SPEC S41, package 25 phase 3 finding 25) ---


@approvals_router.get("/delegations/mine", response_model=list[DelegationOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def my_delegations(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.approval_inbox", PermissionLevel.view)),
):
    return ApprovalDelegationService(db).mine(user)


@approvals_router.get("/delegations", response_model=list[DelegationOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def company_delegations(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.approvals", PermissionLevel.view, PermissionScope.company)
    ),
):
    return ApprovalDelegationService(db).company(user)


@approvals_router.post("/delegations", response_model=DelegationOut, status_code=201)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
def create_delegation(
    request: Request,
    data: DelegationIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.approval_inbox", PermissionLevel.operate)),
):
    return ApprovalDelegationService(db).create(user, data)


@approvals_router.post("/delegations/{delegation_id}/end", response_model=DelegationOut)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
def end_delegation(
    request: Request,
    delegation_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.approval_inbox", PermissionLevel.operate)),
):
    return ApprovalDelegationService(db).end(user, delegation_id)


@approvals_router.post("/{request_id}/decision", response_model=ApprovalDecisionOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def decide_approval(
    request: Request,
    request_id: uuid.UUID,
    data: ApprovalDecisionIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("platform.approval_inbox", PermissionLevel.operate)),
):
    return ApprovalInboxService(db).decide(user, request_id, data)


# --- Templates (phase 5, package 5.1) ---

templates_router = APIRouter(prefix="/templates", tags=["Templates"])


def _templates_guard(level: PermissionLevel):
    return require_permission("platform.templates", level, PermissionScope.company)


@templates_router.get("", response_model=list[TemplateOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_templates(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_templates_guard(PermissionLevel.view)),
):
    return TemplateService(db).list_templates(user.company_id)


@templates_router.get("/{key}", response_model=TemplateOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_template(
    request: Request,
    key: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_templates_guard(PermissionLevel.view)),
):
    return TemplateService(db).get_template(user.company_id, key)


@templates_router.put("/{key}", response_model=TemplateOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def save_template(
    request: Request,
    key: str,
    data: TemplateWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_templates_guard(PermissionLevel.configure)),
):
    return TemplateService(db).save_template(user, key, data)


@templates_router.delete("/{key}", response_model=TemplateOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reset_template(
    request: Request,
    key: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_templates_guard(PermissionLevel.configure)),
):
    return TemplateService(db).reset_template(user, key)


@templates_router.post("/{key}/preview", response_model=TemplatePreviewOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def preview_template(
    request: Request,
    key: str,
    data: TemplateWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_templates_guard(PermissionLevel.configure)),
):
    return TemplateService(db).preview(user.company_id, key, data)


# --- Notification registry (phase 5, package 5.2) ---

notification_events_router = APIRouter(prefix="/notification-events", tags=["Notifications"])


@notification_events_router.get("", response_model=list[NotificationEventOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_notification_events(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "platform.notifications_config", PermissionLevel.view, PermissionScope.company
        )
    ),
):
    return NotificationRegistry(db).list_events(user.company_id)


@notification_events_router.put("", response_model=list[NotificationEventOut])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_notification_events(
    request: Request,
    data: NotificationSwitchesUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "platform.notifications_config", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    return NotificationRegistry(db).update(user, data)


# --- Saved views (Zoho "Create View") ---

saved_views_router = APIRouter(prefix="/saved-views", tags=["Saved views"])


def _saved_views_guard(level: PermissionLevel):
    return require_permission("platform.saved_views", level, PermissionScope.own)


@saved_views_router.get("", response_model=list[SavedViewOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_saved_views(
    request: Request,
    entity: SavedViewEntity,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_saved_views_guard(PermissionLevel.view)),
):
    return SavedViewService(db).list_views(user, entity)


@saved_views_router.post("", response_model=SavedViewOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_saved_view(
    request: Request,
    data: SavedViewCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_saved_views_guard(PermissionLevel.operate)),
):
    return SavedViewService(db).create_view(user, data)


@saved_views_router.patch("/{view_id}", response_model=SavedViewOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_saved_view(
    request: Request,
    view_id: uuid.UUID,
    data: SavedViewUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_saved_views_guard(PermissionLevel.operate)),
):
    return SavedViewService(db).update_view(user, view_id, data)


@saved_views_router.delete("/{view_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_saved_view(
    request: Request,
    view_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_saved_views_guard(PermissionLevel.operate)),
):
    SavedViewService(db).delete_view(user, view_id)
    return Response(status_code=204)


@saved_views_router.put("/{view_id}/company-default", response_model=SavedViewOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def set_company_default_view(
    request: Request,
    view_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "platform.company_views", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    return SavedViewService(db).set_company_default(user, view_id)


@saved_views_router.delete("/{view_id}/company-default", response_model=SavedViewOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def clear_company_default_view(
    request: Request,
    view_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "platform.company_views", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    return SavedViewService(db).clear_company_default(user, view_id)


@saved_views_router.post("/export")
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
def export_saved_view(
    request: Request,
    data: SavedViewExportIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.list_export", PermissionLevel.operate, PermissionScope.own)
    ),
):
    file_name, text = SavedViewService(db).export_view(user, data)
    return Response(
        content=text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{file_name}"'},
    )


# --- Dashboard layouts (package UI-03) ---

dashboard_layouts_router = APIRouter(prefix="/dashboard-layouts", tags=["Dashboard layouts"])


def _layouts_guard(level: PermissionLevel):
    return require_permission("platform.dashboard_layouts", level, PermissionScope.own)


@dashboard_layouts_router.get("/{dashboard_type}", response_model=DashboardLayoutOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_dashboard_layout(
    request: Request,
    dashboard_type: DashboardType,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_layouts_guard(PermissionLevel.view)),
):
    return DashboardLayoutService(db).get_layout(user, dashboard_type)


@dashboard_layouts_router.put("/{dashboard_type}", response_model=DashboardLayoutOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def save_dashboard_layout(
    request: Request,
    dashboard_type: DashboardType,
    data: DashboardLayoutIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_layouts_guard(PermissionLevel.operate)),
):
    return DashboardLayoutService(db).save_layout(user, dashboard_type, data)


# --- Calendar (package UI-03) ---

calendar_router = APIRouter(prefix="/calendar-events", tags=["Calendar"])


def _calendar_guard(level: PermissionLevel):
    return require_permission("platform.calendar", level, PermissionScope.own)


@calendar_router.get("", response_model=list[CalendarEventOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_calendar_events(
    request: Request,
    date_from: date = Query(alias="from"),
    date_to: date = Query(alias="to"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_calendar_guard(PermissionLevel.view)),
):
    return CalendarService(db).list_events(user, date_from, date_to)


@calendar_router.get("/reminders", response_model=list[CalendarEventOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def pending_calendar_reminders(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_calendar_guard(PermissionLevel.view)),
):
    return CalendarService(db).pending_reminders(user)


@calendar_router.post("", response_model=CalendarEventOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_calendar_event(
    request: Request,
    data: CalendarEventCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_calendar_guard(PermissionLevel.operate)),
):
    return CalendarService(db).create(user, data)


@calendar_router.patch("/{event_id}", response_model=CalendarEventOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_calendar_event(
    request: Request,
    event_id: uuid.UUID,
    data: CalendarEventUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_calendar_guard(PermissionLevel.operate)),
):
    return CalendarService(db).update(user, event_id, data)


@calendar_router.delete("/{event_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_calendar_event(
    request: Request,
    event_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_calendar_guard(PermissionLevel.operate)),
):
    CalendarService(db).delete(user, event_id)
    return Response(status_code=204)


# --- Bulk import and export (phase 6, package 6.6; Spec 10.2h) ---

imports_router = APIRouter(prefix="/imports", tags=["Import and export"])
_COMPANY = PermissionScope.company


def _csv_response(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@imports_router.get("/forms", response_model=list[ImportFormOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_import_forms(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("platform.import_export", PermissionLevel.view, _COMPANY)
    ),
):
    return ImportExportService(db).forms(user)


@imports_router.get("/departments/template")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def departments_template(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.import_departments", PermissionLevel.view, _COMPANY)
    ),
):
    return _csv_response(
        ImportExportService(db).template("departments"), "departments-template.csv"
    )


@imports_router.post("/departments", response_model=ImportResultOut)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
async def departments_import(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.import_departments", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    content = await read_upload_file_capped(file, max_bytes=MAX_IMPORT_BYTES, request=request)
    return ImportExportService(db).run_import(user, "departments", content)


@imports_router.get("/departments/export")
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def departments_export(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.export_departments", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    content = ImportExportService(db).export(user, "departments", None)
    return _csv_response(content, "departments.csv")


@imports_router.get("/holidays/template")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def holidays_template(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.import_holidays", PermissionLevel.view, PermissionScope.company
        )
    ),
):
    content = ImportExportService(db).template("holidays")
    return _csv_response(content, "holidays-template.csv")


@imports_router.post("/holidays", response_model=ImportResultOut)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
async def holidays_import(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.import_holidays", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    content = await read_upload_file_capped(file, max_bytes=MAX_IMPORT_BYTES, request=request)
    return ImportExportService(db).run_import(user, "holidays", content)


@imports_router.get("/holidays/export")
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def holidays_export(
    request: Request,
    year: int | None = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.export_holidays", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    content = ImportExportService(db).export(user, "holidays", year)
    return _csv_response(content, "holidays.csv")


@imports_router.get("/employees/template")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def employees_template(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.import_employees", PermissionLevel.view, _COMPANY)),
):
    content = ImportExportService(db).template("employees", user.company_id)
    return _csv_response(content, "employees-template.csv")


@imports_router.post("/employees", response_model=ImportResultOut)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
async def employees_import(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.import_employees", PermissionLevel.operate, _COMPANY)
    ),
):
    content = await read_upload_file_capped(file, max_bytes=MAX_IMPORT_BYTES, request=request)
    return ImportExportService(db).run_import(user, "employees", content)
