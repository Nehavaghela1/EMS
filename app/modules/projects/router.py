from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.exceptions import AppError, NotFoundError
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.roles import HR_OR_MANAGER_ROLES
from app.modules.identity.models import PermissionLevel, PermissionScope, User, UserRole
from app.modules.projects.schemas import (
    MemberRateUpdate,
    MembersFromGroupIn,
    MembersFromGroupOut,
    MilestoneCreate,
    MilestoneResponse,
    MilestoneUpdate,
    PagedProjectResponse,
    ProjectCreate,
    ProjectDocumentCreate,
    ProjectDocumentResponse,
    ProjectMemberCreate,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectSummaryResponse,
    ProjectUpdate,
    TaskCommentCreate,
    TaskCommentResponse,
    TaskCommentUpdate,
    TaskCreate,
    TaskReorder,
    TaskResponse,
    TaskUpdate,
    TimeEntryCreate,
    TimeEntryResponse,
    TimeEntryUpdate,
)
from app.modules.projects.service import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])

from app.modules.projects.client_portal_router import client_portal_router  # noqa: E402
from app.modules.projects.core_router import core_router  # noqa: E402
from app.modules.projects.gantt_router import gantt_router  # noqa: E402
from app.modules.projects.time_router import time_router  # noqa: E402

router.include_router(core_router)
router.include_router(time_router)
router.include_router(client_portal_router)
router.include_router(gantt_router)

