import os
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.core.config import settings
from app.core.dependencies import get_tenant_db, require_permission
from app.core.exceptions import NotFoundError, ValidationError
from app.core.jobs import authorize_export_job
from app.core.pagination import Page, PageParams, page_params
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.upload_validation import MAX_FILE_UPLOAD_BYTES, read_upload_file_capped
from app.modules.hr.models import Department, Employee
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.platform.service import AuditService
from app.modules.time_leave.models import (
    Attendance,
    AttendanceStatus,
    EmployeeShift,
    Holiday,
    Leave,
    LeaveStatus,
    LeaveType,
    Shift,
)
from app.modules.time_leave.schemas import (
    AssignedShiftDetailResponse,
    AttendanceExportRequest,
    AttendancePenaltyOut,
    AttendancePolicyOut,
    AttendancePolicyWrite,
    AttendancePunchResponse,
    AttendanceRegularizationApprove,
    AttendanceRegularizationCreate,
    AttendanceRegularizationResponse,
    AttendanceRegularizeRequest,
    AttendanceReportDay,
    AttendanceReportResponse,
    AttendanceResponse,
    CalendarResponse,
    CheckInRequest,
    EmployeeShiftResponse,
    HolidayCopyYearRequest,
    HolidayCopyYearResponse,
    HolidayCreateRequest,
    HolidayImportRegionalRequest,
    HolidayImportResponse,
    HolidayResponse,
    HolidayUpdateRequest,
    JobQueuedResponse,
    LeaveApplyRequest,
    LeaveBalanceResponse,
    LeaveDecisionRequest,
    LeaveResponse,
    LeaveSeedRequest,
    LeaveTypeCreateRequest,
    LeaveTypeResponse,
    LeaveTypeUpdateRequest,
    LeaveYearChangePreview,
    LeaveYearChangeRequest,
    MyOptionalHolidaysResponse,
    OptionalHolidayClaimResponse,
    OptionalHolidayTakeRequest,
    RosterChangeCreate,
    RosterChangeResponse,
    RosterDecisionRequest,
    RosterPublishRequest,
    RosterPublishResult,
    RosterResponse,
    RotationAssignmentCreate,
    RotationAssignmentResponse,
    SettleMonthRequest,
    SettleMonthResult,
    ShiftAssignmentUpdateRequest,
    ShiftAssignRequest,
    ShiftCreateRequest,
    ShiftDepartmentAssignRequest,
    ShiftDepartmentAssignResult,
    ShiftOverrideResponse,
    ShiftOverrideWrite,
    ShiftResponse,
    ShiftRotationResponse,
    ShiftRotationWrite,
    ShiftUpdateRequest,
    WorkCalendarOut,
    WorkCalendarWrite,
)
from app.modules.time_leave.service import (
    AttendancePolicyService,
    AttendanceReportService,
    AttendanceService,
    HolidayService,
    LeaveService,
    LeaveTypeService,
    LeaveYearService,
    ShiftRosterService,
    ShiftRotationService,
    ShiftService,
    WorkCalendarService,
)
from app.workers.celery_app import celery_app

attendance_router = APIRouter(prefix="/attendance", tags=["Attendance"])
shifts_router = APIRouter(prefix="/shifts", tags=["Shifts"])
holidays_router = APIRouter(prefix="/holidays", tags=["Holidays"])
leave_types_router = APIRouter(prefix="/leave-types", tags=["Leave Types"])
leaves_router = APIRouter(prefix="/leaves", tags=["Leaves"])
attendance_policies_router = APIRouter(prefix="/attendance-policies", tags=["Policies"])
work_calendars_router = APIRouter(prefix="/work-calendars", tags=["Policies"])
leave_year_router = APIRouter(prefix="/leave-year", tags=["Policies"])


def get_regularizations_upload_dir() -> str:
    return os.path.join(os.getcwd(), "uploads", "regularizations")


def _to_attendance_response(record: Attendance, db: Session | None = None) -> AttendanceResponse:
    res = AttendanceResponse.model_validate(record)
    if db is not None:
        if record.employee_id:
            emp = db.query(Employee).filter(Employee.id == record.employee_id).first()
            if emp:
                name_parts = [emp.first_name]
                if emp.last_name:
                    name_parts.append(emp.last_name)
                res.employee_name = " ".join(name_parts)
                res.employee_code = emp.employee_code
                if emp.department_id:
                    dept = db.query(Department).filter(Department.id == emp.department_id).first()
                    if dept:
                        res.department_name = dept.name

        # Include latest regularization if pending or recently regularized
        from app.modules.time_leave.repository import AttendanceRepository

        latest_reg = AttendanceRepository(db).get_latest_regularization_for_attendance(
            record.id, record.company_id
        )
        if latest_reg:
            res.active_regularization = AttendanceRegularizationResponse.model_validate(latest_reg)

        punches = AttendanceRepository(db).list_punches_for_attendance(record.company_id, record.id)
        res.punches = [AttendancePunchResponse.model_validate(p) for p in punches]

        punches = AttendanceRepository(db).list_punches_for_attendance(record.company_id, record.id)
        res.punches = [AttendancePunchResponse.model_validate(p) for p in punches]

    return res


