import os
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, get_tenant_db, require_permission
from app.core.employee_fields import hidden_employee_keys
from app.core.exceptions import NotFoundError
from app.core.jobs import authorize_export_job, register_job
from app.core.locale import company_name_formatter
from app.core.pagination import Page, PageParams, page_params
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.regions import nationality_options
from app.modules.hr.contacts_service import ContactPrivacyService, PersonalFieldPrivacy
from app.modules.hr.models import Department, Employee, EmploymentType
from app.modules.hr.schemas import (
    AttritionReport,
    BulkActionRequest,
    BulkActionResponse,
    CareerEventOut,
    CelebrationItem,
    ChecklistItemCreate,
    ChecklistItemOut,
    ChecklistTick,
    ClearanceQueueItemResponse,
    ContactCreateRequest,
    ContactResponse,
    ContactVerifyRequest,
    CustomFieldCreate,
    CustomFieldUpdate,
    DepartmentCreateRequest,
    DepartmentResponse,
    DepartmentTreeNode,
    DepartmentUpdateRequest,
    EmployeeAddressCreate,
    EmployeeAddressResponse,
    EmployeeAddressUpdate,
    EmployeeChecklistItemOut,
    EmployeeCreateRequest,
    EmployeeCreateResponse,
    EmployeeEducationCreate,
    EmployeeEducationResponse,
    EmployeeEducationUpdate,
    EmployeeEmergencyContactCreate,
    EmployeeEmergencyContactResponse,
    EmployeeEmergencyContactUpdate,
    EmployeeExperienceCreate,
    EmployeeExperienceResponse,
    EmployeeExperienceUpdate,
    EmployeeExportJobResponse,
    EmployeeExportRequest,
    EmployeeFieldLayout,
    EmployeeFieldOut,
    EmployeeInviteInfo,
    EmployeeNationalityOut,
    EmployeePanRevealResponse,
    EmployeeResponse,
    EmployeeSkillCreate,
    EmployeeSkillResponse,
    EmployeeSkillUpdate,
    EmployeeUpdateRequest,
    ExitReasonOut,
    FieldOrderWrite,
    FieldSectionsWrite,
    FnFCaseResponse,
    FnFClearanceUpdateRequest,
    FnFFinanceClearanceResponse,
    FnFHRClearanceResponse,
    FnFITClearanceResponse,
    FnFSettlementResponse,
    GroupDefinition,
    GroupListItem,
    GroupMemberPreview,
    GroupResponse,
    GroupWriteRequest,
    LetterIssueDirect,
    LetterOut,
    LetterReject,
    LetterRequestCreate,
    LetterTypeOut,
    ManagerSearchResponse,
    MeContactsResponse,
    MePrivacyUpdateRequest,
    NationalityOption,
    OrgChartPerson,
    PeopleListItemCreate,
    PeopleListItemOut,
    PeopleListItemUpdate,
    PeopleListKind,
    PeopleListOrder,
    PrivacyChoicesResponse,
    ProbationDecisionRequest,
    ProbationDecisionResponse,
    ProfileChangeCreate,
    ProfileChangeOut,
    ResignationApproveRequest,
    ResignationSubmitRequest,
    StandardFieldUpdate,
    TerminationRequest,
)
from app.modules.hr.service import (
    ClearanceChecklistService,
    DepartmentService,
    EmployeeFieldService,
    EmployeeSectionService,
    EmployeeService,
    GroupService,
    LetterService,
    PeopleListService,
    ProfileChangeService,
)
from app.modules.identity.models import Company, PermissionLevel, PermissionScope, User, UserRole
from app.modules.platform.service import AuditService
from app.workers.celery_app import celery_app

departments_router = APIRouter(prefix="/departments", tags=["Departments"])


async def bind_employee_field_visibility(
    db: Session = Depends(get_tenant_db), user: User = Depends(get_current_user)
) -> None:
    """Work prompt 25: the response keys this company hides, for the employee response
    serializer. Async on purpose: a context variable set here is seen when FastAPI
    serializes the response; one set in a sync (threadpool) dependency would be lost."""
    if user.company_id is None:
        return
    from starlette.concurrency import run_in_threadpool

    keys = await run_in_threadpool(EmployeeFieldService(db).hidden_response_keys, user.company_id)
    hidden_employee_keys.set(keys)


employees_router = APIRouter(
    prefix="/employees",
    tags=["Employees"],
    dependencies=[Depends(bind_employee_field_visibility)],
)
employee_fields_router = APIRouter(prefix="/employee-fields", tags=["Employee fields"])
groups_router = APIRouter(prefix="/groups", tags=["Groups"])
profile_changes_router = APIRouter(prefix="/profile-changes", tags=["Profile changes"])
letters_router = APIRouter(prefix="/letters", tags=["Letters"])
clearance_checklist_router = APIRouter(prefix="/clearance-checklist", tags=["Exit"])
people_lists_router = APIRouter(prefix="/people-lists", tags=["People lists"])
me_contacts_router = APIRouter(prefix="/me", tags=["My account"])
people_router = APIRouter(prefix="/people", tags=["People"])


def _to_department_response(department: Department, employee_count: int) -> DepartmentResponse:
    return DepartmentResponse(
        id=department.id,
        name=department.name,
        code=department.code,
        parent_id=department.parent_id,
        description=department.description,
        head_employee_id=department.head_employee_id,
        clearance_function=department.clearance_function,
        employee_count=employee_count,
        created_at=department.created_at,
        is_active=department.is_active,
        deputy_head_employee_id=department.deputy_head_employee_id,
        cost_centre=department.cost_centre,
        headcount_limit=department.headcount_limit,
        over_limit=(
            department.headcount_limit is not None and employee_count > department.headcount_limit
        ),
    )