# --- Projects (Routes 100-104) ---


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def create_project(
    request: Request,
    data: ProjectCreate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = ProjectService(db)
    return service.create_project(current_user.company_id, data, actor=current_user)


@router.get("", response_model=PagedProjectResponse)
def list_projects(
    status: str | None = Query(
        None, pattern="^(planning|active|on_hold|completed|cancelled|archived)$"
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.projects", PermissionLevel.view)),
):
    service = ProjectService(db)
    return service.list_projects(
        company_id=current_user.company_id,
        status=status,
        page=page,
        page_size=page_size,
        actor=current_user,
    )


# --- Time Entries / Timesheets (Routes 115-118) ---


@router.post("/time-entries", response_model=TimeEntryResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def create_time_entry(
    request: Request,
    data: TimeEntryCreate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.time_entries", PermissionLevel.operate)
    ),
):
    from app.modules.hr.models import Employee

    cid = current_user.company_id
    service = ProjectService(db)
    project = service.repo.get_project_by_id(cid, data.project_id)
    if not project:
        raise NotFoundError("Project not found.")

    emp_id = None
    # If admin/manager provided an employee_id explicitly, use it
    if data.employee_id and current_user.role in HR_OR_MANAGER_ROLES:
        target_emp = (
            db.query(Employee)
            .filter(Employee.id == data.employee_id, Employee.company_id == project.company_id)
            .first()
        )
        if not target_emp:
            raise NotFoundError("Selected employee record not found.")
        emp_id = target_emp.id
    else:
        query = db.query(Employee).filter(Employee.user_id == current_user.id)
        if current_user.company_id:
            query = query.filter(Employee.company_id == project.company_id)
        emp = query.first()
        if not emp:
            raise AppError(
                "You do not have an employee profile linked to your account. "
                "Admins and managers must have an employee profile or explicitly "
                "specify employee_id to log time.",
                details={"reason": "no_employee_profile"},
            )
        emp_id = emp.id

    is_admin_or_manager = current_user.role in HR_OR_MANAGER_ROLES
    return service.create_time_entry(
        project.company_id,
        emp_id,
        data,
        is_admin_or_manager=is_admin_or_manager,
        actor=current_user,
    )


@router.get("/time-entries", response_model=list[TimeEntryResponse])
def list_time_entries(
    project_id: UUID | None = Query(None),
    employee_id: UUID | None = Query(None),
    status: str | None = Query(None, pattern="^(draft|submitted|approved|rejected)$"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.time_entries", PermissionLevel.view)),
):
    service = ProjectService(db)
    target_employee_id = employee_id
    if current_user.role == UserRole.employee:
        from app.modules.hr.repository import EmployeeRepository

        emp = EmployeeRepository(db).get_by_user_id(current_user.company_id, current_user.id)
        target_employee_id = emp.id if emp else None
    return service.list_time_entries(
        current_user.company_id,
        project_id,
        target_employee_id,
        status,
        start_date,
        end_date,
        actor=current_user,
    )


@router.put("/time-entries/{entry_id}", response_model=TimeEntryResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def update_time_entry(
    request: Request,
    entry_id: UUID,
    data: TimeEntryUpdate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.time_entries", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    user_emp_id = None
    if current_user.role == UserRole.employee:
        from app.modules.hr.repository import EmployeeRepository

        emp = EmployeeRepository(db).get_by_user_id(current_user.company_id, current_user.id)
        user_emp_id = emp.id if emp else None
    return service.update_time_entry(
        current_user.company_id, entry_id, user_emp_id, data, actor=current_user
    )


@router.post("/time-entries/{entry_id}/approve", response_model=TimeEntryResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def approve_time_entry(
    request: Request,
    entry_id: UUID,
    status_action: str = Query("approved", pattern="^(approved|rejected)$"),
    rejection_reason: str | None = Query(None),
    overtime: bool | None = Query(None),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.time_entries", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = ProjectService(db)
    return service.approve_reject_time_entry(
        current_user.company_id,
        entry_id,
        status_action,
        current_user.id,
        actor=current_user,
        rejection_reason=rejection_reason,
        overtime=overtime,
    )


@router.delete("/time-entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def delete_time_entry(
    request: Request,
    entry_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.time_entries", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    user_emp_id = None
    if current_user.role == UserRole.employee:
        from app.modules.hr.repository import EmployeeRepository

        emp = EmployeeRepository(db).get_by_user_id(current_user.company_id, current_user.id)
        user_emp_id = emp.id if emp else None
    service.delete_time_entry(
        current_user.company_id, entry_id, user_employee_id=user_emp_id, actor=current_user
    )


# --- Tasks & Task Comments Specific Endpoints (not starting with {project_id}) ---


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.tasks", PermissionLevel.view)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.get_task(cid, task_id, current_user)


@router.put("/tasks/{task_id}", response_model=TaskResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def update_task(
    request: Request,
    task_id: UUID,
    data: TaskUpdate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.tasks", PermissionLevel.operate)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.update_task(cid, task_id, current_user, data)


@router.put("/tasks/{task_id}/reorder", response_model=TaskResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def reorder_task(
    request: Request,
    task_id: UUID,
    data: TaskReorder,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.tasks", PermissionLevel.operate)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.reorder_task(cid, task_id, current_user, data.position)


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def delete_task(
    request: Request,
    task_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.tasks", PermissionLevel.operate)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    service.delete_task(cid, task_id, current_user)


@router.post(
    "/tasks/{task_id}/comments",
    response_model=TaskCommentResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def add_task_comment(
    request: Request,
    task_id: UUID,
    data: TaskCommentCreate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.task_comments", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.add_comment(cid, task_id, current_user, data)


@router.put(
    "/tasks/{task_id}/comments/{comment_id}",
    response_model=TaskCommentResponse,
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def update_task_comment(
    request: Request,
    task_id: UUID,
    comment_id: UUID,
    data: TaskCommentUpdate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.task_comments", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.update_comment(cid, task_id, comment_id, current_user, data)


@router.delete(
    "/tasks/{task_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def delete_task_comment(
    request: Request,
    task_id: UUID,
    comment_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.task_comments", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    cid = current_user.company_id
    service.delete_comment(cid, task_id, comment_id, current_user)


@router.get("/tasks/{task_id}/comments", response_model=list[TaskCommentResponse])
def list_task_comments(
    task_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.task_comments", PermissionLevel.view)
    ),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.list_comments(cid, task_id, current_user)


# --- Milestones Global Update/Delete ---


@router.put("/milestones/{milestone_id}", response_model=MilestoneResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def update_milestone(
    request: Request,
    milestone_id: UUID,
    data: MilestoneUpdate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.milestones", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.update_milestone(cid, milestone_id, current_user, data)


@router.delete("/milestones/{milestone_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def delete_milestone(
    request: Request,
    milestone_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.milestones", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    cid = current_user.company_id
    service.delete_milestone(cid, milestone_id, current_user)


# --- Dynamic Project ID Routes ---


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.projects", PermissionLevel.view)),
):
    service = ProjectService(db)
    return service.get_project(current_user.company_id, project_id, actor=current_user)


@router.put("/{project_id}", response_model=ProjectResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def update_project(
    request: Request,
    project_id: UUID,
    data: ProjectUpdate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = ProjectService(db)
    return service.update_project(current_user.company_id, project_id, data, actor=current_user)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_project(
    request: Request,
    project_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.projects", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = ProjectService(db)
    service.delete_project(current_user.company_id, project_id, actor=current_user)


@router.get("/{project_id}/summary", response_model=ProjectSummaryResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_project_summary(
    request: Request,
    project_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.projects", PermissionLevel.view)),
):
    service = ProjectService(db)
    return service.get_project_summary(current_user.company_id, project_id, actor=current_user)


# --- Project Members (Routes 105-107) ---


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def add_project_member(
    request: Request,
    project_id: UUID,
    data: ProjectMemberCreate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.members", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = ProjectService(db)
    return service.add_member(current_user.company_id, project_id, data, actor=current_user)


@router.post("/{project_id}/members/from-group", response_model=MembersFromGroupOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def add_project_members_from_group(
    request: Request,
    project_id: UUID,
    data: MembersFromGroupIn,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.members", PermissionLevel.operate, PermissionScope.team)
    ),
):
    return ProjectService(db).add_members_from_group(
        current_user.company_id, project_id, data, actor=current_user
    )


@router.get("/{project_id}/members", response_model=list[ProjectMemberResponse])
def list_project_members(
    project_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.members", PermissionLevel.view)),
):
    service = ProjectService(db)
    return service.list_members(current_user.company_id, project_id, actor=current_user)


@router.put(
    "/{project_id}/members/{employee_id}/rate",
    response_model=ProjectMemberResponse,
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def update_project_member_rate(
    request: Request,
    project_id: UUID,
    employee_id: UUID,
    data: MemberRateUpdate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.members", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = ProjectService(db)
    return service.update_member_rate(
        current_user.company_id, project_id, employee_id, data, actor=current_user
    )


@router.delete("/{project_id}/members/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def remove_project_member(
    request: Request,
    project_id: UUID,
    employee_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.members", PermissionLevel.operate, PermissionScope.team)
    ),
):
    service = ProjectService(db)
    service.remove_member(current_user.company_id, project_id, employee_id, actor=current_user)


# --- Project Tasks (Routes 108-112) ---


@router.post(
    "/{project_id}/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def create_task(
    request: Request,
    project_id: UUID,
    data: TaskCreate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.tasks", PermissionLevel.operate)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.create_task(cid, project_id, current_user, data)


@router.get("/{project_id}/tasks", response_model=list[TaskResponse])
def list_tasks(
    project_id: UUID,
    status: str | None = Query(None, pattern="^(todo|in_progress|review|done|cancelled)$"),
    assigned_to: UUID | None = Query(None),
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.tasks", PermissionLevel.view)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.list_tasks(cid, project_id, current_user, status, assigned_to)


# --- Project Milestones (Routes 119-120) ---


@router.post(
    "/{project_id}/milestones",
    response_model=MilestoneResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def create_milestone(
    request: Request,
    project_id: UUID,
    data: MilestoneCreate,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(
        require_permission("projects.milestones", PermissionLevel.operate)
    ),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.create_milestone(cid, project_id, current_user, data)


@router.get("/{project_id}/milestones", response_model=list[MilestoneResponse])
def list_milestones(
    project_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.milestones", PermissionLevel.view)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.list_milestones(cid, project_id, current_user)


# --- Project Documents ---


@router.post(
    "/{project_id}/documents",
    response_model=ProjectDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
async def add_project_document(
    project_id: UUID,
    request: Request,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.documents", PermissionLevel.operate)),
):
    service = ProjectService(db)
    cid = current_user.company_id

    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" in content_type:
        from starlette.datastructures import UploadFile

        from app.core.exceptions import PayloadTooLargeError, ValidationError
        from app.core.upload_validation import read_upload_file_capped
        from app.modules.platform.service import FileService

        form = await request.form()
        uploaded_file = form.get("file")
        if not isinstance(uploaded_file, UploadFile):
            raise ValidationError("File is required for upload.")

        file_bytes = await read_upload_file_capped(uploaded_file, request=request)
        if len(file_bytes) > 10 * 1024 * 1024:
            raise PayloadTooLargeError("File size exceeds project document limit of 10 MB.")

        desc = form.get("description")
        desc_str = str(desc) if desc else None
        file_name = getattr(uploaded_file, "filename", "document") or "document"
        file_type = (
            getattr(uploaded_file, "content_type", "application/octet-stream")
            or "application/octet-stream"
        )

        file_obj = FileService(db).upload_file(
            company_id=current_user.company_id,
            user_id=current_user.id,
            file_name=file_name,
            file_type=file_type,
            file_bytes=file_bytes,
            actor=current_user,
        )
        doc_create = ProjectDocumentCreate(
            file_id=file_obj.id,
            name=file_obj.file_name,
            file_name=file_obj.file_name,
            file_size=file_obj.file_size,
            file_type=file_obj.file_type,
            description=desc_str,
        )
        return service.add_document(cid, project_id, doc_create, current_user)
    else:
        # Standard JSON body. A bad or incomplete body is a 422, never a 500 (BUG-077).
        from pydantic import ValidationError as PydanticValidationError

        from app.core.exceptions import ValidationError as AppValidationError

        try:
            body = await request.json()
        except ValueError as exc:
            raise AppValidationError("The request body must be valid JSON.") from exc
        if not isinstance(body, dict):
            raise AppValidationError("The request body must be a JSON object.")
        try:
            doc_create = ProjectDocumentCreate.model_validate(body)
        except PydanticValidationError as exc:
            reasons = "; ".join(
                str(e.get("msg", "")).removeprefix("Value error, ") for e in exc.errors()
            )
            raise AppValidationError(reasons or "Invalid document details.") from exc
        return service.add_document(cid, project_id, doc_create, current_user)


@router.get("/{project_id}/documents", response_model=list[ProjectDocumentResponse])
def list_project_documents(
    project_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.documents", PermissionLevel.view)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    return service.list_documents(cid, project_id, current_user)


@router.delete("/{project_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def delete_project_document(
    request: Request,
    project_id: UUID,
    document_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.documents", PermissionLevel.operate)),
):
    service = ProjectService(db)
    cid = current_user.company_id
    service.delete_document(cid, project_id, document_id, current_user)


@router.get("/{project_id}/documents/{document_id}/download")
def download_project_document(
    project_id: UUID,
    document_id: UUID,
    db: Session = Depends(get_tenant_db),
    current_user: User = Depends(require_permission("projects.documents", PermissionLevel.view)),
):
    import os

    from fastapi.responses import FileResponse

    from app.modules.platform.models import FileObject

    service = ProjectService(db)
    cid = current_user.company_id
    # Rule 1 & Rule 5: Project membership check (members, PM, HR, owner)
    project, _, _ = service._check_project_membership(cid, project_id, current_user)

    doc = service.repo.get_project_document(project.company_id, document_id)
    if not doc or doc.deleted_at is not None:
        raise NotFoundError("Document not found.")

    file_obj = db.query(FileObject).filter(FileObject.id == doc.file_id).first()
    if not file_obj or not os.path.exists(file_obj.storage_path):
        raise NotFoundError("File not found on disk.")

    return FileResponse(
        path=file_obj.storage_path,
        filename=doc.name or file_obj.file_name,
        media_type=doc.file_type or file_obj.file_type or "application/octet-stream",
    )