def _to_shift_response(shift: Shift) -> ShiftResponse:
    return ShiftResponse.model_validate(shift)


def _to_employee_shift_response(assignment: EmployeeShift) -> EmployeeShiftResponse:
    return EmployeeShiftResponse.model_validate(assignment)


@attendance_router.post("/check-in", response_model=AttendanceResponse, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def check_in(
    request: Request,
    body: CheckInRequest | None = None,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.attendance", PermissionLevel.operate)),
):
    record = AttendanceService(db).check_in(user.company_id, user, body)
    return _to_attendance_response(record, db)


@attendance_router.post("/check-out", response_model=AttendanceResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def check_out(
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.attendance", PermissionLevel.operate)),
):
    record = AttendanceService(db).check_out(user.company_id, user)
    return _to_attendance_response(record, db)


@attendance_router.post("/export", response_model=JobQueuedResponse, status_code=202)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def export_attendance(
    request: Request,
    data: AttendanceExportRequest,
    db=Depends(get_tenant_db),
    _user: User = Depends(
        require_permission(
            "time_leave.attendance_export", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    job_id = AttendanceService(db).queue_export(_user.company_id, data, user_id=_user.id)
    return JobQueuedResponse(job_id=job_id)


@attendance_router.get("/export/{job_id}/download")
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def download_attendance_export(
    job_id: str,
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.attendance_export", PermissionLevel.view, PermissionScope.company
        )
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

    file_name = f"attendance_{datetime.now(UTC).strftime('%Y-%m-%d')}.csv"

    AuditService(db).record(
        company_id=user.company_id,
        actor=user,
        action="ATTENDANCE_EXPORT_DOWNLOADED",
        entity_type="attendance",
        entity_id=None,
        details={"job_id": job_id},
    )
    db.commit()

    return FileResponse(
        path=str(resolved_path),
        filename=file_name,
        media_type="text/csv",
        headers={"Cache-Control": "no-store"},
    )


_REPORT_VIEW = require_permission(
    "time_leave.attendance", PermissionLevel.view, PermissionScope.team
)


def _report_filters(
    department_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    shift_id: uuid.UUID | None = None,
    employment_type: str | None = Query(None, max_length=40),
    manager_id: uuid.UUID | None = None,
) -> dict:
    return {
        "department_id": department_id,
        "location_id": location_id,
        "shift_id": shift_id,
        "employment_type": employment_type,
        "manager_id": manager_id,
    }


@attendance_router.get("/report", response_model=AttendanceReportResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def attendance_report(
    request: Request,
    year: int = Query(...),
    month: int = Query(...),
    page: int = Query(1),
    limit: int = Query(50),
    filters: dict = Depends(_report_filters),
    db=Depends(get_tenant_db),
    user: User = Depends(_REPORT_VIEW),
):
    """O42-O44: every employee down, the month across; totals from the pay run's resolver.
    HR sees the company, a manager their team."""
    return AttendanceReportService(db).report(
        user.company_id, user, year, month, filters, page, limit
    )


@attendance_router.get("/report/day", response_model=AttendanceReportDay)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def attendance_report_day(
    request: Request,
    employee_id: uuid.UUID,
    on: date = Query(..., alias="date"),
    db=Depends(get_tenant_db),
    user: User = Depends(_REPORT_VIEW),
):
    """O45: one person's day behind a report cell."""
    return AttendanceReportService(db).day(user.company_id, user, employee_id, on)


@attendance_router.get("/report/export")
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def export_attendance_report(
    request: Request,
    year: int = Query(...),
    month: int = Query(...),
    layout: str = Query("grid", pattern="^(grid|breakdown)$"),
    filters: dict = Depends(_report_filters),
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.attendance_export", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    """O46: the report as on screen (grid) or one line per person and day (breakdown)."""
    body = AttendanceReportService(db).export_csv(
        user.company_id, user, year, month, filters, layout
    )
    return Response(
        content=body,
        media_type="text/csv",
        headers={
            "Content-Disposition": (
                f'attachment; filename="attendance-{year}-{month:02d}-{layout}.csv"'
            ),
            "Cache-Control": "no-store",
        },
    )


@attendance_router.get("/calendar", response_model=CalendarResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_attendance_calendar(
    request: Request,
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2000, le=2100),
    employee_id: uuid.UUID | None = None,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.attendance", PermissionLevel.view)),
):
    """Normalized month-grid matrix of attendance, holidays, and leaves."""
    return AttendanceService(db).get_calendar(
        user.company_id,
        user,
        employee_id=employee_id,
        month=month,
        year=year,
    )


@attendance_router.get("", response_model=Page[AttendanceResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_attendance(
    request: Request,
    employee_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    status: AttendanceStatus | None = None,
    department_id: uuid.UUID | None = None,
    params: PageParams = Depends(page_params),
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.attendance", PermissionLevel.view)),
):
    target_company_id = user.company_id
    items, total, pages = AttendanceService(db).list_attendance(
        target_company_id,
        user,
        employee_id=employee_id,
        date_from=date_from,
        date_to=date_to,
        status=status,
        department_id=department_id,
        page_params=params,
    )
    return Page(
        items=[_to_attendance_response(r, db) for r in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@attendance_router.get("/{attendance_id}", response_model=AttendanceResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_attendance(
    attendance_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.attendance", PermissionLevel.view)),
):
    record = AttendanceService(db).get_attendance(user.company_id, attendance_id, user)
    return _to_attendance_response(record, db)


@attendance_router.put("/{attendance_id}", response_model=AttendanceResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def regularize_attendance(
    request: Request,
    attendance_id: uuid.UUID,
    data: AttendanceRegularizeRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.attendance", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    record = AttendanceService(db).regularize(user.company_id, attendance_id, data, user)
    return _to_attendance_response(record, db)


@attendance_router.get(
    "/{attendance_id}/regularization", response_model=AttendanceRegularizationResponse | None
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_attendance_regularization(
    request: Request,
    attendance_id: uuid.UUID,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.regularization", PermissionLevel.view)),
):
    return AttendanceService(db).get_regularization_for_attendance(
        user.company_id, attendance_id, user
    )


_FORM_ALIASES = {"check_in": "requested_check_in", "check_out": "requested_check_out"}


@attendance_router.post(
    "/{attendance_id}/regularize",
    response_model=AttendanceRegularizationResponse,
    status_code=201,
)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
async def request_regularization(
    attendance_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.regularization", PermissionLevel.operate)),
):
    """JSON body, or multipart form with an optional `attachment` file (pdf, png, jpg, jpeg).
    The file is checked and stored under a server-made name; the client never sets a link."""
    attachment: tuple[str, bytes] | None = None
    if "multipart/form-data" in request.headers.get("content-type", ""):
        form = await request.form()
        fields: dict[str, object] = {}
        for key, value in form.multi_items():
            if key == "attachment":
                if isinstance(value, UploadFile) and value.filename:
                    content = await read_upload_file_capped(
                        value, max_bytes=MAX_FILE_UPLOAD_BYTES, request=request
                    )
                    attachment = (value.filename, content)
                continue
            fields[_FORM_ALIASES.get(key, key)] = value
        payload: object = fields
    else:
        try:
            payload = await request.json()
        except ValueError as exc:
            raise ValidationError("The request body is not valid JSON.") from exc
    try:
        data = AttendanceRegularizationCreate.model_validate(payload)
    except PydanticValidationError as exc:
        raise ValidationError(
            "The request body failed validation.",
            details={
                "errors": jsonable_encoder(exc.errors(include_url=False, include_context=False))
            },
        ) from exc
    return AttendanceService(db).request_regularization(
        user.company_id,
        attendance_id,
        data,
        user,
        attachment=attachment,
        upload_dir=get_regularizations_upload_dir(),
    )


@attendance_router.get("/regularizations/attachments/{filename}")
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def download_regularization_attachment(
    request: Request,
    filename: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.regularization", PermissionLevel.view)),
):
    """The only way to read an attachment: requester, their approvers and HR-level users."""
    path = AttendanceService(db).resolve_regularization_attachment(
        user.company_id, filename, user, get_regularizations_upload_dir()
    )
    return FileResponse(path)


@attendance_router.put(
    "/regularizations/{regularization_id}/approve", response_model=AttendanceRegularizationResponse
)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def approve_regularization(
    request: Request,
    regularization_id: uuid.UUID,
    data: AttendanceRegularizationApprove,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.regularization", PermissionLevel.operate)),
):
    record = AttendanceService(db).approve_regularization(
        user.company_id, regularization_id, data, user
    )
    return record


@attendance_router.delete("/{attendance_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_attendance(
    request: Request,
    attendance_id: uuid.UUID,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.attendance", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    AttendanceService(db).delete_attendance(user.company_id, attendance_id, user)


# ── WP37: rotations, assignments, day overrides and the roster ─────────────────────
# Registered before /shifts/{shift_id} so the fixed paths win.

_SHIFTS_CONFIGURE = require_permission(
    "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
)


@shifts_router.get("/rotations", response_model=list[ShiftRotationResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_shift_rotations(
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.shifts", PermissionLevel.view)),
):
    return ShiftRotationService(db).list_rotations(user.company_id)


@shifts_router.post("/rotations", response_model=ShiftRotationResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_shift_rotation(
    request: Request,
    data: ShiftRotationWrite,
    db=Depends(get_tenant_db),
    user: User = Depends(_SHIFTS_CONFIGURE),
):
    return ShiftRotationService(db).create_rotation(user.company_id, data, actor=user)


@shifts_router.put("/rotations/{rotation_id}", response_model=ShiftRotationResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_shift_rotation(
    rotation_id: uuid.UUID,
    request: Request,
    data: ShiftRotationWrite,
    db=Depends(get_tenant_db),
    user: User = Depends(_SHIFTS_CONFIGURE),
):
    return ShiftRotationService(db).update_rotation(user.company_id, rotation_id, data, user)


@shifts_router.delete("/rotations/{rotation_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_shift_rotation(
    rotation_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(_SHIFTS_CONFIGURE),
):
    ShiftRotationService(db).delete_rotation(user.company_id, rotation_id, user)


@shifts_router.get("/rotation-assignments", response_model=list[RotationAssignmentResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_rotation_assignments(
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.shifts", PermissionLevel.view)),
):
    return ShiftRotationService(db).list_assignments(user.company_id)


@shifts_router.post(
    "/rotation-assignments", response_model=RotationAssignmentResponse, status_code=201
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_rotation_assignment(
    request: Request,
    data: RotationAssignmentCreate,
    db=Depends(get_tenant_db),
    user: User = Depends(_SHIFTS_CONFIGURE),
):
    return ShiftRotationService(db).assign(user.company_id, data, actor=user)


@shifts_router.delete("/rotation-assignments/{assignment_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_rotation_assignment(
    assignment_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(_SHIFTS_CONFIGURE),
):
    ShiftRotationService(db).unassign(user.company_id, assignment_id, user)


@shifts_router.put("/overrides", response_model=ShiftOverrideResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def set_shift_override(
    request: Request,
    data: ShiftOverrideWrite,
    db=Depends(get_tenant_db),
    user: User = Depends(_SHIFTS_CONFIGURE),
):
    return ShiftRotationService(db).set_override(user.company_id, data, actor=user)


@shifts_router.delete("/overrides/{override_id}", status_code=204)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def delete_shift_override(
    override_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(_SHIFTS_CONFIGURE),
):
    ShiftRotationService(db).remove_override(user.company_id, override_id, user)


@shifts_router.get("/roster", response_model=RosterResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_shift_roster(
    request: Request,
    start: date = Query(..., alias="from"),
    end: date = Query(..., alias="to"),
    department_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    shift_id: uuid.UUID | None = None,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.shifts", PermissionLevel.view)),
):
    """Package 22 (O35): the one roster the list, timeline, calendar and roster-grid views
    all read, with drafts, pending swaps and the coverage warnings (O39)."""
    return ShiftRosterService(db).roster(
        user.company_id, user, start, end, department_id, location_id, shift_id
    )


@shifts_router.get("/roster/export")
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def export_shift_roster(
    request: Request,
    mode: str = Query(..., pattern="^(list|timeline|calendar|roster)$"),
    start: date = Query(..., alias="from"),
    end: date = Query(..., alias="to"),
    department_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    shift_id: uuid.UUID | None = None,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.shifts", PermissionLevel.view)),
):
    """O41: the list as data, the calendar and roster as a sheet to pin up (CSV)."""
    body = ShiftRosterService(db).export_csv(
        user.company_id, user, mode, start, end, department_id, location_id, shift_id
    )
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="roster-{mode}-{start}.csv"'},
    )


_ROSTER_CHANGE = require_permission(
    "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.team
)


@shifts_router.post("/roster/changes", response_model=list[RosterChangeResponse], status_code=201)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def create_roster_change(
    request: Request,
    data: RosterChangeCreate,
    db=Depends(get_tenant_db),
    user: User = Depends(_ROSTER_CHANGE),
):
    """O38: drag to assign or drag to swap on the roster grid."""
    return ShiftRosterService(db).create_change(user.company_id, user, data)


@shifts_router.post("/roster/publish", response_model=RosterPublishResult)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def publish_roster(
    request: Request,
    data: RosterPublishRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(_ROSTER_CHANGE),
):
    return ShiftRosterService(db).publish(user.company_id, user, data.start, data.end)


@shifts_router.delete("/roster/changes/{change_id}", status_code=204)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def discard_roster_change(
    change_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(_ROSTER_CHANGE),
):
    ShiftRosterService(db).discard(user.company_id, user, change_id)


@shifts_router.post("/roster/changes/{change_id}/decide", response_model=list[RosterChangeResponse])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def decide_roster_change(
    change_id: uuid.UUID,
    request: Request,
    data: RosterDecisionRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.shift_assignments", PermissionLevel.view, PermissionScope.team
        )
    ),
):
    """A pending swap. Guarded at view: the service decides who the approver is from the
    company's ``shift.swap_approval`` setting."""
    return ShiftRosterService(db).decide(user.company_id, user, change_id, data.approve, data.note)


@shifts_router.get("", response_model=Page[ShiftResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_shifts(
    request: Request,
    params: PageParams = Depends(page_params),
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.shifts", PermissionLevel.view)),
):
    service = ShiftService(db)
    items, total, pages = service.list_shifts(user.company_id, params)
    responses = [_to_shift_response(s) for s in items]
    if not service.can_see_shift_pay(user):
        for r in responses:
            r.night_allowance = None
            r.shift_allowance = None
    return Page(
        items=responses,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@shifts_router.post("", response_model=ShiftResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_shift(
    request: Request,
    data: ShiftCreateRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.shifts", PermissionLevel.configure, PermissionScope.company)
    ),
):
    shift = ShiftService(db).create_shift(user.company_id, data, actor=user)
    return _to_shift_response(shift)


@shifts_router.put("/assignments/{assignment_id}", response_model=EmployeeShiftResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_shift_assignment(
    assignment_id: uuid.UUID,
    request: Request,
    data: ShiftAssignmentUpdateRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    assignment = ShiftService(db).update_assignment(
        user.company_id, assignment_id, data, actor=user
    )
    return _to_employee_shift_response(assignment)


@shifts_router.put("/{shift_id}", response_model=ShiftResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_shift(
    shift_id: uuid.UUID,
    request: Request,
    data: ShiftUpdateRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.shifts", PermissionLevel.configure, PermissionScope.company)
    ),
):
    shift = ShiftService(db).update_shift(user.company_id, shift_id, data, actor=user)
    return _to_shift_response(shift)


@shifts_router.delete("/{shift_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_shift(
    shift_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.shifts", PermissionLevel.configure, PermissionScope.company)
    ),
):
    ShiftService(db).delete_shift(user.company_id, shift_id, actor=user)


@shifts_router.post("/{shift_id}/assign-department", response_model=ShiftDepartmentAssignResult)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def assign_shift_to_department(
    shift_id: uuid.UUID,
    request: Request,
    data: ShiftDepartmentAssignRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    return ShiftService(db).assign_department(user.company_id, shift_id, data, user)


@shifts_router.post("/{shift_id}/assign", response_model=EmployeeShiftResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def assign_shift(
    shift_id: uuid.UUID,
    request: Request,
    data: ShiftAssignRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    assignment = ShiftService(db).assign_shift(user.company_id, shift_id, data, actor=user)
    return _to_employee_shift_response(assignment)


@shifts_router.get("/assigned/{employee_id}", response_model=AssignedShiftDetailResponse | None)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_assigned_shift(
    employee_id: uuid.UUID,
    request: Request,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.shift_assignments", PermissionLevel.view)),
):
    result = ShiftService(db).get_assigned_shift(user.company_id, employee_id, actor=user)
    if not result:
        return None
    emp_shift, shift = result
    return AssignedShiftDetailResponse(
        assignment_id=emp_shift.id,
        shift=_to_shift_response(shift),
        effective_from=emp_shift.effective_from,
        effective_to=emp_shift.effective_to,
    )


# --- Holidays (routes 55-57) ------------------------------------------------


def _to_holiday_response(holiday: Holiday) -> HolidayResponse:
    return HolidayResponse.model_validate(holiday)


@holidays_router.get("", response_model=list[HolidayResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_holidays(
    request: Request,
    year: int | None = Query(default=None, ge=2000, le=2100),
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.holidays", PermissionLevel.view)),
):
    holidays = HolidayService(db).list_holidays(user.company_id, year)
    return [_to_holiday_response(h) for h in holidays]


@holidays_router.post("", response_model=HolidayResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_holiday(
    request: Request,
    data: HolidayCreateRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    holiday = HolidayService(db).create_holiday(user.company_id, data, user)
    return _to_holiday_response(holiday)


@holidays_router.delete("/{holiday_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_holiday(
    request: Request,
    holiday_id: uuid.UUID,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    HolidayService(db).delete_holiday(user.company_id, holiday_id, user)


# ── WP38: edit, copy a year, optional holidays ──────────────────────────────────────

_HOLIDAYS_CONFIGURE = require_permission(
    "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
)


@holidays_router.put("/{holiday_id}", response_model=HolidayResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_holiday(
    request: Request,
    holiday_id: uuid.UUID,
    data: HolidayUpdateRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(_HOLIDAYS_CONFIGURE),
):
    holiday = HolidayService(db).update_holiday(user.company_id, holiday_id, data, user)
    return _to_holiday_response(holiday)


@holidays_router.post("/copy-year", response_model=HolidayCopyYearResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def copy_holiday_year(
    request: Request,
    data: HolidayCopyYearRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(_HOLIDAYS_CONFIGURE),
):
    copied, skipped = HolidayService(db).copy_year(
        user.company_id, data.from_year, data.to_year, user
    )
    return {"copied": copied, "skipped": skipped}


@holidays_router.get("/optional", response_model=MyOptionalHolidaysResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def my_optional_holidays(
    request: Request,
    year: int | None = Query(default=None, ge=2000, le=2100),
    employee_id: uuid.UUID | None = None,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.holidays", PermissionLevel.view)),
):
    return HolidayService(db).my_optional(user.company_id, user, year, employee_id)


@holidays_router.post("/{holiday_id}/take", status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def take_optional_holiday(
    request: Request,
    holiday_id: uuid.UUID,
    data: OptionalHolidayTakeRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.holidays", PermissionLevel.view)),
):
    claim = HolidayService(db).take_optional(user.company_id, holiday_id, user, data.employee_id)
    return {"id": claim.id, "holiday_id": claim.holiday_id, "employee_id": claim.employee_id}


@holidays_router.get("/optional/claims", response_model=list[OptionalHolidayClaimResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_optional_holiday_claims(
    request: Request,
    year: int = Query(ge=2000, le=2100),
    db=Depends(get_tenant_db),
    user: User = Depends(_HOLIDAYS_CONFIGURE),
):
    return HolidayService(db).list_claims(user.company_id, year)


@holidays_router.delete("/optional/claims/{claim_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def cancel_optional_holiday(
    request: Request,
    claim_id: uuid.UUID,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.holidays", PermissionLevel.view)),
):
    HolidayService(db).cancel_optional(user.company_id, claim_id, user)


@holidays_router.get("/regions")
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_supported_holiday_regions(
    request: Request,
    user: User = Depends(require_permission("time_leave.holidays", PermissionLevel.view)),
) -> dict:
    """Returns all supported countries and regional states/territories
    for statutory holiday import.
    """
    return HolidayService.supported_regions()


@holidays_router.get("/regional-preview")
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def preview_regional_holidays(
    request: Request,
    country: str = "IN",
    state: str = "Gujarat",
    year: int = Query(default=2026, ge=2000, le=2100),
    user: User = Depends(require_permission("time_leave.holidays", PermissionLevel.view)),
) -> list[dict]:
    """Preview of the statutory public holiday list for a country, state and
    year, to look at before importing. The lists come from the project's own
    constants and are not independently verified: HR must confirm them against
    the official notification.
    """
    return HolidayService.preview_regional_holidays(country, state, year)


@holidays_router.post(
    "/import-regional",
    response_model=HolidayImportResponse,
    description=(
        "Owner and HR admin only. Imports the statutory holidays of a country, state and "
        "year as company-wide holidays and skips dates that already exist. The lists come "
        "from the project's own constants and are not independently verified: HR must "
        "confirm them against the official notification before relying on them."
    ),
)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def import_regional_holidays(
    request: Request,
    data: HolidayImportRegionalRequest | None = None,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    req_data = data or HolidayImportRegionalRequest()
    imported_count, all_holidays = HolidayService(db).import_regional_holidays(
        company_id=user.company_id,
        actor=user,
        country=req_data.country,
        state=req_data.state,
        year=req_data.year,
    )
    country_name = req_data.country.upper()
    return HolidayImportResponse(
        message=(
            f"Successfully imported {imported_count} statutory holidays for "
            f"{req_data.state} ({country_name}, {req_data.year})."
        ),
        imported_count=imported_count,
        total_holidays=len(all_holidays),
        holidays=[_to_holiday_response(h) for h in all_holidays],
    )


# --- Leave types (routes 58-60) ---------------------------------------------


def _to_leave_type_response(leave_type: LeaveType) -> LeaveTypeResponse:
    return LeaveTypeResponse.model_validate(leave_type)


@leave_types_router.get("", response_model=list[LeaveTypeResponse])
def list_leave_types(
    include_inactive: bool = False,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.leave_types", PermissionLevel.view)),
):
    leave_types = LeaveTypeService(db).list_leave_types(user.company_id, user, include_inactive)
    return [_to_leave_type_response(lt) for lt in leave_types]


@leave_types_router.post("", response_model=LeaveTypeResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_leave_type(
    request: Request,
    data: LeaveTypeCreateRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.leave_types", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    leave_type = LeaveTypeService(db).create_leave_type(user.company_id, data, user)
    return _to_leave_type_response(leave_type)


@leave_types_router.put("/{leave_type_id}", response_model=LeaveTypeResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_leave_type(
    request: Request,
    leave_type_id: uuid.UUID,
    data: LeaveTypeUpdateRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.leave_types", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    leave_type = LeaveTypeService(db).update_leave_type(user.company_id, leave_type_id, data, user)
    return _to_leave_type_response(leave_type)


# --- Leaves (routes 61-66) --------------------------------------------------


def _to_leave_response(leave: Leave) -> LeaveResponse:
    return LeaveResponse.model_validate(leave)


@leaves_router.get("", response_model=Page[LeaveResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_leaves(
    request: Request,
    employee_id: uuid.UUID | None = None,
    status: LeaveStatus | None = None,
    leave_type_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    params: PageParams = Depends(page_params),
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.leaves", PermissionLevel.view)),
):
    items, total, pages = LeaveService(db).list_leaves(
        user.company_id,
        user,
        employee_id=employee_id,
        status=status,
        leave_type_id=leave_type_id,
        date_from=date_from,
        date_to=date_to,
        page_params=params,
    )
    return Page(
        items=[_to_leave_response(leave) for leave in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@leaves_router.post("", response_model=LeaveResponse, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def apply_leave(
    request: Request,
    data: LeaveApplyRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.leaves", PermissionLevel.operate)),
):
    leave = LeaveService(db).apply_leave(user.company_id, data, user)
    return _to_leave_response(leave)


@leaves_router.get("/balance/{employee_id}", response_model=list[LeaveBalanceResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_leave_balance(
    request: Request,
    employee_id: uuid.UUID,
    year: int | None = Query(default=None, ge=2000, le=2100),
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.leave_balances", PermissionLevel.view)),
):
    balances = LeaveService(db).get_balance(user.company_id, employee_id, year, user)
    return [
        LeaveBalanceResponse(
            leave_type_id=b.leave_type_id,
            leave_type_name=name,
            year=b.year,
            opening_balance=b.opening_balance,
            allocated=b.allocated,
            used=b.used,
            encashed=b.encashed,
            available=b.opening_balance + b.allocated - b.used - b.encashed,
        )
        for b, name in balances
    ]


@leaves_router.get("/{leave_id}", response_model=LeaveResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_leave(
    request: Request,
    leave_id: uuid.UUID,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.leaves", PermissionLevel.view)),
):
    leave = LeaveService(db).get_leave(user.company_id, leave_id, user)
    return _to_leave_response(leave)


@leaves_router.put("/{leave_id}", response_model=LeaveResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def decide_leave(
    request: Request,
    leave_id: uuid.UUID,
    data: LeaveDecisionRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.leaves", PermissionLevel.operate)),
):
    """Who may decide is the service's approval authority (reporting chain, HR admin,
    owner); anyone else gets the same refusal."""
    leave = LeaveService(db).decide_leave(user.company_id, leave_id, data, user)
    return _to_leave_response(leave)


@leaves_router.delete("/{leave_id}", response_model=LeaveResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def cancel_leave(
    request: Request,
    leave_id: uuid.UUID,
    db=Depends(get_tenant_db),
    user: User = Depends(require_permission("time_leave.leaves", PermissionLevel.operate)),
):
    return _to_leave_response(LeaveService(db).cancel_leave(user.company_id, leave_id, user))


@leaves_router.post("/balances/seed", response_model=list[LeaveBalanceResponse])
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def seed_leave_balances(
    request: Request,
    data: LeaveSeedRequest,
    db=Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "time_leave.leave_balances", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    """HR only. Seeds leave balance rows for every active leave type for the given
    employee and year (default: the current leave year). Safe to call multiple
    times — skips types already allocated.
    """
    results = LeaveService(db).allocate_balances_for_employee(
        user.company_id, data.employee_id, data.year, user
    )
    return [
        LeaveBalanceResponse(
            leave_type_id=b.leave_type_id,
            leave_type_name=name,
            year=b.year,
            opening_balance=b.opening_balance,
            allocated=b.allocated,
            used=b.used,
            encashed=b.encashed,
            available=b.opening_balance + b.allocated - b.used - b.encashed,
        )
        for b, name in results
    ]


# --- Attendance policies (phase 7, package 7.1; Spec 10.2i) ---

_COMPANY = PermissionScope.company


@attendance_policies_router.get("", response_model=list[AttendancePolicyOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_attendance_policies(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.attendance_policies", PermissionLevel.view, _COMPANY)
    ),
):
    return AttendancePolicyService(db).list_policies(user.company_id)


@attendance_policies_router.post("", response_model=AttendancePolicyOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_attendance_policy(
    request: Request,
    data: AttendancePolicyWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.attendance_policies", PermissionLevel.configure, _COMPANY)
    ),
):
    return AttendancePolicyService(db).create(user, data)


@attendance_policies_router.put("/{policy_id}", response_model=AttendancePolicyOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_attendance_policy(
    request: Request,
    policy_id: uuid.UUID,
    data: AttendancePolicyWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.attendance_policies", PermissionLevel.configure, _COMPANY)
    ),
):
    return AttendancePolicyService(db).update(user, policy_id, data)


@attendance_policies_router.delete("/{policy_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_attendance_policy(
    request: Request,
    policy_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.attendance_policies", PermissionLevel.configure, _COMPANY)
    ),
):
    from fastapi import Response

    AttendancePolicyService(db).delete(user, policy_id)
    return Response(status_code=204)


@attendance_policies_router.post("/settle", response_model=SettleMonthResult)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def settle_attendance_month(
    request: Request,
    data: SettleMonthRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.attendance_policies", PermissionLevel.operate, _COMPANY)
    ),
):
    return AttendancePolicyService(db).settle(user, data.year, data.month)


@attendance_policies_router.get("/penalties", response_model=list[AttendancePenaltyOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_attendance_penalties(
    request: Request,
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
    employee_id: uuid.UUID | None = Query(None),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.attendance_policies", PermissionLevel.view, _COMPANY)
    ),
):
    return AttendancePolicyService(db).penalties(user.company_id, year, month, employee_id)


# --- Work calendars (phase 7, package 7.2) ---


@work_calendars_router.get("", response_model=list[WorkCalendarOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_work_calendars(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.work_calendars", PermissionLevel.view, _COMPANY)
    ),
):
    return WorkCalendarService(db).list_calendars(user.company_id)


@work_calendars_router.post("", response_model=WorkCalendarOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_work_calendar(
    request: Request,
    data: WorkCalendarWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.work_calendars", PermissionLevel.configure, _COMPANY)
    ),
):
    return WorkCalendarService(db).create(user, data)


@work_calendars_router.put("/{calendar_id}", response_model=WorkCalendarOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_work_calendar(
    request: Request,
    calendar_id: uuid.UUID,
    data: WorkCalendarWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.work_calendars", PermissionLevel.configure, _COMPANY)
    ),
):
    return WorkCalendarService(db).update(user, calendar_id, data)


@work_calendars_router.delete("/{calendar_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_work_calendar(
    request: Request,
    calendar_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.work_calendars", PermissionLevel.configure, _COMPANY)
    ),
):
    from fastapi import Response

    WorkCalendarService(db).delete(user, calendar_id)
    return Response(status_code=204)


# --- Changing the leave year (phase 7, package 7.3) ---


@leave_year_router.get("/change-preview", response_model=LeaveYearChangePreview)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def preview_leave_year_change(
    request: Request,
    start_month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.leave_types", PermissionLevel.configure, _COMPANY)
    ),
):
    return LeaveYearService(db).preview(user.company_id, start_month)


@leave_year_router.post("/change", response_model=LeaveYearChangePreview)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def change_leave_year(
    request: Request,
    data: LeaveYearChangeRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("time_leave.leave_types", PermissionLevel.configure, _COMPANY)
    ),
):
    return LeaveYearService(db).change(user, data.start_month)