@departments_router.get("/tree", response_model=list[DepartmentTreeNode])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def department_tree(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.departments", PermissionLevel.view)),
):
    """6.1: every live department nested under its parent."""
    return DepartmentService(db).tree(user.company_id)


@departments_router.get("", response_model=Page[DepartmentResponse])
def list_departments(
    q: str | None = None,
    sort: str | None = None,
    active_only: bool = False,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.departments", PermissionLevel.view)),
):
    items, total, pages, counts = DepartmentService(db).list_departments(
        user.company_id, q=q, sort=sort, page_params=params, active_only=active_only
    )
    return Page(
        items=[_to_department_response(d, counts.get(d.id, 0)) for d in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@departments_router.post("", response_model=DepartmentResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_department(
    request: Request,
    data: DepartmentCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.departments", PermissionLevel.configure, PermissionScope.company)
    ),
):
    department, count = DepartmentService(db).create_department(user.company_id, data, actor=user)
    return _to_department_response(department, count)


@departments_router.get("/{department_id}", response_model=DepartmentResponse)
def get_department(
    department_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.departments", PermissionLevel.view)),
):
    department, count = DepartmentService(db).get_department(user.company_id, department_id)
    return _to_department_response(department, count)


@departments_router.put("/{department_id}", response_model=DepartmentResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_department(
    request: Request,
    department_id: uuid.UUID,
    data: DepartmentUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.departments", PermissionLevel.configure, PermissionScope.company)
    ),
):
    department, count = DepartmentService(db).update_department(
        user.company_id, department_id, data, actor=user
    )
    return _to_department_response(department, count)


@departments_router.delete("/{department_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_department(
    request: Request,
    department_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.departments", PermissionLevel.configure, PermissionScope.company)
    ),
):
    DepartmentService(db).delete_department(user.company_id, department_id, actor=user)


def _to_employee_response(
    employee: Employee,
    company_map: dict[uuid.UUID, str] | None = None,
    manager: Employee | None = None,
    system_role: str | None = None,
    viewer_user: User | None = None,
    name_of: Callable[[Employee], str] | None = None,
    privacy: PersonalFieldPrivacy | None = None,
) -> EmployeeResponse:
    """``name_of`` is the company's name formatter; needed only with ``manager``.
    ``privacy`` is the viewer's rule for colleagues' personal fields: without it the
    mobile number is left out, so a caller cannot forget the rule and leak it."""
    resp = EmployeeResponse.model_validate(employee)
    if system_role is not None:
        resp.system_role = system_role
    elif hasattr(employee, "system_role") and employee.system_role is not None:
        val = employee.system_role
        resp.system_role = val.value if hasattr(val, "value") else str(val)
    resp.company_id = employee.company_id
    if company_map and employee.company_id in company_map:
        resp.company_name = company_map[employee.company_id]
    if manager:
        assert name_of is not None
        resp.manager_name = name_of(manager)
        resp.manager_email = manager.email
        resp.manager_position = manager.position

    # Hide personal_email from non-HR callers (unless viewing self)
    if viewer_user is not None:
        is_hr_or_owner = viewer_user.role in (
            UserRole.hr_admin,
            UserRole.owner,
        )
        is_self = employee.user_id is not None and employee.user_id == viewer_user.id
        if not is_hr_or_owner and not is_self:
            resp.personal_email = None
    if privacy is None or not privacy.can_see(employee, "mobile_number"):
        resp.phone = None

    return resp


def _to_employee_create_response(employee: Employee, sent_to: str) -> EmployeeCreateResponse:
    # Always set by EmployeeService.create_employee/resend_invite in the same
    # transaction that generated the activation token — never actually None here.
    assert employee.activation_expires_at is not None
    # Dump with every field so the create response validates; its own serializer then
    # drops what the company hides, as for every employee response.
    token = hidden_employee_keys.set(frozenset())
    try:
        base = EmployeeResponse.model_validate(employee).model_dump()
    finally:
        hidden_employee_keys.reset(token)
    return EmployeeCreateResponse(
        **base,
        invite=EmployeeInviteInfo(sent_to=sent_to, expires_at=employee.activation_expires_at),
    )


@employees_router.get("/managers/search", response_model=list[ManagerSearchResponse])
def search_managers(
    q: str | None = None,
    exclude_id: uuid.UUID | None = None,
    limit: int = 15,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.team)
    ),
):
    """Debounced search for candidate reporting managers."""
    return EmployeeService(db).search_managers(
        user.company_id,
        q=q,
        exclude_id=exclude_id,
        limit=min(limit, 50),
        actor=user,
    )


@employees_router.get("", response_model=Page[EmployeeResponse])
def list_employees(
    q: str | None = None,
    company_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    role: str | None = None,
    system_role: str | None = None,
    is_active: bool | None = None,
    level: str | None = None,
    employment_type: EmploymentType | None = None,
    reporting_manager_id: uuid.UUID | None = None,
    designation_id: uuid.UUID | None = None,
    grade_id: uuid.UUID | None = None,
    employment_type_id: uuid.UUID | None = None,
    sort: str | None = None,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.team)
    ),
):
    target_company_id = user.company_id
    effective_role = role or system_role
    items, total, pages = EmployeeService(db).list_employees(
        target_company_id,
        user,
        q=q,
        department_id=department_id,
        designation_id=designation_id,
        grade_id=grade_id,
        employment_type_id=employment_type_id,
        is_active=is_active,
        level=level,
        employment_type=employment_type,
        reporting_manager_id=reporting_manager_id,
        role=effective_role,
        sort=sort,
        page_params=params,
    )

    company_map: dict[uuid.UUID, str] = {}
    user_role_map: dict[uuid.UUID, str] = {}
    if items:
        company_ids = {e.company_id for e in items if e.company_id}
        if company_ids:
            from sqlalchemy import select

            rows = db.execute(
                select(Company.id, Company.name).where(Company.id.in_(company_ids))
            ).all()
            company_map = {r[0]: r[1] for r in rows}

        user_ids = {e.user_id for e in items if e.user_id}
        if user_ids:
            from sqlalchemy import select

            user_rows = db.execute(select(User.id, User.role).where(User.id.in_(user_ids))).all()
            user_role_map = {
                r[0]: (r[1].value if hasattr(r[1], "value") else str(r[1])) for r in user_rows
            }

    privacy = PersonalFieldPrivacy(db, user)
    return Page(
        items=[
            _to_employee_response(
                e,
                company_map,
                system_role=user_role_map.get(e.user_id) if e.user_id else None,
                viewer_user=user,
                privacy=privacy,
            )
            for e in items
        ],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@employees_router.post("", response_model=EmployeeCreateResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_employee(
    request: Request,
    data: EmployeeCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    employee, sent_to = EmployeeService(db).create_employee(user.company_id, data, user)
    return _to_employee_create_response(employee, sent_to)


@employees_router.get("/nationality-options", response_model=list[NationalityOption])
def list_nationality_options(
    user: User = Depends(require_permission("hr.employees", PermissionLevel.view)),
):
    """Work prompt 32: the ISO country list the backend validates a nationality against."""
    return nationality_options()


@employees_router.get("/{employee_id}/nationality", response_model=EmployeeNationalityOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_nationality(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employees", PermissionLevel.view)),
):
    """Work prompt 32: personal data, its own route so no response a manager or peer can
    already read carries it. Own, or an employee the caller's reach covers; else 404."""
    return EmployeeService(db).nationality(user.company_id, employee_id, user)


@employees_router.get("/me", response_model=EmployeeResponse)
def get_my_employee(
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employees", PermissionLevel.view)),
):
    employee = EmployeeService(db).get_my_employee_record(user.company_id, user)
    system_role = user.role.value if hasattr(user.role, "value") else str(user.role)
    return _to_employee_response(
        employee,
        system_role=system_role,
        viewer_user=user,
        privacy=PersonalFieldPrivacy(db, user),
    )


@employees_router.post(
    "/me/pan/reveal",
    response_model=EmployeePanRevealResponse,
    status_code=200,
)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def reveal_my_pan(
    request: Request,
    response: Response,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.pan", PermissionLevel.operate)),
):
    """Return decrypted PAN for caller's own employee record.
    Rate-limited 5/minute. Audited with the last three characters only.
    Cache-Control: private, no-store.
    """
    response.headers["Cache-Control"] = "private, no-store"
    emp_id, pan, last3 = EmployeeService(db).reveal_pan(user.company_id, None, user)
    return EmployeePanRevealResponse(employee_id=emp_id, tax_id=pan, tax_id_last3=last3)


@employees_router.get("/resignations", response_model=list[EmployeeResponse])
def list_resignations(
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.resignations", PermissionLevel.view, PermissionScope.team)
    ),
):
    items, total, pages = EmployeeService(db).list_employees(
        user.company_id,
        user,
        q=None,
        department_id=None,
        is_active=None,
        level=None,
        employment_type=None,
        reporting_manager_id=None,
        sort=None,
        # Filtered in SQL: reading a first page of everyone and filtering it in Python
        # dropped every resignation past that page (package 25 phase 3).
        page_params=PageParams(page=1, limit=1000),
        resigned_only=True,
    )
    privacy = PersonalFieldPrivacy(db, user)
    return [_to_employee_response(e, viewer_user=user, privacy=privacy) for e in items]


def _build_full_employee_response(
    db: Session, employee: Employee, viewer_user: User | None = None
) -> EmployeeResponse:
    company_map: dict[uuid.UUID, str] = {}
    if employee.company_id:
        company = db.scalar(select(Company).where(Company.id == employee.company_id))
        if company:
            company_map[company.id] = company.name
    manager = None
    if employee.reporting_manager_id:
        manager = db.scalar(
            select(Employee).where(
                Employee.id == employee.reporting_manager_id, Employee.deleted_at.is_(None)
            )
        )
    system_role = None
    if employee.user_id:
        system_role = db.scalar(select(User.role).where(User.id == employee.user_id))
    name_of = company_name_formatter(db, employee.company_id)
    resp = _to_employee_response(
        employee,
        company_map,
        manager,
        system_role,
        viewer_user=viewer_user,
        name_of=name_of,
        privacy=PersonalFieldPrivacy(db, viewer_user) if viewer_user is not None else None,
    )
    if employee.second_reporting_manager_id:
        second = db.scalar(
            select(Employee).where(
                Employee.id == employee.second_reporting_manager_id,
                Employee.deleted_at.is_(None),
            )
        )
        if second:
            resp.second_manager_name = name_of(second)
    return resp


# ── Bulk Actions & Export (Spec 2.4) ──────────────────────────


@employees_router.post("/bulk/deactivate", response_model=BulkActionResponse)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def bulk_deactivate_employees(
    request: Request,
    data: BulkActionRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return EmployeeService(db).bulk_deactivate(user.company_id, data.employee_ids, actor=user)


@employees_router.post("/bulk/reactivate", response_model=BulkActionResponse)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def bulk_reactivate_employees(
    request: Request,
    data: BulkActionRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return EmployeeService(db).bulk_reactivate(user.company_id, data.employee_ids, actor=user)


@employees_router.post("/bulk/resend-invite", response_model=BulkActionResponse)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def bulk_resend_invite_employees(
    request: Request,
    data: BulkActionRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return EmployeeService(db).bulk_resend_invite(user.company_id, data.employee_ids, actor=user)


@employees_router.post("/export", response_model=EmployeeExportJobResponse, status_code=202)
@limiter.limit("5/hour", key_func=get_user_or_ip_key)
def export_employees(
    request: Request,
    data: EmployeeExportRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employee_export", PermissionLevel.operate, PermissionScope.team)
    ),
):
    # Record EMPLOYEES_EXPORT_REQUESTED audit row
    AuditService(db).record(
        company_id=user.company_id,
        actor=user,
        action="EMPLOYEES_EXPORT_REQUESTED",
        entity_type="employee",
        entity_id=None,
        details={
            "filters": data.model_dump(exclude_none=True, mode="json"),
        },
    )
    db.commit()

    from app.workers.tasks.hr import export_employees_csv_task

    task = export_employees_csv_task.delay(
        company_id=str(user.company_id),
        actor_id=str(user.id),
        actor_role=user.role.value,
        q=data.q,
        department_id=str(data.department_id) if data.department_id else None,
        is_active=data.is_active,
        level=data.level,
        employment_type=data.employment_type.value if data.employment_type else None,
        reporting_manager_id=str(data.reporting_manager_id) if data.reporting_manager_id else None,
        role=data.role,
        employee_ids=[str(x) for x in data.employee_ids] if data.employee_ids else None,
    )
    register_job(
        task.id,
        company_id=user.company_id,
        user_id=user.id,
        kind="employee_export",
    )
    return EmployeeExportJobResponse(job_id=task.id)


@employees_router.get("/export/{job_id}/download")
def download_employee_export(
    job_id: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employee_export", PermissionLevel.view, PermissionScope.team)
    ),
):
    authorize_export_job(job_id, user, not_found_message="Export not found.")

    async_result = celery_app.AsyncResult(job_id)
    if async_result.state != "SUCCESS":
        raise NotFoundError("Export not found or still processing.")

    result = async_result.result
    if not isinstance(result, dict):
        raise NotFoundError("Export data not found.")

    # Cross-company isolation
    if result.get("company_id") and result.get("company_id") != str(user.company_id):
        raise NotFoundError("Export not found.")

    # Authorization: Requester, or HR Admin / Owner of same company
    requester_id = result.get("requester_id")
    is_requester = requester_id and str(user.id) == requester_id
    is_hr_or_owner = user.role in (UserRole.hr_admin, UserRole.owner)
    if not (is_requester or is_hr_or_owner):
        raise NotFoundError("Export not found.")

    file_path = result.get("file_path")

    # Check expiration (24h)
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

    file_name = result.get("file_name", "employees.csv")

    # Audit download
    AuditService(db).record(
        company_id=user.company_id,
        actor=user,
        action="EMPLOYEES_EXPORT_DOWNLOADED",
        entity_type="employee",
        entity_id=None,
        details={"job_id": job_id, "file_name": file_name},
    )
    db.commit()

    return FileResponse(
        path=file_path,
        filename=file_name,
        media_type="text/csv",
        headers={"Cache-Control": "no-store"},
    )


@employees_router.get("/org-chart", response_model=list[OrgChartPerson])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def get_org_chart(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    return EmployeeService(db).org_chart(user.company_id)


@employees_router.get("/clearance-queue", response_model=Page[ClearanceQueueItemResponse])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def get_clearance_queue(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.clearance", PermissionLevel.view, PermissionScope.team)
    ),
):
    items, total = EmployeeService(db).list_clearance_queue(
        user.company_id, user, page=page, limit=limit
    )
    pages = (total + limit - 1) // limit if total and limit > 0 else 0
    return Page(
        items=[ClearanceQueueItemResponse.model_validate(i) for i in items],
        page=page,
        limit=limit,
        total=total,
        pages=pages,
        has_next=page < pages,
    )


@employees_router.get("/fnf-cases", response_model=Page[FnFCaseResponse])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def list_fnf_cases(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.fnf", PermissionLevel.view, PermissionScope.company)
    ),
):
    items, total = EmployeeService(db).list_fnf_cases(user.company_id, page=page, limit=limit)
    pages = (total + limit - 1) // limit if total else 0
    return Page(
        items=[FnFCaseResponse.model_validate(i) for i in items],
        page=page,
        limit=limit,
        total=total,
        pages=pages,
        has_next=page < pages,
    )


@employees_router.post("/{employee_id}/reactivate", response_model=EmployeeResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reactivate_employee(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    employee = EmployeeService(db).reactivate_employee(user.company_id, employee_id, actor=user)
    return _build_full_employee_response(db, employee, viewer_user=user)


@employees_router.get("/exit-reasons", response_model=list[ExitReasonOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_exit_reasons(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employee_edit", PermissionLevel.view)),
):
    return EmployeeService(db).exit_reasons(user.company_id)


@employees_router.get("/reports/attrition", response_model=AttritionReport)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def attrition_report(
    request: Request,
    date_from: date = Query(...),
    date_to: date = Query(...),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.attrition_report", PermissionLevel.view, PermissionScope.company)
    ),
):
    return EmployeeService(db).attrition(user.company_id, date_from, date_to)


@employees_router.get(
    "/{employee_id}/clearance-checklist", response_model=list[EmployeeChecklistItemOut]
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_clearance_checklist(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.clearance", PermissionLevel.view, PermissionScope.team)
    ),
):
    return ClearanceChecklistService(db).for_employee(user, employee_id)


@employees_router.put(
    "/{employee_id}/clearance-checklist/{item_id}",
    response_model=list[EmployeeChecklistItemOut],
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def tick_clearance_item(
    request: Request,
    employee_id: uuid.UUID,
    item_id: uuid.UUID,
    data: ChecklistTick,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.clearance", PermissionLevel.operate, PermissionScope.team)
    ),
):
    return ClearanceChecklistService(db).set_tick(user, employee_id, item_id, data.ticked)


@employees_router.get("/{employee_id}", response_model=EmployeeResponse)
def get_employee(
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employee_edit", PermissionLevel.view)),
):
    employee = EmployeeService(db).get_employee(user.company_id, employee_id, user)
    return _build_full_employee_response(db, employee, viewer_user=user)


@employees_router.get(
    "/{employee_id}/probation-decisions", response_model=list[ProbationDecisionResponse]
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_probation_history(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.team)
    ),
):
    return EmployeeService(db).probation_history(user.company_id, employee_id, user)


@employees_router.get("/{employee_id}/career-history", response_model=list[CareerEventOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_career_history(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employee_edit", PermissionLevel.view)),
):
    return EmployeeService(db).career_history(user.company_id, employee_id, user)


@employees_router.put("/{employee_id}", response_model=EmployeeResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_employee(
    request: Request,
    employee_id: uuid.UUID,
    data: EmployeeUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.employee_edit", PermissionLevel.operate)),
):
    employee = EmployeeService(db).update_employee(user.company_id, employee_id, data, user)
    return _build_full_employee_response(db, employee, viewer_user=user)


@employees_router.post(
    "/{employee_id}/pan/reveal",
    response_model=EmployeePanRevealResponse,
    status_code=200,
)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def reveal_employee_pan(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.pan", PermissionLevel.operate)),
):
    """Return decrypted PAN for specific employee record.
    Allowed for owner, hr_admin, or employee themselves on their own record.
    super_admin refused. Cross-company 404.
    Rate-limited 5/minute. Audited with the last three characters only.
    Cache-Control: private, no-store.
    """
    response.headers["Cache-Control"] = "private, no-store"
    emp_id, pan, last3 = EmployeeService(db).reveal_pan(user.company_id, employee_id, user)
    return EmployeePanRevealResponse(employee_id=emp_id, tax_id=pan, tax_id_last3=last3)


@employees_router.delete("/{employee_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def deactivate_employee(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employee_edit", PermissionLevel.operate, PermissionScope.company)
    ),
):
    EmployeeService(db).deactivate_employee(user.company_id, employee_id, user)


@employees_router.post(
    "/{employee_id}/toggle-active",
    response_model=EmployeeResponse,
    deprecated=True,
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def toggle_active_employee(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    employee = EmployeeService(db).reactivate_employee(user.company_id, employee_id, actor=user)
    return _build_full_employee_response(db, employee, viewer_user=user)


@employees_router.post("/{employee_id}/resend-invite", response_model=EmployeeCreateResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def resend_invite(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    employee, sent_to = EmployeeService(db).resend_invite(user.company_id, employee_id, actor=user)
    return _to_employee_create_response(employee, sent_to)


# ── Resignation & Full-and-Final (Routes 27-30) ─────────────────


@employees_router.post("/{employee_id}/resignation", response_model=EmployeeResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def submit_resignation(
    request: Request,
    employee_id: uuid.UUID,
    data: ResignationSubmitRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.resignation_submit", PermissionLevel.operate)),
):
    employee = EmployeeService(db).submit_resignation(user.company_id, employee_id, data, user)
    return _to_employee_response(employee, viewer_user=user, privacy=PersonalFieldPrivacy(db, user))


@employees_router.post("/{employee_id}/resignation/withdraw", response_model=EmployeeResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def withdraw_resignation(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.resignation_submit", PermissionLevel.operate)),
):
    employee = EmployeeService(db).withdraw_resignation(user.company_id, employee_id, user)
    return _to_employee_response(employee, viewer_user=user, privacy=PersonalFieldPrivacy(db, user))


@employees_router.put("/{employee_id}/resignation/approve", response_model=EmployeeResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def approve_resignation(
    request: Request,
    employee_id: uuid.UUID,
    data: ResignationApproveRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.resignations", PermissionLevel.operate, PermissionScope.team)
    ),
):
    employee = EmployeeService(db).approve_resignation(user.company_id, employee_id, data, user)
    return _to_employee_response(employee, viewer_user=user, privacy=PersonalFieldPrivacy(db, user))


@employees_router.post("/{employee_id}/terminate", response_model=EmployeeResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def terminate_employee(
    request: Request,
    employee_id: uuid.UUID,
    data: TerminationRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    employee = EmployeeService(db).terminate_employee(user.company_id, employee_id, data, user)
    return _to_employee_response(employee, viewer_user=user, privacy=PersonalFieldPrivacy(db, user))


@employees_router.post(
    "/{employee_id}/probation-decision", response_model=ProbationDecisionResponse
)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def decide_probation(
    request: Request,
    employee_id: uuid.UUID,
    data: ProbationDecisionRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
):
    decision = EmployeeService(db).decide_probation(user.company_id, employee_id, data, user)
    return ProbationDecisionResponse.model_validate(decision)


FnFRouteResponse = (
    FnFSettlementResponse
    | FnFFinanceClearanceResponse
    | FnFITClearanceResponse
    | FnFHRClearanceResponse
)


@employees_router.get("/{employee_id}/fnf", response_model=FnFRouteResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def get_fnf_settlement(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.fnf", PermissionLevel.view, PermissionScope.company)
    ),
):
    return EmployeeService(db).calculate_fnf(user.company_id, employee_id, user)


@employees_router.put("/{employee_id}/fnf/clearance", response_model=FnFRouteResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_fnf_clearance(
    request: Request,
    employee_id: uuid.UUID,
    data: FnFClearanceUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.clearance", PermissionLevel.operate, PermissionScope.team)
    ),
):
    return EmployeeService(db).update_fnf_clearance(user.company_id, employee_id, data, user)


# ---------------------------------------------------------------------------
# Section Routes: addresses, emergency-contacts, skills, education, experience
# ---------------------------------------------------------------------------

SECTION_CREATE_SCHEMAS: dict[str, type[BaseModel]] = {
    "addresses": EmployeeAddressCreate,
    "emergency-contacts": EmployeeEmergencyContactCreate,
    "skills": EmployeeSkillCreate,
    "education": EmployeeEducationCreate,
    "experience": EmployeeExperienceCreate,
}

SECTION_UPDATE_SCHEMAS: dict[str, type[BaseModel]] = {
    "addresses": EmployeeAddressUpdate,
    "emergency-contacts": EmployeeEmergencyContactUpdate,
    "skills": EmployeeSkillUpdate,
    "education": EmployeeEducationUpdate,
    "experience": EmployeeExperienceUpdate,
}

SECTION_RESPONSE_SCHEMAS: dict[str, type[BaseModel]] = {
    "addresses": EmployeeAddressResponse,
    "emergency-contacts": EmployeeEmergencyContactResponse,
    "skills": EmployeeSkillResponse,
    "education": EmployeeEducationResponse,
    "experience": EmployeeExperienceResponse,
}


@employees_router.get("/{employee_id}/{section}")
def list_employee_section_entries(
    employee_id: uuid.UUID,
    section: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.profile_sections", PermissionLevel.view)),
):
    entries = EmployeeSectionService(db).list_entries(user.company_id, employee_id, section, user)
    resp_cls = SECTION_RESPONSE_SCHEMAS.get(section)
    if resp_cls:
        return [resp_cls.model_validate(e).model_dump(mode="json") for e in entries]
    return entries


@employees_router.post("/{employee_id}/{section}", status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
async def create_employee_section_entry(
    request: Request,
    employee_id: uuid.UUID,
    section: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.profile_sections", PermissionLevel.operate)),
):
    schema_cls = SECTION_CREATE_SCHEMAS.get(section)
    if not schema_cls:
        from app.core.exceptions import NotFoundError

        raise NotFoundError(f"Section {section} not found.")

    raw_body = await request.json()
    try:
        validated = schema_cls.model_validate(raw_body)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    entry = EmployeeSectionService(db).create_entry(
        user.company_id, employee_id, section, validated.model_dump(mode="python"), user
    )
    resp_cls = SECTION_RESPONSE_SCHEMAS[section]
    return resp_cls.model_validate(entry).model_dump(mode="json")


@employees_router.put("/{employee_id}/{section}/{entry_id}")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
async def update_employee_section_entry(
    request: Request,
    employee_id: uuid.UUID,
    section: str,
    entry_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.profile_sections", PermissionLevel.operate)),
):
    schema_cls = SECTION_UPDATE_SCHEMAS.get(section)
    if not schema_cls:
        from app.core.exceptions import NotFoundError

        raise NotFoundError(f"Section {section} not found.")

    raw_body = await request.json()
    try:
        validated = schema_cls.model_validate(raw_body)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    # Exclude unset fields so partial updates only change specified keys
    data = validated.model_dump(exclude_unset=True, mode="python")
    entry = EmployeeSectionService(db).update_entry(
        user.company_id, employee_id, section, entry_id, data, user
    )
    resp_cls = SECTION_RESPONSE_SCHEMAS[section]
    return resp_cls.model_validate(entry).model_dump(mode="json")


@employees_router.delete("/{employee_id}/{section}/{entry_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_employee_section_entry(
    request: Request,
    employee_id: uuid.UUID,
    section: str,
    entry_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.profile_sections", PermissionLevel.operate)),
):
    EmployeeSectionService(db).delete_entry(user.company_id, employee_id, section, entry_id, user)
    return None


@employees_router.post("/{employee_id}/education/{entry_id}/verify")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def verify_education_entry(
    request: Request,
    employee_id: uuid.UUID,
    entry_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    entry = EmployeeSectionService(db).set_verification(
        user.company_id, employee_id, "education", entry_id, verified=True, actor=user
    )
    return EmployeeEducationResponse.model_validate(entry).model_dump(mode="json")


@employees_router.post("/{employee_id}/education/{entry_id}/unverify")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def unverify_education_entry(
    request: Request,
    employee_id: uuid.UUID,
    entry_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    entry = EmployeeSectionService(db).set_verification(
        user.company_id, employee_id, "education", entry_id, verified=False, actor=user
    )
    return EmployeeEducationResponse.model_validate(entry).model_dump(mode="json")


@employees_router.post("/{employee_id}/experience/{entry_id}/verify")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def verify_experience_entry(
    request: Request,
    employee_id: uuid.UUID,
    entry_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    entry = EmployeeSectionService(db).set_verification(
        user.company_id, employee_id, "experience", entry_id, verified=True, actor=user
    )
    return EmployeeExperienceResponse.model_validate(entry).model_dump(mode="json")


@employees_router.post("/{employee_id}/experience/{entry_id}/unverify")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def unverify_experience_entry(
    request: Request,
    employee_id: uuid.UUID,
    entry_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    entry = EmployeeSectionService(db).set_verification(
        user.company_id, employee_id, "experience", entry_id, verified=False, actor=user
    )
    return EmployeeExperienceResponse.model_validate(entry).model_dump(mode="json")


# --- Groups (phase 3, package 3.1) ---


@groups_router.get("", response_model=list[GroupListItem])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_groups(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.groups", PermissionLevel.view, PermissionScope.company)
    ),
):
    return GroupService(db).list_groups(user.company_id)


@groups_router.post("", response_model=GroupResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_group(
    request: Request,
    data: GroupWriteRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.groups", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return GroupService(db).create_group(user, data)


@groups_router.post("/preview", response_model=Page[GroupMemberPreview])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def preview_group(
    request: Request,
    data: GroupDefinition,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.groups", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return GroupService(db).preview(user.company_id, data, params)


@groups_router.get("/{group_id}", response_model=GroupResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_group(
    request: Request,
    group_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.groups", PermissionLevel.view, PermissionScope.company)
    ),
):
    return GroupService(db).get_group(user.company_id, group_id)


@groups_router.put("/{group_id}", response_model=GroupResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_group(
    request: Request,
    group_id: uuid.UUID,
    data: GroupWriteRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.groups", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return GroupService(db).update_group(user, group_id, data)


@groups_router.delete("/{group_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_group(
    request: Request,
    group_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.groups", PermissionLevel.configure, PermissionScope.company)
    ),
):
    GroupService(db).delete_group(user, group_id)
    return Response(status_code=204)


@groups_router.get("/{group_id}/members", response_model=Page[GroupMemberPreview])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_group_members(
    request: Request,
    group_id: uuid.UUID,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.groups", PermissionLevel.view, PermissionScope.company)
    ),
):
    return GroupService(db).list_members(user.company_id, group_id, params)


# --- Profile change requests (phase 4, package 4.3) ---


@profile_changes_router.post("", response_model=ProfileChangeOut, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def request_profile_change(
    request: Request,
    data: ProfileChangeCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.profile_changes", PermissionLevel.operate)),
):
    return ProfileChangeService(db).request_change(user, data)


@profile_changes_router.get("", response_model=list[ProfileChangeOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_my_profile_changes(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.profile_changes", PermissionLevel.view)),
):
    return ProfileChangeService(db).list_mine(user)


@profile_changes_router.post("/{request_id}/cancel", response_model=ProfileChangeOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def cancel_profile_change(
    request: Request,
    request_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.profile_changes", PermissionLevel.operate)),
):
    return ProfileChangeService(db).cancel(user, request_id)


# --- Letters (phase 6, package 6.4) ---


@letters_router.get("/types", response_model=list[LetterTypeOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_letter_types(
    request: Request,
    user: User = Depends(require_permission("hr.letters", PermissionLevel.view)),
):
    return LetterService.types()


@letters_router.post("", response_model=LetterOut, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def request_letter(
    request: Request,
    data: LetterRequestCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.letters", PermissionLevel.operate)),
):
    return LetterService(db).request(user, data)


@letters_router.get("", response_model=list[LetterOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_my_letters(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.letters", PermissionLevel.view)),
):
    return LetterService(db).list_mine(user)


@letters_router.post("/{letter_id}/cancel", response_model=LetterOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def cancel_letter(
    request: Request,
    letter_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.letters", PermissionLevel.operate)),
):
    return LetterService(db).cancel(user, letter_id)


@letters_router.get("/{letter_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_letter(
    request: Request,
    letter_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("hr.letters", PermissionLevel.view)),
):
    from app.core.letter_pdf import letter_pdf

    row, company_name = LetterService(db).letter_for_download(user, letter_id)
    content = letter_pdf(company_name, row.subject or "", row.body or "", row.reference_number)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="letter-{row.letter_type}.pdf"'},
    )


@letters_router.get("/requests", response_model=list[LetterOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_letter_requests(
    request: Request,
    status: str | None = Query(None, pattern="^(pending|issued|rejected|cancelled)$"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.letters_issue", PermissionLevel.view, PermissionScope.company)
    ),
):
    return LetterService(db).list_all(user, status)


@letters_router.post("/requests/{letter_id}/issue", response_model=LetterOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def issue_letter(
    request: Request,
    letter_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.letters_issue", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return LetterService(db).issue(user, letter_id)


@letters_router.post("/requests/{letter_id}/reject", response_model=LetterOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reject_letter(
    request: Request,
    letter_id: uuid.UUID,
    data: LetterReject,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.letters_issue", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return LetterService(db).reject(user, letter_id, data.reason)


@letters_router.post("/issue", response_model=LetterOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def issue_letter_directly(
    request: Request,
    data: LetterIssueDirect,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.letters_issue", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return LetterService(db).issue_direct(user, data)


# --- Exit clearance checklist (phase 6, offboarding) ---


@clearance_checklist_router.get("", response_model=list[ChecklistItemOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_clearance_items(
    request: Request,
    department_id: uuid.UUID | None = None,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.clearance_checklist", PermissionLevel.view, PermissionScope.company)
    ),
):
    return ClearanceChecklistService(db).list_items(user.company_id, department_id=department_id)


@clearance_checklist_router.post("", response_model=ChecklistItemOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def add_clearance_item(
    request: Request,
    data: ChecklistItemCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.clearance_checklist", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    return ClearanceChecklistService(db).add_item(user, data)


@clearance_checklist_router.delete("/{item_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def remove_clearance_item(
    request: Request,
    item_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "hr.clearance_checklist", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    ClearanceChecklistService(db).remove_item(user, item_id)
    return Response(status_code=204)


# --- People lists: designations, grades, employment types (work prompt 24) ---


@people_lists_router.get("/{kind}", response_model=list[PeopleListItemOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_people_list(
    request: Request,
    kind: PeopleListKind,
    include_inactive: bool = Query(True),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.people_lists", PermissionLevel.view, PermissionScope.company)
    ),
):
    return PeopleListService(db).items(user.company_id, kind, include_inactive)


@people_lists_router.post("/{kind}", response_model=PeopleListItemOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_people_list_item(
    request: Request,
    kind: PeopleListKind,
    data: PeopleListItemCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.people_lists", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return PeopleListService(db).create(user, kind, data)


@people_lists_router.put("/{kind}/order", response_model=list[PeopleListItemOut])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reorder_people_list(
    request: Request,
    kind: PeopleListKind,
    data: PeopleListOrder,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.people_lists", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return PeopleListService(db).reorder(user, kind, data)


@people_lists_router.patch("/{kind}/{item_id}", response_model=PeopleListItemOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_people_list_item(
    request: Request,
    kind: PeopleListKind,
    item_id: uuid.UUID,
    data: PeopleListItemUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.people_lists", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return PeopleListService(db).update(user, kind, item_id, data)


@people_lists_router.delete("/{kind}/{item_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_people_list_item(
    request: Request,
    kind: PeopleListKind,
    item_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.people_lists", PermissionLevel.configure, PermissionScope.company)
    ),
):
    PeopleListService(db).delete(user, kind, item_id)
    return Response(status_code=204)


# --- Employee fields an owner controls (work prompt 25) ---


def _fields_guard(level: PermissionLevel) -> Any:
    return require_permission("hr.employee_fields", level, PermissionScope.company)


@employee_fields_router.get("", response_model=EmployeeFieldLayout)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_fields(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_fields_guard(PermissionLevel.view)),
):
    return EmployeeFieldService(db).layout(user.company_id)


@employee_fields_router.patch("/standard/{field_key}", response_model=EmployeeFieldOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_standard_field(
    request: Request,
    field_key: str,
    data: StandardFieldUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_fields_guard(PermissionLevel.configure)),
):
    return EmployeeFieldService(db).update_standard(user, field_key, data)


@employee_fields_router.post("/custom", response_model=EmployeeFieldOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_custom_field(
    request: Request,
    data: CustomFieldCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_fields_guard(PermissionLevel.configure)),
):
    return EmployeeFieldService(db).create_custom(user, data)


@employee_fields_router.patch("/custom/{field_id}", response_model=EmployeeFieldOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_custom_field(
    request: Request,
    field_id: uuid.UUID,
    data: CustomFieldUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_fields_guard(PermissionLevel.configure)),
):
    return EmployeeFieldService(db).update_custom(user, field_id, data)


@employee_fields_router.put("/sections", response_model=EmployeeFieldLayout)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def write_field_sections(
    request: Request,
    data: FieldSectionsWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_fields_guard(PermissionLevel.configure)),
):
    return EmployeeFieldService(db).write_sections(user, data)


@employee_fields_router.put("/order", response_model=EmployeeFieldLayout)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def write_field_order(
    request: Request,
    data: FieldOrderWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_fields_guard(PermissionLevel.configure)),
):
    return EmployeeFieldService(db).write_order(user, data)


# -- WP42: My account contacts, verification, privacy & celebrations ----------


@me_contacts_router.get("/contacts", response_model=MeContactsResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_my_contacts(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    return ContactPrivacyService(db).get_me_contacts(user)


@me_contacts_router.post("/contacts/emails", response_model=ContactResponse, status_code=201)
@limiter.limit("5/hour", key_func=get_user_or_ip_key)
def add_my_email(
    request: Request,
    data: ContactCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    contact, _code = ContactPrivacyService(db).add_email(user, data)
    return contact


@me_contacts_router.post("/contacts/emails/{contact_id}/verify", response_model=ContactResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def verify_my_email(
    request: Request,
    contact_id: uuid.UUID,
    data: ContactVerifyRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    return ContactPrivacyService(db).verify_email(user, contact_id, data.code)


@me_contacts_router.post("/contacts/phones", response_model=ContactResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def add_my_phone(
    request: Request,
    data: ContactCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    return ContactPrivacyService(db).add_phone(user, data)


@me_contacts_router.delete("/contacts/{contact_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_my_contact(
    request: Request,
    contact_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    ContactPrivacyService(db).delete_contact(user, contact_id)
    return Response(status_code=204)


@me_contacts_router.put("/privacy", response_model=PrivacyChoicesResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_my_privacy(
    request: Request,
    data: MePrivacyUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    return ContactPrivacyService(db).update_privacy(user, data)


@people_router.get("/celebrations", response_model=list[CelebrationItem])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_celebrations(
    request: Request,
    days: int | None = Query(default=None, ge=1, le=31),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
):
    return ContactPrivacyService(db).celebrations(user, days=days)
