import logging
import os
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.email_templates import leave_decision_email
from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.locale import company_date_formatter, company_name_formatter
from app.core.pagination import PageParams
from app.core.regions import COUNTRY_REGIONS_MAP
from app.core.roles import HR_LEVEL_ROLES
from app.core.time import utcnow
from app.core.timezone import company_timezone, local_date
from app.core.upload_validation import validate_document_upload
from app.modules.hr.models import Employee, ResignationStatus
from app.modules.hr.repository import DepartmentRepository, EmployeeRepository
from app.modules.identity.models import LeaveYearType, User, UserRole
from app.modules.identity.service import CompanySettingsReader, CompanySettingsView
from app.modules.platform.service import (
    AuditService,
    DashboardService,
    NotificationService,
    jsonable,
)
from app.modules.time_leave.geofence import verify_employee_geofence
from app.modules.time_leave.models import (
    Attendance,
    AttendancePenalty,
    AttendancePolicy,
    AttendancePunch,
    AttendanceRegularizationRequest,
    AttendanceSettlement,
    AttendanceSource,
    AttendanceStatus,
    EmployeeShift,
    Holiday,
    Leave,
    LeaveBalance,
    LeaveStatus,
    LeaveType,
    PunchDirection,
    PunchSource,
    RegularizationStatus,
    Shift,
    WorkCalendar,
)
from app.modules.time_leave.repository import (
    AttendancePolicyRepository,
    AttendanceRepository,
    EmployeeShiftRepository,
    HolidayRepository,
    LeaveBalanceRepository,
    LeaveRepository,
    LeaveTypeRepository,
    ShiftRepository,
    WorkCalendarRepository,
)
from app.modules.time_leave.schemas import (
    AttendanceExportRequest,
    AttendanceRegularizationApprove,
    AttendanceRegularizationCreate,
    AttendanceRegularizeRequest,
    CheckInRequest,
    HolidayCreateRequest,
    LeaveApplyRequest,
    LeaveDecisionRequest,
    LeaveTypeCreateRequest,
    LeaveTypeUpdateRequest,
    ShiftAssignmentUpdateRequest,
    ShiftAssignRequest,
    ShiftCreateRequest,
    ShiftUpdateRequest,
)
from app.workers.tasks.email import send_email_task

logger = logging.getLogger("app")

# 4.3 rules: how old a record may be for a correction request, and the attachment kinds.
REGULARIZATION_ATTACHMENT_EXTENSIONS = frozenset({"pdf", "png", "jpg", "jpeg"})
REGULARIZATION_ATTACHMENT_URL_PREFIX = "/api/v1/attendance/regularizations/attachments/"


def require_deciding_role(user: User) -> None:
    """A plain employee role never decides, even with reports. The refusal carries the same
    message a manager outside the reporting chain gets, so nothing tells the two apart, and it
    comes before any lookup so it does not depend on whether the request exists."""
    from app.core.approval_authority import DEFAULT_FORBIDDEN_MESSAGE

    if user.role not in (UserRole.manager, *HR_LEVEL_ROLES):
        raise ForbiddenError(DEFAULT_FORBIDDEN_MESSAGE)


def verify_approval_authority(
    db: Session,
    current_user: User,
    target_employee: Employee,
) -> bool:
    """Validates if current_user can approve/reject leaves or regularizations
    for target_employee using shared approval authority.
    """
    from app.core.approval_authority import can_approve_for

    require_deciding_role(current_user)
    # Only an owner may approve their own request; super_admin and hr_admin may not.
    return can_approve_for(
        db,
        current_user,
        target_employee,
        allow_owner_super_admin_self=current_user.role == UserRole.owner,
    )


def approval_request_for(
    db: Session,
    company_id: uuid.UUID,
    form: str,
    entity_id: uuid.UUID,
    employee: Employee,
    *,
    pending: bool,
):
    """The engine request deciding a leave or an attendance correction (phase 4, 4.4),
    locked. A request created before the engine has none: one is started the first time
    it is decided, under the company's flows of the day. Settled rows without one stay
    without one."""
    from app.modules.platform.models import ApprovalStatus
    from app.modules.platform.repository import ApprovalRepository
    from app.modules.platform.service import ApprovalEngine

    request = ApprovalRepository(db).get_for_entity(company_id, form, entity_id, lock=True)
    if request is None and pending:
        request = ApprovalEngine(db).start(company_id, form, entity_id, employee)
    elif request is not None and pending and request.status != ApprovalStatus.pending:
        ApprovalEngine(db).reopen(request, employee)
    return request


def require_engine_authority(db: Session, actor: User, employee: Employee, request) -> None:
    """Who may decide, now answered by the approval engine. Same refusals as before the
    engine: deciding your own request (except the owner) and anyone who is not an
    approver both get 403, with the same messages."""
    from app.core.approval_authority import DEFAULT_FORBIDDEN_MESSAGE
    from app.modules.platform.service import ApprovalEngine

    if request is None:
        # A settled request from before the engine: the rule it was made under.
        verify_approval_authority(db, actor, employee)
        return
    if ApprovalEngine(db).may_act(actor, request):
        return
    if employee.user_id == actor.id:
        raise ForbiddenError("Self-approval is forbidden. You cannot approve your own request.")
    raise ForbiddenError(DEFAULT_FORBIDDEN_MESSAGE)


def require_may_attempt_decision(user: User) -> None:
    """The first gate on both decision routes: only company users who could ever be an
    approver (managers, HR level, and since 4.4 an employee named as an approver). A
    platform account is refused before any lookup, as before."""
    from app.core.approval_authority import DEFAULT_FORBIDDEN_MESSAGE

    if user.role not in (UserRole.manager, UserRole.employee, *HR_LEVEL_ROLES):
        raise ForbiddenError(DEFAULT_FORBIDDEN_MESSAGE)


def _plain_employee_not_found(user: User) -> None:
    """A plain employee was refused before any lookup before 4.4, so a missing record
    answers them 403, not 404: whether it exists is still not revealed."""
    from app.core.approval_authority import DEFAULT_FORBIDDEN_MESSAGE

    if user.role == UserRole.employee:
        raise ForbiddenError(DEFAULT_FORBIDDEN_MESSAGE)


_SEES_EVERYONE = HR_LEVEL_ROLES


class AlreadyCheckedInError(ConflictError):
    def __init__(self) -> None:
        super().__init__("Already checked in for today.")


class NoCheckInError(AppError):
    status_code = 400
    code = "no_check_in"

    def __init__(self) -> None:
        super().__init__("No check-in record found for today.")


class AlreadyCheckedOutError(AppError):
    status_code = 400
    code = "already_checked_out"

    def __init__(self) -> None:
        super().__init__("You have already checked out today.")


class InvalidCheckOutError(AppError):
    status_code = 400
    code = "invalid_check_out"

    def __init__(self) -> None:
        super().__init__("Check-out time must be after check-in.")


class InvalidReferenceError(AppError):
    """A body field references another resource that doesn't exist in this
    company — a business-rule violation (400), not a schema failure (422).
    Mirrors app.modules.hr.service's class of the same name; kept local so
    this module doesn't reach into hr's service layer for an exception."""

    status_code = 400
    code = "invalid_reference"


class LeaveValidationError(AppError):
    """Spec 11.3 steps 3, 5, 6 — a business-rule violation (400), not a
    schema failure (422)."""

    status_code = 400
    code = "invalid_leave_request"


class LeaveOverlapError(ConflictError):
    """Spec 11.3 step 7: 409, naming the conflicting dates."""

    code = "leave_overlap"

    def __init__(self, conflicts: list[dict]) -> None:
        super().__init__(
            "This leave overlaps an existing pending or approved leave.",
            details={"conflicts": conflicts},
        )


class InsufficientLeaveBalanceError(ConflictError):
    """Spec 11.3 step 8: 409 with the available and requested days."""

    code = "insufficient_leave_balance"

    def __init__(self, *, available: Decimal, requested: Decimal) -> None:
        super().__init__(
            f"Insufficient leave balance: {available} available, {requested} requested.",
            details={"available": str(available), "requested": str(requested)},
        )


def shift_window(shift: Shift, on_date: date, tz: Any) -> tuple[datetime, datetime]:
    """Start and end of a shift on a date in the company time zone (an end at or before
    the start is the next day)."""
    start = datetime.combine(on_date, shift.start_time, tzinfo=tz)
    end = datetime.combine(on_date, shift.end_time, tzinfo=tz)
    if end <= start:
        end += timedelta(days=1)
    return start, end


def payable_hours(
    shift: Shift, on_date: date, tz: Any, check_in: datetime, check_out: datetime
) -> Decimal | None:
    """Phase 7 shift margin: hours worked inside [start - before, end + after]. None when
    the shift has no margin, so every worked hour counts as before."""
    if shift.margin_before_minutes is None and shift.margin_after_minutes is None:
        return None
    start, end = shift_window(shift, on_date, tz)
    opens = start - timedelta(minutes=shift.margin_before_minutes or 0)
    closes = end + timedelta(minutes=shift.margin_after_minutes or 0)
    seconds = (min(check_out, closes) - max(check_in, opens)).total_seconds()
    return (Decimal(str(max(seconds, 0))) / Decimal(3600)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def _status_for(hours: Decimal, half_threshold: Decimal) -> AttendanceStatus:
    if hours < Decimal("1.0"):
        return AttendanceStatus.absent
    if hours < half_threshold:
        return AttendanceStatus.half_day
    return AttendanceStatus.present


#: Package 22 (O47): the three kinds of calendar day.
DAY_WORKING = "working"
DAY_HOLIDAY = "holiday"
DAY_WEEK_OFF = "week_off"


@dataclass(frozen=True)
class ResolvedShift:
    """WP37: the shift one employee works on one date. `shift` is None on a day off or
    when nothing assigns a shift; `source` says which rule decided (None: no rule)."""

    shift: Shift | None
    source: str | None  # "override" | "direct" | "rotation" | None
    day_off: bool = False
    #: The day override that decided, so a screen can clear it (package 25 phase 3).
    override_id: uuid.UUID | None = None


class ShiftResolver:
    """WP37 (Spec "Shift rotation, roster and shift pay"): the shift an employee works on
    a date. First match wins: a day override; a direct assignment (employee_shifts); a
    rotation assigned to the employee; to one of their groups (oldest assignment first);
    to their department. Everything is read once per resolver and cached."""

    def __init__(self, db: Session, company_id: uuid.UUID):
        from app.modules.time_leave.repository import ShiftRotationRepository

        self.db = db
        self.company_id = company_id
        self.repo = ShiftRotationRepository(db)
        self._shifts: dict[uuid.UUID, Shift] | None = None
        self._rotations: dict[uuid.UUID, Any] | None = None
        self._assignments: list[Any] | None = None
        self._members: dict[uuid.UUID, set[uuid.UUID]] = {}
        self._overrides: dict[uuid.UUID, dict[date, Any]] = {}
        self._direct: dict[uuid.UUID, list[tuple[date, date | None, Shift]]] = {}
        self._departments: dict[uuid.UUID, uuid.UUID | None] = {}

    def _shift_map(self) -> dict[uuid.UUID, Shift]:
        if self._shifts is None:
            self._shifts = self.repo.shifts_by_id(self.company_id)
        return self._shifts

    def _load_rotations(self) -> None:
        if self._assignments is None:
            self._rotations = {r.id: r for r in self.repo.list_rotations(self.company_id)}
            self._assignments = [
                a
                for a in self.repo.list_assignments(self.company_id)
                if a.rotation_id in self._rotations
            ]

    def _overrides_for(self, employee_id: uuid.UUID) -> dict[date, Any]:
        if employee_id not in self._overrides:
            rows = self.repo.overrides_between(self.company_id, [employee_id], date.min, date.max)
            self._overrides[employee_id] = {r.date: r for r in rows}
        return self._overrides[employee_id]

    def _direct_for(self, employee_id: uuid.UUID) -> list[tuple[date, date | None, Shift]]:
        if employee_id not in self._direct:
            self._direct[employee_id] = [
                (a.effective_from, a.effective_to, s)
                for a, s in EmployeeShiftRepository(self.db).all_for_employee(
                    self.company_id, employee_id
                )
            ]
        return self._direct[employee_id]

    def _department_of(self, employee: Any) -> uuid.UUID | None:
        if hasattr(employee, "department_id"):
            return employee.department_id
        if employee not in self._departments:
            row = EmployeeRepository(self.db).get_by_id_any_status(employee, self.company_id)
            self._departments[employee] = row.department_id if row is not None else None
        return self._departments[employee]

    def _in_group(self, group_id: uuid.UUID, employee_id: uuid.UUID) -> bool:
        if group_id not in self._members:
            from app.modules.hr.service import GroupService

            self._members[group_id] = GroupService(self.db).member_ids(self.company_id, group_id)
        return employee_id in self._members[group_id]

    def _rotation_day(self, assignment: Any, day: date) -> ResolvedShift:
        assert self._rotations is not None
        pattern = self._rotations[assignment.rotation_id].pattern or []
        if not pattern:
            return ResolvedShift(None, None)
        entry = pattern[(day - assignment.anchor_date).days % len(pattern)]
        if entry is None:
            return ResolvedShift(None, "rotation", day_off=True)
        shift = self._shift_map().get(uuid.UUID(str(entry)))
        return ResolvedShift(shift, "rotation", day_off=shift is None)

    def resolve(self, employee: Any, day: date) -> ResolvedShift:
        """`employee` is an Employee row or an employee id."""
        employee_id = employee.id if hasattr(employee, "id") else employee
        override = self._overrides_for(employee_id).get(day)
        if override is not None:
            if override.shift_id is None:
                return ResolvedShift(None, "override", day_off=True, override_id=override.id)
            return ResolvedShift(
                self._shift_map().get(override.shift_id), "override", override_id=override.id
            )
        for start, end, shift in self._direct_for(employee_id):
            if start <= day and (end is None or day <= end):
                return ResolvedShift(shift, "direct")
        self._load_rotations()
        assert self._assignments is not None
        live = [
            a
            for a in self._assignments
            if a.anchor_date <= day and (a.effective_to is None or day <= a.effective_to)
        ]
        for a in live:
            if a.employee_id == employee_id:
                return self._rotation_day(a, day)
        for a in live:
            if a.group_id is not None and self._in_group(a.group_id, employee_id):
                return self._rotation_day(a, day)
        department_id = self._department_of(employee)
        for a in live:
            if a.department_id is not None and a.department_id == department_id:
                return self._rotation_day(a, day)
        return ResolvedShift(None, None)

    def shift_on(self, employee: Any, day: date) -> Shift | None:
        return self.resolve(employee, day).shift


class WorkCalendarResolver:
    """Which days are off for one employee (phase 7, package 7.2). In order: the shift
    the employee is on that day, when it has its own weekly offs; else the calendar of
    the employee's location; else the company setting ``attendance.weekend_days``.
    ``weight`` is 0 for a day off, 0.5 for a location's half-day weekday, 1 otherwise.
    Holidays are not looked at here. With no calendars and no shift weekly offs, the
    result is exactly the company setting, as before."""

    def __init__(
        self,
        db: Session,
        company_id: uuid.UUID,
        settings_row: CompanySettingsView | None,
        settings: Any | None = None,
    ):
        """``settings``: a batch caller (the month resolver) passes its own cached
        ``SettingsService`` so a month of days reads each setting once, not once a day."""
        self.db = db
        self.company_id = company_id
        self.default = set(settings_row.weekend_days) if settings_row else {6, 7}
        self._calendars: dict[uuid.UUID, WorkCalendar] | None = None
        self._shifts: dict[uuid.UUID, list[tuple[date, date | None, list | None]]] = {}
        from app.modules.identity.service import SettingsService

        self._shift_resolver: ShiftResolver | None = None
        self._settings_svc = settings if settings is not None else SettingsService(db)

    def _resolver(self) -> "ShiftResolver":
        if self._shift_resolver is None:
            self._shift_resolver = ShiftResolver(self.db, self.company_id)
        return self._shift_resolver

    def _calendar(self, location_id: uuid.UUID | None) -> WorkCalendar | None:
        if location_id is None:
            return None
        if self._calendars is None:
            rows = WorkCalendarRepository(self.db).list_calendars(self.company_id)
            self._calendars = {c.location_id: c for c in rows}
        return self._calendars.get(location_id)

    def _shift_offs(self, employee_id: uuid.UUID, day: date) -> list | None:
        if employee_id not in self._shifts:
            self._shifts[employee_id] = [
                (a.effective_from, a.effective_to, s.weekend_days)
                for a, s in EmployeeShiftRepository(self.db).all_for_employee(
                    self.company_id, employee_id
                )
            ]
        for start, end, offs in self._shifts[employee_id]:
            if start <= day and (end is None or day <= end):
                return offs
        return None

    def weight(self, employee: Any | None, day: date) -> Decimal:
        weekday = day.isoweekday()
        if employee is not None:
            # WP37: a day override or a rotation decides the day outright (a rotation's
            # pattern is its weekly offs). A direct assignment behaves as before.
            resolved = self._resolver().resolve(employee, day)
            if resolved.source in ("override", "rotation"):
                return Decimal("0") if resolved.day_off else Decimal("1")
            offs = self._shift_offs(employee.id, day)
            if offs is not None:
                return Decimal("0") if weekday in offs else Decimal("1")
            calendar = self._calendar(getattr(employee, "location_id", None))
            if calendar is not None:
                if weekday in calendar.weekend_days:
                    return Decimal("0")
                if weekday == 6 and (day.day - 1) // 7 + 1 in calendar.saturday_off_weeks:
                    return Decimal("0")
                if weekday in calendar.half_day_weekdays:
                    return Decimal("0.5")
                return Decimal("1")
            weekend_days = set(
                self._settings_svc.value_for(self.company_id, "attendance.weekend_days", employee)
            )
            return Decimal("0") if weekday in weekend_days else Decimal("1")
        return Decimal("0") if weekday in self.default else Decimal("1")

    def is_off(self, employee: Any | None, day: date) -> bool:
        return self.weight(employee, day) == 0


class AttendanceService:
    """Routes 43-49 (10.4), hours calculation (11.5)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = AttendanceRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.settings_repo = CompanySettingsReader(db)
        self.audit = AuditService(db)
        self.notify = NotificationService(db)
        # Imported lazily to avoid circular imports at module level
        from app.modules.identity.repository import CompanyLocationRepository
        from app.modules.time_leave.repository import HolidayRepository

        self.location_repo = CompanyLocationRepository(db)
        self.holiday_repo = HolidayRepository(db)

    def _check_attendance_not_payroll_locked(
        self, company_id: uuid.UUID, target_date: date
    ) -> None:
        """P2: Attendance cannot change after regular payroll is paid, unless unlocked."""
        from app.modules.payroll.models import PayrollRun, PayrollRunStatus, PayrollRunType

        run = (
            self.db.query(PayrollRun)
            .filter(
                PayrollRun.company_id == company_id,
                PayrollRun.month == target_date.month,
                PayrollRun.year == target_date.year,
                PayrollRun.status == PayrollRunStatus.paid,
                PayrollRun.run_type == PayrollRunType.regular,
                PayrollRun.deleted_at.is_(None),
            )
            .first()
        )
        if run is not None and not run.is_attendance_unlocked:
            raise ConflictError(
                f"Attendance for {target_date} is locked by paid payroll run {run.id} "
                f"for period {run.month:02d}/{run.year}."
            )

    def _weekend_days(self, settings_row: CompanySettingsView | None) -> set[int]:
        return set(settings_row.weekend_days) if settings_row else {6, 7}

    def _resolve_scope(self, company_id: uuid.UUID, current_user: User) -> list[uuid.UUID] | None:
        """None = unrestricted (HR/SA). A list = restricted to exactly these
        employee ids (self for an employee, self + direct reports for a manager)."""
        if current_user.role in _SEES_EVERYONE:
            return None
        caller_employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
        if caller_employee is None:
            return []
        from app.modules.hr.service import DepartmentService

        # WP39: a department head (or deputy) also sees the department, when the company
        # allows it; otherwise this set is empty and nothing changes.
        department = DepartmentService(self.db).visible_employee_ids(company_id, caller_employee.id)
        allowed = [caller_employee.id]
        if current_user.role == UserRole.manager:
            reports = self.employee_repo.list_direct_report_ids(company_id, caller_employee.id)
            allowed += [r for r in reports if r != caller_employee.id]
        allowed += sorted(department - set(allowed))
        return allowed

    @staticmethod
    def recompute_attendance_from_punches(
        attendance: Attendance, punches: list[AttendancePunch]
    ) -> None:
        """Recompute derived summary fields on an Attendance row from its ordered punches.

        Called whenever a punch is added so the summary can never drift from punch rows.
        """
        ordered = sorted(punches, key=lambda p: p.punched_at)
        ins = [p for p in ordered if p.direction == PunchDirection.in_]
        outs = [p for p in ordered if p.direction == PunchDirection.out]

        first_in = ins[0].punched_at if ins else attendance.check_in
        last_out = outs[-1].punched_at if outs else attendance.check_out

        worked_seconds = Decimal("0")
        open_in: datetime | None = None
        has_paired_in_out = False
        for p in ordered:
            if p.direction == PunchDirection.in_:
                open_in = p.punched_at
            elif p.direction == PunchDirection.out:
                if open_in is not None:
                    worked_seconds += Decimal(str((p.punched_at - open_in).total_seconds()))
                    open_in = None
                    has_paired_in_out = True
                elif attendance.check_in is not None and attendance.check_in <= p.punched_at:
                    diff_sec = (p.punched_at - attendance.check_in).total_seconds()
                    worked_seconds += Decimal(str(diff_sec))
                    has_paired_in_out = True

        if has_paired_in_out:
            worked_hours = (worked_seconds / Decimal("3600")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        elif attendance.hours_worked is not None:
            worked_hours = attendance.hours_worked
        else:
            worked_hours = (worked_seconds / Decimal("3600")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

        if first_in is not None and last_out is not None and last_out >= first_in:
            span_seconds = Decimal(str((last_out - first_in).total_seconds()))
            span_hours = (span_seconds / Decimal("3600")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            outside_hours = (span_hours - worked_hours).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        else:
            span_hours = None
            outside_hours = None

        attendance.check_in = first_in
        if ordered and ordered[-1].direction == PunchDirection.in_:
            attendance.check_out = None
        elif outs:
            attendance.check_out = outs[-1].punched_at
        elif attendance.check_out is not None and not ins:
            attendance.check_out = attendance.check_out
        else:
            attendance.check_out = None
        attendance.worked_hours = worked_hours
        attendance.span_hours = span_hours
        attendance.outside_hours = outside_hours
        attendance.hours_worked = worked_hours

    def check_in(
        self, company_id: uuid.UUID, current_user: User, body: CheckInRequest | None = None
    ) -> Attendance:
        """Route 43. 409 if a record already exists for today — the
        database's `uq_attendance_employee_id_date` is the real backstop
        (11.5); this proactive check just gives a friendlier message.

        When `body` carries GPS coordinates the employee's assigned
        CompanyLocation is fetched and the Haversine formula validates
        the distance against its geofence_radius_meters.  If no
        geofence is configured the check is silently skipped."""
        employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
        if employee is None:
            raise NotFoundError("You do not have an employee record.")
        from app.core.timezone import company_today

        today = company_today(self.db, company_id, now=utcnow())
        self._check_attendance_not_payroll_locked(company_id, today)

        # ── Geofence validation ──────────────────────────────────────────────
        fence_notes: str | None = None
        if employee.location_id is not None:
            location = self.location_repo.get_by_id(employee.location_id, company_id)
            if location is not None:
                emp_lat = body.latitude if body else None
                emp_lon = body.longitude if body else None
                distance = verify_employee_geofence(
                    emp_lat=emp_lat,
                    emp_lon=emp_lon,
                    office_lat=float(location.latitude) if location.latitude is not None else None,
                    office_lon=float(location.longitude)
                    if location.longitude is not None
                    else None,
                    radius_m=location.geofence_radius_meters,
                    is_remote_exempt=location.is_remote_exempt,
                )
                if distance is not None and body is not None:
                    accuracy_str = (
                        f", accuracy={body.device_accuracy:.0f}m" if body.device_accuracy else ""
                    )
                    fence_notes = (
                        f"GPS check-in: {emp_lat:.6f},{emp_lon:.6f} — "
                        f"{distance:.0f}m from office "
                        f"(limit {location.geofence_radius_meters}m{accuracy_str})"
                    )

        existing_att = self.repo.get_by_employee_and_date(company_id, employee.id, today)
        if existing_att:
            if existing_att.status == AttendanceStatus.on_leave:
                raise ConflictError("You are on approved leave today.")
            # Check if currently clocked in:
            # If check_in is set and check_out is None, or latest punch is 'in' -> 409
            punches = self.repo.list_punches_for_attendance(company_id, existing_att.id)
            if punches:
                last_punch = punches[-1]
                if last_punch.direction == PunchDirection.in_:
                    raise AlreadyCheckedInError()
            elif existing_att.check_in is not None and existing_att.check_out is None:
                raise AlreadyCheckedInError()

            # Employee has clocked out earlier today -> Re-check-in:
            # Append an 'in' punch to today's existing attendance row, set check_out back to None,
            # and recompute attendance from punches.
            now = utcnow()
            existing_att.check_out = None
            if fence_notes:
                existing_att.notes = (
                    f"{existing_att.notes}\n{fence_notes}" if existing_att.notes else fence_notes
                )
            punch = self.repo.add_punch(
                company_id=company_id,
                employee_id=employee.id,
                attendance_id=existing_att.id,
                punched_at=now,
                direction=PunchDirection.in_,
                source=PunchSource.web,
                created_by=current_user.id,
            )
            all_punches = punches + [punch]
            self.recompute_attendance_from_punches(existing_att, all_punches)
            self.db.commit()
            DashboardService.invalidate_company_dashboards(company_id)
            return existing_att

        # Auto-flag past unclosed shifts as mispunch
        past_open = (
            self.repo.db.query(Attendance)
            .filter(
                Attendance.company_id == company_id,
                Attendance.employee_id == employee.id,
                Attendance.date < today,
                Attendance.check_in.is_not(None),
                Attendance.check_out.is_(None),
                Attendance.deleted_at.is_(None),
                Attendance.status != AttendanceStatus.mispunch,
                Attendance.status != AttendanceStatus.pending_regularization,
            )
            .all()
        )
        for po in past_open:
            po.status = AttendanceStatus.mispunch
        now = utcnow()
        try:
            record = self.repo.create(
                company_id=company_id,
                employee_id=employee.id,
                date=today,
                check_in=now,
                status=AttendanceStatus.present,
                source=AttendanceSource.web,
                notes=fence_notes,
            )
            # Record punch event
            punch = self.repo.add_punch(
                company_id=company_id,
                employee_id=employee.id,
                attendance_id=record.id,
                punched_at=now,
                direction=PunchDirection.in_,
                source=PunchSource.web,
                created_by=current_user.id,
            )
            self.recompute_attendance_from_punches(record, [punch])
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise AlreadyCheckedInError() from exc
        DashboardService.invalidate_company_dashboards(company_id)
        return record

    def check_out(self, company_id: uuid.UUID, current_user: User) -> Attendance:
        """Route 44. 400 with no check-in, or check_out <= check_in.
        hours_worked is real elapsed time between two TIMESTAMPTZ values —
        correct across a midnight boundary with no special-casing, unlike
        naive TIME-of-day arithmetic on a shift's start/end would be."""
        employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
        if employee is None:
            raise NotFoundError("You do not have an employee record.")
        record = self.repo.get_open_for_employee(company_id, employee.id)
        if record is None:
            from app.core.timezone import company_today

            today_record = self.repo.get_by_employee_and_date(
                company_id, employee.id, company_today(self.db, company_id, now=utcnow())
            )
            if today_record is not None and today_record.check_out is not None:
                raise AlreadyCheckedOutError()
            raise NoCheckInError()
        assert record.check_in is not None  # guaranteed by get_open_for_employee's own filter
        self._check_attendance_not_payroll_locked(company_id, record.date)
        now = utcnow()
        if now <= record.check_in:
            raise InvalidCheckOutError()

        hours = (Decimal((now - record.check_in).total_seconds()) / Decimal(3600)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        half_thresh = self._half_day_threshold(company_id, employee.id)
        # Rule B: Status thresholds. Total worked time < 1.0 hr (e.g. short 4-second punch)
        # must never be marked as half day — it is absent / invalid punch.
        # 1.0 <= hours < half_thresh is half_day, and hours >= half_thresh is present.
        if hours < Decimal("1.0"):
            status = AttendanceStatus.absent
        elif hours < half_thresh:
            status = AttendanceStatus.half_day
        else:
            status = AttendanceStatus.present

        self.repo.update(record, check_out=now, hours_worked=hours, status=status)
        # Record punch event and recompute derived summary
        self.repo.add_punch(
            company_id=company_id,
            employee_id=employee.id,
            attendance_id=record.id,
            punched_at=now,
            direction=PunchDirection.out,
            source=PunchSource.web,
            created_by=current_user.id,
        )
        existing_punches = self.repo.list_punches_for_attendance(company_id, record.id)
        if existing_punches:
            self.recompute_attendance_from_punches(record, existing_punches)
            calc_hours = record.worked_hours or hours
            if calc_hours < Decimal("1.0"):
                status = AttendanceStatus.absent
            elif calc_hours < half_thresh:
                status = AttendanceStatus.half_day
            else:
                status = AttendanceStatus.present
            record.status = status
        self._apply_shift_margin(company_id, record, half_thresh)
        self.db.commit()
        DashboardService.invalidate_company_dashboards(company_id)
        return record

    def _apply_shift_margin(
        self, company_id: uuid.UUID, record: Attendance, half_threshold: Decimal
    ) -> None:
        """Phase 7: with a shift margin, only the hours inside the margined shift are
        payable; the day's hours and status follow them."""
        from zoneinfo import ZoneInfo

        from app.modules.identity.service import SettingsService

        if record.check_in is None or record.check_out is None:
            return
        shift = ShiftResolver(self.db, company_id).shift_on(record.employee_id, record.date)
        if shift is None:
            return
        tz = ZoneInfo(SettingsService(self.db).value(company_id, "locale.timezone"))
        payable = payable_hours(shift, record.date, tz, record.check_in, record.check_out)
        if payable is None:
            return
        record.hours_worked = payable
        if record.worked_hours is None or record.worked_hours > payable:
            record.worked_hours = payable
        record.status = _status_for(payable, half_threshold)

    def companies_with_open_records(self) -> list[uuid.UUID]:
        return self.repo.companies_with_open_records()

    def auto_check_out(self, company_id: uuid.UUID, now: datetime) -> int:
        """Phase 7, hourly for each company (bound as that tenant): a check-in still open
        `auto_checkout_after_minutes` after its shift ended is checked out at the shift
        end, with a system punch and a note. Returns how many were closed."""
        from zoneinfo import ZoneInfo

        from app.modules.identity.service import SettingsService

        settings_service = SettingsService(self.db)
        shifts = ShiftResolver(self.db, company_id)
        closed = 0
        zones: dict[uuid.UUID, Any] = {}
        for record in self.repo.list_open_records(company_id):
            shift = shifts.shift_on(record.employee_id, record.date)
            if shift is None or shift.auto_checkout_after_minutes is None:
                continue
            if record.company_id not in zones:
                zones[record.company_id] = ZoneInfo(
                    settings_service.value(record.company_id, "locale.timezone")
                )
            _, end = shift_window(shift, record.date, zones[record.company_id])
            assert record.check_in is not None
            wait = timedelta(minutes=shift.auto_checkout_after_minutes or 0)
            if now < end + wait or end <= record.check_in:
                continue
            hours = (
                Decimal(str((end - record.check_in).total_seconds())) / Decimal(3600)
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            half = self._half_day_threshold(record.company_id, record.employee_id)
            self.repo.add_punch(
                company_id=record.company_id,
                employee_id=record.employee_id,
                attendance_id=record.id,
                punched_at=end,
                direction=PunchDirection.out,
                source=PunchSource.system,
                created_by=None,
            )
            self.recompute_attendance_from_punches(
                record, self.repo.list_punches_for_attendance(record.company_id, record.id)
            )
            record.check_out = end
            if record.hours_worked is None or record.hours_worked == 0:
                record.hours_worked = hours
            record.status = _status_for(record.worked_hours or hours, half)
            note = "Automatic check-out at the shift end."
            record.notes = f"{record.notes} {note}".strip() if record.notes else note
            self._apply_shift_margin(record.company_id, record, half)
            closed += 1
        return closed

    def list_attendance(
        self,
        company_id: uuid.UUID,
        current_user: User,
        *,
        employee_id: uuid.UUID | None,
        date_from: date | None,
        date_to: date | None,
        status: AttendanceStatus | None,
        department_id: uuid.UUID | None,
        page_params: PageParams,
    ) -> tuple[list[Attendance], int, int]:
        """Route 45: employees see own, managers their team, HR everyone."""
        allowed = self._resolve_scope(company_id, current_user)
        if allowed is not None:
            if not allowed:
                return [], 0, 0
            if employee_id is not None and employee_id not in allowed:
                return [], 0, 0
        return self.repo.list_attendance(
            company_id=company_id,
            allowed_employee_ids=allowed,
            employee_id=employee_id,
            date_from=date_from,
            date_to=date_to,
            status=status,
            department_id=department_id,
            page_params=page_params,
        )

    def _assert_can_view(
        self, company_id: uuid.UUID, record: Attendance, current_user: User
    ) -> None:
        if current_user.role in _SEES_EVERYONE:
            return
        caller_employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
        if caller_employee is not None and record.employee_id == caller_employee.id:
            return
        if current_user.role == UserRole.manager and caller_employee is not None:
            report_ids = self.employee_repo.list_direct_report_ids(company_id, caller_employee.id)
            if record.employee_id in report_ids:
                return
        if caller_employee is not None:
            from app.modules.hr.service import DepartmentService

            seen = DepartmentService(self.db).visible_employee_ids(company_id, caller_employee.id)
            if record.employee_id in seen:
                return
        raise ForbiddenError("You do not have permission to view this attendance record.")

    def get_attendance(
        self, company_id: uuid.UUID, attendance_id: uuid.UUID, current_user: User
    ) -> Attendance:
        """Route 46: Own, Mgr, HR."""
        record = self.repo.get_by_id(attendance_id, company_id)
        if record is None:
            raise NotFoundError("Attendance record not found.")
        self._assert_can_view(company_id, record, current_user)
        return record

    def regularize(
        self,
        company_id: uuid.UUID,
        attendance_id: uuid.UUID,
        data: AttendanceRegularizeRequest,
        actor: User,
    ) -> Attendance:
        """Route 47, HR only. There is no separate approve/reject decision
        workflow for attendance regularization in this codebase — this
        direct HR correction IS the decision, audited as
        ATTENDANCE_REGULARIZED (the WP-11 task's "regularisation approved"
        deliverable)."""
        record = self.repo.get_by_id(attendance_id, company_id)
        if record is None:
            raise NotFoundError("Attendance record not found.")

        self._check_attendance_not_payroll_locked(company_id, record.date)

        previous = {
            "check_in": record.check_in.isoformat() if record.check_in else None,
            "check_out": record.check_out.isoformat() if record.check_out else None,
            "status": record.status.value,
            "notes": record.notes,
        }
        updates = data.model_dump(exclude={"reason"}, exclude_unset=True)

        eff_check_in = updates.get("check_in", record.check_in)
        eff_check_out = updates.get("check_out", record.check_out)

        # HR corrections follow the same time rules as an employee's regularization
        # request: no future times, check-out after check-in, on the record's date
        # (check-out may run into the next morning), and at most 24 hours worked.
        new_in, new_out = updates.get("check_in"), updates.get("check_out")
        if new_in is not None or new_out is not None:
            self._validate_regularization_times(record, new_in, new_out)
        if eff_check_in and eff_check_out:
            if eff_check_out <= eff_check_in:
                raise ValidationError("The check-out time must be after the check-in time.")
            if eff_check_out - eff_check_in > timedelta(hours=24):
                raise ValidationError("A single attendance record cannot be longer than 24 hours.")

        if eff_check_in and eff_check_out and eff_check_out > eff_check_in:
            calc_hours = (
                Decimal((eff_check_out - eff_check_in).total_seconds()) / Decimal(3600)
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            updates["hours_worked"] = calc_hours
            if "status" not in updates or updates["status"] is None:
                half_thresh = self._half_day_threshold(company_id, record.employee_id)
                if calc_hours < Decimal("1.0"):
                    updates["status"] = AttendanceStatus.absent
                elif calc_hours < half_thresh:
                    updates["status"] = AttendanceStatus.half_day
                else:
                    updates["status"] = AttendanceStatus.present

        note_suffix = f" [Regularized by {actor.email}]"
        existing_notes = updates.get("notes") or record.notes or ""
        if note_suffix.strip() not in existing_notes:
            updates["notes"] = (existing_notes + note_suffix).strip()

        self.repo.update(record, **updates)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="ATTENDANCE_REGULARIZED",
            entity_type="attendance",
            entity_id=record.id,
            details={
                "reason": data.reason,
                "previous": previous,
                "new": jsonable(updates),
            },
        )
        if record.employee_id:
            employee = self.employee_repo.get_by_id_any_status(record.employee_id, company_id)
            if employee is not None and employee.user_id is not None:
                self.notify.notify(
                    company_id=company_id,
                    user_id=employee.user_id,
                    type="attendance_regularized",
                    title="Attendance corrected",
                    message=f"Your attendance for {record.date} was corrected by HR: {data.reason}",
                    entity_type="attendance",
                    entity_id=record.id,
                    action_url="/attendance",
                )
        self.db.commit()
        DashboardService.invalidate_company_dashboards(company_id)
        return record

    def request_regularization(
        self,
        company_id: uuid.UUID,
        attendance_id: uuid.UUID,
        data: AttendanceRegularizationCreate,
        current_user: User,
        attachment: tuple[str, bytes] | None = None,
        upload_dir: str | None = None,
    ) -> AttendanceRegularizationRequest:
        """Route "regularize" (4.3): an employee asks to correct their OWN record, within
        `attendance.regularization_max_age_days` and at most
        `attendance.regularizations_per_month` requests for days in one month. An owner's
        own request is approved at once; every other request waits for a decision by the
        reporting chain, HR admin or owner."""
        record = self.repo.get_by_id(attendance_id, company_id)
        if record is None:
            raise NotFoundError("Attendance record not found.")
        caller = self.employee_repo.get_by_user_id(company_id, current_user.id)
        if caller is None or record.employee_id != caller.id:
            raise ForbiddenError("You can only request a correction for your own attendance.")

        self._check_attendance_not_payroll_locked(company_id, record.date)

        # 2A: Refuse an employee's regularization request on a weekly off or holiday
        # ONLY when the attendance record has NO punch for that day.
        has_punches = (
            record.check_in is not None
            or record.check_out is not None
            or len(self.repo.list_punches_for_attendance(company_id, record.id)) > 0
        )
        if not has_punches:
            settings_row = self.settings_repo.get_by_company(company_id)
            resolver = WorkCalendarResolver(self.db, company_id, settings_row)
            if resolver.is_off(caller, record.date):
                day_name = record.date.strftime("%A")
                raise ValidationError(
                    f"Regularization cannot be requested for a weekly off ({day_name}). "
                    "A record with no punch on a non-working day cannot be regularized.",
                    details={"field": "attendance_id"},
                )
            dept_id = caller.department_id if caller else None
            holidays = self.holiday_repo.list_in_range(
                company_id,
                record.date,
                record.date,
                dept_id,
                location_id=caller.location_id if caller else None,
                employee_id=caller.id if caller else None,
            )
            if holidays:
                raise ValidationError(
                    f"Regularization cannot be requested for holiday: {holidays[0].name}. "
                    "A record with no punch on a non-working day cannot be regularized.",
                    details={"field": "attendance_id"},
                )

        from app.core.timezone import company_today
        from app.modules.identity.service import SettingsService

        settings = SettingsService(self.db)
        max_age = int(
            str(settings.value_for(company_id, "attendance.regularization_max_age_days", caller))
        )
        if record.date < company_today(self.db, company_id, now=utcnow()) - timedelta(days=max_age):
            raise ValidationError(
                f"Attendance older than {max_age} days cannot be corrected with a request.",
                details={"field": "attendance_id"},
            )
        per_month = int(
            str(settings.value_for(company_id, "attendance.regularizations_per_month", caller))
        )
        if per_month and (
            self.repo.count_open_regularizations_in_month(
                company_id, caller.id, record.date.year, record.date.month
            )
            >= per_month
        ):
            raise ValidationError(
                f"Your company allows {per_month} correction requests for days in one month; "
                "this month has reached it.",
                details={"field": "attendance_id"},
            )
        if self._day_is_on_leave(company_id, record):
            raise ConflictError("This day is on approved leave and cannot be corrected.")
        self._validate_regularization_times(
            record, data.requested_check_in, data.requested_check_out
        )
        stored_name: str | None = None
        if attachment is not None:
            stored_name = self._check_attachment(*attachment)
        if self.repo.get_pending_regularization(attendance_id, company_id) is not None:
            raise ConflictError("A correction request for this record is already pending.")

        employee = self.employee_repo.get_by_id_any_status(record.employee_id, company_id)
        manager_id = employee.reporting_manager_id if employee else None
        is_owner = current_user.role == UserRole.owner
        attachment_url: str | None = None
        stored_path: str | None = None
        if stored_name is not None and attachment is not None:
            stored_path, attachment_url = self._store_attachment(
                upload_dir, stored_name, attachment[1]
            )

        req = AttendanceRegularizationRequest(
            attendance_id=attendance_id,
            employee_id=record.employee_id,
            manager_id=manager_id,
            requested_check_in=data.requested_check_in,
            requested_check_out=data.requested_check_out,
            reason=data.reason,
            attachment_url=attachment_url,
            status=RegularizationStatus.approved if is_owner else RegularizationStatus.pending,
            approved_by=current_user.id if is_owner else None,
            approved_at=utcnow() if is_owner else None,
            company_id=company_id,
        )
        try:
            self.repo.create_regularization_request(req)
            if not is_owner and employee is not None:
                from app.modules.platform.service import ApprovalEngine

                ApprovalEngine(self.db).start(company_id, "regularization", req.id, employee)
            self.audit.record(
                company_id=company_id,
                actor=current_user,
                action="REGULARIZATION_REQUESTED",
                entity_type="attendance_regularization",
                entity_id=req.id,
                details={
                    "attendance_id": record.id,
                    "employee_id": record.employee_id,
                    "has_attachment": attachment_url is not None,
                },
            )
            if is_owner:
                self._apply_regularized_times(
                    company_id, record, data.requested_check_in, data.requested_check_out
                )
                self.audit.record(
                    company_id=company_id,
                    actor=current_user,
                    action="REGULARIZATION_APPROVED",
                    entity_type="attendance_regularization",
                    entity_id=req.id,
                    details={
                        "attendance_id": record.id,
                        "employee_id": record.employee_id,
                        "auto_approved": True,
                    },
                )
            else:
                record.status = AttendanceStatus.pending_regularization
                self._notify_regularization_requested(company_id, record, employee, manager_id)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            self._remove_file(stored_path)
            raise ConflictError("A correction request for this record is already pending.") from exc
        except Exception:
            self.db.rollback()
            self._remove_file(stored_path)
            raise
        DashboardService.invalidate_company_dashboards(company_id)
        return req

    # --- regularization helpers (4.3) ------------------------------------

    def _day_is_on_leave(self, company_id: uuid.UUID, record: Attendance) -> bool:
        if record.status == AttendanceStatus.on_leave:
            return True
        return self.repo.has_approved_leave_on(company_id, record.employee_id, record.date)

    def _validate_regularization_times(
        self, record: Attendance, check_in: datetime | None, check_out: datetime | None
    ) -> None:
        if check_in is None and check_out is None:
            raise ValidationError("Give at least one of the check-in and check-out times.")
        now = utcnow()
        for value in (check_in, check_out):
            if value is not None and value > now:
                raise ValidationError("A requested time cannot be in the future.")
        effective_in = check_in or record.check_in
        if check_out is not None and effective_in is not None and check_out <= effective_in:
            raise ValidationError("The check-out time must be after the check-in time.")
        # The record's date is the company's date, so each time is read on the company's
        # clock, whatever zone it was sent or stored in.
        zone = company_timezone(self.db, record.company_id)
        if check_in is not None and local_date(check_in, zone) != record.date:
            raise ValidationError("The check-in time must fall on the date of the record.")
        if check_out is not None and local_date(check_out, zone) not in (
            record.date,
            record.date + timedelta(days=1),
        ):
            raise ValidationError(
                "The check-out time must fall on the date of the record or the next morning."
            )

    @staticmethod
    def _check_attachment(filename: str, data: bytes) -> str:
        """Returns the server-made file name (uuid + checked extension). Only pdf, png, jpg
        and jpeg are accepted, judged by the shared upload helper (extension and content)."""
        _clean, ext, _content_type = validate_document_upload(filename, data)
        if ext not in REGULARIZATION_ATTACHMENT_EXTENSIONS:
            raise ValidationError("Only PDF, PNG, JPG and JPEG attachments are accepted.")
        return f"{uuid.uuid4()}.{ext}"

    @staticmethod
    def _store_attachment(upload_dir: str | None, stored_name: str, data: bytes) -> tuple[str, str]:
        if upload_dir is None:
            raise AppError("No upload folder is configured.")
        os.makedirs(upload_dir, exist_ok=True)
        path = os.path.join(upload_dir, stored_name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path, f"{REGULARIZATION_ATTACHMENT_URL_PREFIX}{stored_name}"

    @staticmethod
    def _remove_file(path: str | None) -> None:
        if path and os.path.exists(path):
            os.remove(path)

    def _half_day_threshold(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Decimal:
        """Package 25 (finding 20): the person's own half-day threshold: a person,
        location, department or group override of the setting, else the company's."""
        from app.modules.identity.service import SettingsService

        employee = self.employee_repo.get_by_id(employee_id, company_id)
        return Decimal(
            str(
                SettingsService(self.db).value_for(
                    company_id, "attendance.half_day_hours_threshold", employee
                )
            )
        )

    def _hours_and_status(
        self,
        company_id: uuid.UUID,
        check_in: datetime,
        check_out: datetime,
        employee_id: uuid.UUID,
    ) -> tuple[Decimal, AttendanceStatus]:
        """Real elapsed hours, Decimal rounded half up to 2 places; under 1 hour is absent,
        under the company threshold is a half day, otherwise present."""
        hours = (Decimal((check_out - check_in).total_seconds()) / Decimal(3600)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        half_thresh = self._half_day_threshold(company_id, employee_id)
        if hours < Decimal("1.0"):
            return hours, AttendanceStatus.absent
        if hours < half_thresh:
            return hours, AttendanceStatus.half_day
        return hours, AttendanceStatus.present

    def _apply_regularized_times(
        self,
        company_id: uuid.UUID,
        record: Attendance,
        check_in: datetime | None,
        check_out: datetime | None,
    ) -> None:
        if check_in is not None:
            record.check_in = check_in
        if check_out is not None:
            record.check_out = check_out
        if record.check_in and record.check_out and record.check_out > record.check_in:
            record.hours_worked, record.status = self._hours_and_status(
                company_id, record.check_in, record.check_out, record.employee_id
            )
        else:
            record.status = AttendanceStatus.mispunch
        record.source = AttendanceSource.regularized

    def _notify_regularization_requested(
        self,
        company_id: uuid.UUID,
        record: Attendance,
        employee: Employee | None,
        manager_id: uuid.UUID | None,
    ) -> None:
        name_of = company_name_formatter(self.db, company_id)
        if manager_id:
            mgr_employee = self.employee_repo.get_by_id_any_status(manager_id, company_id)
            if mgr_employee and mgr_employee.user_id:
                emp_name = name_of(employee) if employee else "An employee"
                self.notify.notify(
                    company_id=company_id,
                    user_id=mgr_employee.user_id,
                    type="regularization_requested",
                    title="Attendance Regularization Request",
                    message=f"{emp_name} requested attendance regularization for {record.date}.",
                    action_url="/attendance",
                    entity_type="attendance",
                    entity_id=record.id,
                )
        if employee is not None and employee.user_id:
            self.notify.notify(
                company_id=company_id,
                user_id=employee.user_id,
                type="regularization_submitted",
                title="Correction request sent",
                message=f"Your correction request for {record.date} was sent for a decision.",
                action_url="/attendance",
                entity_type="attendance",
                entity_id=record.id,
            )

    def _can_read_regularization(self, user: User, employee: Employee | None) -> bool:
        """The requester, the requester's approvers (reporting chain, HR admin, owner) and
        HR-level users of the same company."""
        if employee is None:
            return user.role in HR_LEVEL_ROLES
        if employee.user_id == user.id or user.role in HR_LEVEL_ROLES:
            return True
        try:
            return verify_approval_authority(self.db, user, employee)
        except ForbiddenError:
            return False

    def get_regularization_for_attendance(
        self, company_id: uuid.UUID, attendance_id: uuid.UUID, user: User
    ) -> AttendanceRegularizationRequest | None:
        record = self.repo.get_by_id(attendance_id, company_id)
        if record is None:
            raise NotFoundError("Attendance record not found.")
        employee = self.employee_repo.get_by_id_any_status(record.employee_id, company_id)
        if not self._can_read_regularization(user, employee):
            raise ForbiddenError("You do not have permission to view this correction request.")
        return self.repo.get_latest_regularization_for_attendance(attendance_id, company_id)

    def resolve_regularization_attachment(
        self, company_id: uuid.UUID, filename: str, user: User, upload_dir: str
    ) -> str:
        """The only way to read an attachment: returns its path after the access check."""
        if filename != os.path.basename(filename):
            raise NotFoundError("Attachment not found.")
        root = os.path.abspath(upload_dir)
        path = os.path.abspath(os.path.join(root, filename))
        if not path.startswith(root + os.sep) or not os.path.exists(path):
            raise NotFoundError("Attachment not found.")
        req = self.repo.get_regularization_by_attachment_url(
            company_id, f"{REGULARIZATION_ATTACHMENT_URL_PREFIX}{filename}"
        )
        if req is None:
            raise NotFoundError("Attachment not found.")
        employee = self.employee_repo.get_by_id_any_status(req.employee_id, company_id)
        if not self._can_read_regularization(user, employee):
            raise ForbiddenError("You do not have permission to access this attachment.")
        return path

    def approve_regularization(
        self,
        company_id: uuid.UUID,
        regularization_id: uuid.UUID,
        data: AttendanceRegularizationApprove,
        current_user: User,
    ) -> AttendanceRegularizationRequest:
        """Decide a pending request (one transaction, one commit). The request row is locked so
        two decisions at the same moment cannot both win."""
        require_may_attempt_decision(current_user)
        req = self.repo.get_regularization_for_update(regularization_id, company_id)
        if req is None:
            _plain_employee_not_found(current_user)
            raise NotFoundError("Regularization request not found.")
        target_employee = self.employee_repo.get_by_id_any_status(req.employee_id, company_id)
        if target_employee is None:
            _plain_employee_not_found(current_user)
            raise NotFoundError("Employee for this regularization request not found.")

        approval = approval_request_for(
            self.db,
            company_id,
            "regularization",
            req.id,
            target_employee,
            pending=req.status == RegularizationStatus.pending,
        )
        require_engine_authority(self.db, current_user, target_employee, approval)

        if req.status != RegularizationStatus.pending:
            raise ConflictError(
                f"Regularization request is not pending (current status: {req.status.value})."
            )

        rejection_reason = (data.rejection_reason or "").strip()
        if data.status == "rejected" and not rejection_reason:
            raise ValidationError(
                "A rejection reason of 1 to 500 characters is required.",
                details={"field": "rejection_reason"},
            )

        record = self.repo.get_by_id(req.attendance_id, company_id)
        if data.status == "approved" and record is not None:
            # Checks that do not depend on who approves come first, so a refused
            # correction never uses up an approval level.
            self._check_attendance_not_payroll_locked(company_id, record.date)
            if self.repo.has_approved_leave_on(company_id, record.employee_id, record.date):
                raise ConflictError("This day is on approved leave and cannot be corrected.")

        from app.modules.platform.service import ApprovalEngine, ApprovalOutcome

        assert approval is not None
        outcome = ApprovalEngine(self.db).decide(
            current_user, approval, data.status == "approved", rejection_reason or None
        )
        if outcome == ApprovalOutcome.ADVANCED:
            self.audit.record(
                company_id=company_id,
                actor=current_user,
                action="REGULARIZATION_APPROVAL_ADVANCED",
                entity_type="attendance_regularization",
                entity_id=req.id,
                details={"employee_id": req.employee_id, "level": approval.current_level},
            )
            self.db.commit()
            return req

        record = self.repo.get_by_id(req.attendance_id, company_id)
        if data.status == "approved" and record is not None:
            self._check_attendance_not_payroll_locked(company_id, record.date)
            eff_check_in = data.adjusted_check_in or req.requested_check_in
            eff_check_out = data.adjusted_check_out or req.requested_check_out
            if self.repo.has_approved_leave_on(company_id, record.employee_id, record.date):
                raise ConflictError("This day is on approved leave and cannot be corrected.")
            self._validate_regularization_times(record, eff_check_in, eff_check_out)
            self._apply_regularized_times(company_id, record, eff_check_in, eff_check_out)
            if data.admin_notes:
                record.notes = ((record.notes or "") + f" [HR: {data.admin_notes}]").strip()
        elif data.status == "rejected" and record is not None:
            record.status = AttendanceStatus.mispunch

        req.status = RegularizationStatus(data.status)
        req.approved_by = current_user.id
        req.approved_at = utcnow()
        req.rejection_reason = rejection_reason or None
        if data.admin_notes is not None:
            req.admin_notes = data.admin_notes or None
        self.audit.record(
            company_id=company_id,
            actor=current_user,
            action=(
                "REGULARIZATION_APPROVED"
                if data.status == "approved"
                else "REGULARIZATION_REJECTED"
            ),
            entity_type="attendance_regularization",
            entity_id=req.id,
            details={
                "attendance_id": req.attendance_id,
                "employee_id": req.employee_id,
                "status": data.status,
            },
        )

        # Notify employee of decision
        emp = self.employee_repo.get_by_id_any_status(req.employee_id, company_id)
        if emp and emp.user_id:
            status_text = "approved" if req.status == RegularizationStatus.approved else "rejected"
            message_text = (
                f"Your attendance regularization request for "
                f"{record.date if record else 'your shift'} has been {status_text}."
            )
            self.notify.notify(
                company_id=company_id,
                user_id=emp.user_id,
                type=f"regularization_{status_text}",
                title=f"Attendance Regularization {status_text.capitalize()}",
                message=message_text,
                action_url="/attendance",
                entity_type="attendance",
                entity_id=record.id if record else None,
            )

        self.db.commit()
        DashboardService.invalidate_company_dashboards(company_id)
        return req

    def delete_attendance(
        self, company_id: uuid.UUID, attendance_id: uuid.UUID, actor: User
    ) -> None:
        """Route 48, HR only. Soft delete (7.1's universal rule; `attendance`
        is not append-only)."""
        record = self.repo.get_by_id(attendance_id, company_id)
        if record is None:
            raise NotFoundError("Attendance record not found.")
        self._check_attendance_not_payroll_locked(company_id, record.date)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="ATTENDANCE_DELETED",
            entity_type="attendance",
            entity_id=record.id,
            details={"date": jsonable(record.date), "employee_id": jsonable(record.employee_id)},
        )
        self.repo.soft_delete(record)
        self.db.commit()
        DashboardService.invalidate_company_dashboards(company_id)

    def get_calendar(
        self,
        company_id: uuid.UUID,
        current_user: User,
        *,
        employee_id: uuid.UUID | None,
        month: int,
        year: int,
    ) -> dict:
        """Returns a normalized month-view for the attendance calendar matrix.

        Single pass over attendance, leave, and holiday rows for the period —
        never one query per day.  The caller's role gates which employee_id is
        permitted (own for employee, team for manager, anyone for HR)."""
        import calendar as _cal
        from decimal import Decimal

        # Resolve target employee
        if employee_id is None:
            emp = self.employee_repo.get_by_user_id(company_id, current_user.id)
            if emp is None:
                raise NotFoundError("You do not have an employee record.")
            employee_id = emp.id
        else:
            # Check target employee exists in company
            emp = self.employee_repo.get_by_id(employee_id, company_id)
            if emp is None:
                raise NotFoundError("Employee not found.")
            # Scope guard
            allowed = self._resolve_scope(company_id, current_user)
            if allowed is not None and employee_id not in allowed:
                raise ForbiddenError("You do not have permission to view this employee's calendar.")

        # Build the set of dates in the requested month
        days_in_month = _cal.monthrange(year, month)[1]
        start = date(year, month, 1)
        end = date(year, month, days_in_month)
        from app.core.timezone import company_today

        today = company_today(self.db, company_id, now=utcnow())

        # Company settings for weekends
        settings_row = self.settings_repo.get_by_company(company_id)
        # Convert ISO weekday (Mon=1 ... Sun=7) to Python weekday (Mon=0 ... Sun=6)
        resolver = WorkCalendarResolver(self.db, company_id, settings_row)
        off_dates = {
            start + timedelta(days=n)
            for n in range((end - start).days + 1)
            if resolver.is_off(emp, start + timedelta(days=n))
        }

        # Index attendance rows by date
        att_rows = (
            self.repo.db.query(Attendance)
            .filter(
                Attendance.company_id == company_id,
                Attendance.employee_id == employee_id,
                Attendance.date >= start,
                Attendance.date <= end,
                Attendance.deleted_at.is_(None),
            )
            .all()
        )
        att_by_date: dict[date, Attendance] = {r.date: r for r in att_rows}

        # Index all holidays by date (dept-specific or company-wide, both mandatory and optional)
        holiday_rows = (
            self.repo.db.query(Holiday)
            .filter(
                Holiday.company_id == company_id,
                Holiday.date >= start,
                Holiday.date <= end,
                Holiday.deleted_at.is_(None),
            )
            .all()
        )
        hol_by_date: dict[date, Holiday] = {}
        emp_dept = emp.department_id if emp else None
        emp_loc = emp.location_id if emp else None
        # WP38: an optional holiday the employee has taken is a day off for them.
        taken = {
            h.id
            for h in self.holiday_repo.list_in_range(
                company_id, start, end, emp_dept, location_id=emp_loc, employee_id=employee_id
            )
            if h.is_optional
        }
        for h in holiday_rows:
            if h.applies_to_department_id not in (None, emp_dept):
                continue
            if h.applies_to_location_id not in (None, emp_loc):
                continue
            # A day-off holiday (mandatory, or optional and taken) wins over a plain optional
            # one on the same date.
            off = not h.is_optional or h.id in taken
            current = hol_by_date.get(h.date)
            if current is None or (off and current.is_optional and current.id not in taken):
                hol_by_date[h.date] = h

        # Index approved/pending leaves by their date range
        leave_rows = (
            self.repo.db.query(Leave)
            .filter(
                Leave.company_id == company_id,
                Leave.employee_id == employee_id,
                Leave.start_date <= end,
                Leave.end_date >= start,
                Leave.status.in_([LeaveStatus.approved, LeaveStatus.pending]),
                Leave.deleted_at.is_(None),
            )
            .all()
        )
        # Build leave_type names cache
        leave_type_ids = {lv.leave_type_id for lv in leave_rows}
        lt_map: dict[uuid.UUID, str] = {}
        if leave_type_ids:
            from app.modules.time_leave.models import LeaveType as _LT

            lt_rows = self.repo.db.query(_LT).filter(_LT.id.in_(leave_type_ids)).all()
            lt_map = {r.id: r.name for r in lt_rows}
        leave_by_date: dict[date, Leave] = {}
        for lv in leave_rows:
            d = lv.start_date
            while d <= lv.end_date:
                if start <= d <= end:
                    leave_by_date[d] = lv
                d += timedelta(days=1)

        # Build day cells
        days = []
        summary: dict[str, int] = {}
        for day_num in range(1, days_in_month + 1):
            d = date(year, month, day_num)
            dow = d.isoweekday() - 1  # 0=Mon…6=Sun
            is_today = d == today
            is_future = d > today
            att = att_by_date.get(d)
            hol = hol_by_date.get(d)
            leave = leave_by_date.get(d)

            # Enterprise Priority Hierarchy (Zoho / Keka):
            # Priority 1: Approved leave, or a pending leave on a day with no punch. A
            # real punch beats a pending leave: that leave can no longer be approved
            # for a day the employee worked (BUG-031).
            punched = att is not None and att.check_in is not None
            if leave is not None and (leave.status == LeaveStatus.approved or not punched):
                half_label = "1st Half" if leave.half_day_session == "first_half" else "2nd Half"
                session_str = f" ({half_label})" if leave.half_day_session else ""
                if leave.status == LeaveStatus.approved:
                    status = "half_day" if leave.is_half_day else "on_leave"
                    base_name = lt_map.get(leave.leave_type_id, "Leave")
                    badge = (
                        f"Half Day ({base_name}){session_str}" if leave.is_half_day else base_name
                    )
                else:
                    status = "pending_leave"
                    badge = f"Pending ({lt_map.get(leave.leave_type_id, 'Leave')}{session_str})"
                work_hours = att.hours_worked if att else None
                check_in_val = att.check_in if att else None
                check_out_val = att.check_out if att else None
                holiday_name = None
                leave_type_name = lt_map.get(leave.leave_type_id)

            # Priority 2: Gazetted Public Holiday (Mandatory only counts as day off)
            elif hol is not None and (not hol.is_optional or hol.id in taken):
                status = "holiday"
                work_hours = att.hours_worked if att else None
                check_in_val = att.check_in if att else None
                check_out_val = att.check_out if att else None
                badge = hol.name
                holiday_name = hol.name
                leave_type_name = None

            # Priority 3: Attendance Punches (punches beat weekend)
            elif att is not None:
                check_in_val = att.check_in
                check_out_val = att.check_out
                work_hours = att.hours_worked
                holiday_name = hol.name if (hol and hol.is_optional) else None
                leave_type_name = None

                # Rule: Today and currently clocked in without check-out
                if is_today and check_in_val and not check_out_val:
                    status = "in_progress"
                    badge = "Clocked In"
                elif att.status == AttendanceStatus.pending_regularization:
                    status = "pending_regularization"
                    badge = "Regularizing"
                elif att.status == AttendanceStatus.mispunch:
                    status = "mispunch"
                    badge = "Missing Punch"
                elif work_hours is not None:
                    hours_dec = Decimal(str(work_hours))
                    if hours_dec >= Decimal("7.5"):
                        status = "present"
                        badge = None
                    elif hours_dec >= Decimal("4.0"):
                        status = "half_day"
                        badge = "Half Day"
                    elif is_today and check_in_val and not check_out_val:
                        status = "in_progress"
                        badge = "Clocked In"
                    else:
                        status = att.status.value
                        badge = "Under Min" if status == "absent" else None
                else:
                    if is_today and check_in_val and not check_out_val:
                        status = "in_progress"
                        badge = "Clocked In"
                    elif d < today and check_in_val and not check_out_val:
                        status = "mispunch"
                        badge = "Missing Punch"
                    else:
                        status = att.status.value
                        badge = None

            # Priority 4: Attendance Exempt (e.g. CEO/Owner on today or past work days)
            elif (
                emp
                and getattr(emp, "is_attendance_exempt", False)
                and d not in off_dates
                and not is_future
            ):
                status = "exempt"
                badge = "Exempt"
                work_hours = None
                check_in_val = None
                check_out_val = None
                holiday_name = hol.name if (hol and hol.is_optional) else None
                leave_type_name = None

            # Priority 5: Prior to Joining Date
            elif emp and emp.hire_date and d < emp.hire_date:
                status = "pre_joining"
                work_hours = None
                check_in_val = None
                check_out_val = None
                badge = None
                holiday_name = None
                leave_type_name = None

            # Priority 6: Weekly Off / Weekend
            elif d in off_dates:
                status = "weekend"
                work_hours = None
                check_in_val = None
                check_out_val = None
                badge = "Weekend"
                holiday_name = hol.name if (hol and hol.is_optional) else None
                leave_type_name = None

            # Priority 7: Future Work Days
            elif is_future:
                status = "no_record"
                work_hours = None
                check_in_val = None
                check_out_val = None
                badge = "Optional Holiday" if (hol and hol.is_optional) else None
                holiday_name = hol.name if (hol and hol.is_optional) else None
                leave_type_name = None

            # Priority 8: Past or Today Unpunched Working Day -> Absent
            # (with optional holiday badge if applicable)
            else:
                status = "absent"
                badge = "Optional Holiday" if (hol and hol.is_optional) else None
                work_hours = None
                check_in_val = None
                check_out_val = None
                holiday_name = hol.name if (hol and hol.is_optional) else None
                leave_type_name = None

            summary[status] = summary.get(status, 0) + 1
            days.append(
                {
                    "date": d,
                    "day_of_week": dow,
                    "status": status,
                    "work_duration_hours": work_hours,
                    "check_in": check_in_val,
                    "check_out": check_out_val,
                    "badge_label": badge,
                    "holiday_name": holiday_name,
                    "leave_type_name": leave_type_name,
                    "is_today": is_today,
                    "is_future": is_future,
                }
            )

        return {
            "employee_id": employee_id,
            "month": month,
            "year": year,
            "days": days,
            "summary": summary,
        }

    def queue_export(
        self,
        company_id: uuid.UUID,
        data: AttendanceExportRequest,
        user_id: uuid.UUID | None = None,
    ) -> str:
        """Route 49: queues the real Celery job (13.1), returns its id."""
        from app.core.jobs import register_job
        from app.workers.tasks.attendance import export_attendance_csv_task

        task = export_attendance_csv_task.delay(
            company_id=str(company_id),
            requester_id=str(user_id) if user_id else None,
            employee_id=str(data.employee_id) if data.employee_id else None,
            date_from=data.date_from.isoformat() if data.date_from else None,
            date_to=data.date_to.isoformat() if data.date_to else None,
            status=data.status.value if data.status else None,
            department_id=str(data.department_id) if data.department_id else None,
        )
        register_job(
            task.id,
            company_id=company_id,
            user_id=user_id,
            kind="attendance_export",
        )
        return task.id


ROSTER_MAX_DAYS = 62


class ShiftRotationService:
    """WP37: rotations, who they apply to, one-day overrides and the roster. Business
    rules only; the resolver decides which shift applies on a date."""

    def __init__(self, db: Session):
        from app.modules.time_leave.repository import ShiftRotationRepository

        self.db = db
        self.repo = ShiftRotationRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.audit = AuditService(db)

    # rotations ---------------------------------------------------------------------
    def list_rotations(self, company_id: uuid.UUID) -> list[Any]:
        return self.repo.list_rotations(company_id)

    def _get_rotation(self, company_id: uuid.UUID, rotation_id: uuid.UUID) -> Any:
        row = self.repo.get(company_id, rotation_id)
        if row is None:
            raise NotFoundError("Rotation not found.")
        return row

    def _check_pattern(self, company_id: uuid.UUID, pattern: list[uuid.UUID | None]) -> list:
        ids = {p for p in pattern if p is not None}
        missing = ids - self.repo.live_shift_ids(company_id, ids)
        if missing:
            raise ValidationError(
                "Every day of a rotation must be one of your shifts or a day off."
            )
        if not ids:
            raise ValidationError("A rotation needs at least one working day.")
        return [str(p) if p is not None else None for p in pattern]

    def create_rotation(self, company_id: uuid.UUID, data: Any, actor: User) -> Any:
        from app.modules.time_leave.models import ShiftRotation

        if self.repo.name_taken(company_id, data.name):
            raise ConflictError("A rotation with this name already exists.")
        row = ShiftRotation(
            company_id=company_id,
            name=data.name,
            pattern=self._check_pattern(company_id, data.pattern),
            is_active=data.is_active,
        )
        self.repo.add(row)
        self._audit(company_id, actor, "SHIFT_ROTATION_CREATED", row, {"days": len(row.pattern)})
        self.db.commit()
        return row

    def update_rotation(
        self, company_id: uuid.UUID, rotation_id: uuid.UUID, data: Any, actor: User
    ) -> Any:
        row = self._get_rotation(company_id, rotation_id)
        if self.repo.name_taken(company_id, data.name, exclude_id=row.id):
            raise ConflictError("A rotation with this name already exists.")
        row.name = data.name
        row.pattern = self._check_pattern(company_id, data.pattern)
        row.is_active = data.is_active
        self._audit(company_id, actor, "SHIFT_ROTATION_UPDATED", row, {"days": len(row.pattern)})
        self.db.commit()
        return row

    def delete_rotation(self, company_id: uuid.UUID, rotation_id: uuid.UUID, actor: User) -> None:
        row = self._get_rotation(company_id, rotation_id)
        if self.repo.list_assignments(company_id, rotation_id=row.id):
            raise ConflictError("This rotation is still assigned. Remove its assignments first.")
        row.deleted_at = utcnow()
        self._audit(company_id, actor, "SHIFT_ROTATION_DELETED", row, {})
        self.db.commit()

    # assignments -------------------------------------------------------------------
    def list_assignments(self, company_id: uuid.UUID) -> list[Any]:
        return self.repo.list_assignments(company_id)

    def assign(self, company_id: uuid.UUID, data: Any, actor: User) -> Any:
        from app.modules.hr.repository import GroupRepository
        from app.modules.time_leave.models import ShiftRotationAssignment

        self._get_rotation(company_id, data.rotation_id)
        if data.employee_id is not None and (
            self.employee_repo.get_by_id(data.employee_id, company_id) is None
        ):
            raise NotFoundError("Employee not found.")
        if data.department_id is not None and (
            DepartmentRepository(self.db).get_by_id(data.department_id, company_id) is None
        ):
            raise NotFoundError("Department not found.")
        if data.group_id is not None and (
            GroupRepository(self.db).get(company_id, data.group_id) is None
        ):
            raise NotFoundError("Group not found.")
        clash = self.repo.overlapping_assignment(
            company_id,
            employee_id=data.employee_id,
            department_id=data.department_id,
            group_id=data.group_id,
            start=data.anchor_date,
            end=data.effective_to,
        )
        if clash is not None:
            raise ConflictError("This person, department or group already has a rotation then.")
        row = ShiftRotationAssignment(
            company_id=company_id,
            rotation_id=data.rotation_id,
            employee_id=data.employee_id,
            department_id=data.department_id,
            group_id=data.group_id,
            anchor_date=data.anchor_date,
            effective_to=data.effective_to,
        )
        self.repo.add(row)
        target = "employee" if data.employee_id else "department" if data.department_id else "group"
        self._audit(
            company_id,
            actor,
            "SHIFT_ROTATION_ASSIGNED",
            row,
            {"rotation_id": str(data.rotation_id), "target": target},
            entity_type="shift_rotation_assignment",
        )
        self.db.commit()
        return row

    def unassign(self, company_id: uuid.UUID, assignment_id: uuid.UUID, actor: User) -> None:
        row = self.repo.get_assignment(company_id, assignment_id)
        if row is None:
            raise NotFoundError("Assignment not found.")
        row.deleted_at = utcnow()
        self._audit(
            company_id,
            actor,
            "SHIFT_ROTATION_UNASSIGNED",
            row,
            {"rotation_id": str(row.rotation_id)},
            entity_type="shift_rotation_assignment",
        )
        self.db.commit()

    # one-day overrides -------------------------------------------------------------
    def write_override(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        on: date,
        shift_id: uuid.UUID | None,
        note: str | None,
    ) -> Any:
        """The one way a single day's shift is changed (no commit): the day override the
        resolver reads first. Used by the override route and by roster-grid changes."""
        from app.modules.time_leave.models import ShiftDayOverride

        row = self.repo.override_for(company_id, employee_id, on)
        if row is None:
            row = ShiftDayOverride(company_id=company_id, employee_id=employee_id, date=on)
            self.repo.add(row)
        row.shift_id = shift_id
        row.note = note
        self.db.flush()
        return row

    def set_override(self, company_id: uuid.UUID, data: Any, actor: User) -> Any:
        """HR corrects a day that has already started (what the person really worked,
        for attendance and shift pay). Package 22: today and later days change only on the
        roster (POST /shifts/roster/changes), so its drafts, publish and swap approval
        cannot be bypassed: one way to plan a day."""
        from app.core.timezone import company_today

        if self.employee_repo.get_by_id(data.employee_id, company_id) is None:
            raise NotFoundError("Employee not found.")
        if data.date > company_today(self.db, company_id, now=utcnow()):
            raise ValidationError(
                "A coming day is changed on the roster (Shift schedule, Roster view).",
                details={"field": "date"},
            )
        if data.shift_id is not None and not self.repo.live_shift_ids(company_id, {data.shift_id}):
            raise NotFoundError("Shift not found.")
        # Shift pay was paid on this day: no correction once the month's payroll is paid.
        AttendanceService(self.db)._check_attendance_not_payroll_locked(company_id, data.date)
        row = self.write_override(company_id, data.employee_id, data.date, data.shift_id, data.note)
        self._audit(
            company_id,
            actor,
            "SHIFT_OVERRIDE_SET",
            row,
            {"date": data.date.isoformat(), "day_off": data.shift_id is None},
            entity_type="shift_day_override",
        )
        self.db.commit()
        return row

    def remove_override(self, company_id: uuid.UUID, override_id: uuid.UUID, actor: User) -> None:
        """Clear a past day's correction (package 25 phase 3). A coming day changes only on the
        roster, as in set_override; a day in a paid payroll month is locked."""
        from app.core.timezone import company_today

        row = self.repo.get_override(company_id, override_id)
        if row is None:
            raise NotFoundError("Override not found.")
        if row.date > company_today(self.db, company_id, now=utcnow()):
            raise ValidationError(
                "A coming day is changed on the roster (Shift schedule, Roster view).",
                details={"field": "date"},
            )
        AttendanceService(self.db)._check_attendance_not_payroll_locked(company_id, row.date)
        row.deleted_at = utcnow()
        self._audit(
            company_id,
            actor,
            "SHIFT_OVERRIDE_REMOVED",
            row,
            {"date": row.date.isoformat()},
            entity_type="shift_day_override",
        )
        self.db.commit()

    def _audit(
        self,
        company_id: uuid.UUID,
        actor: User,
        action: str,
        row: Any,
        details: dict[str, Any],
        entity_type: str = "shift_rotation",
    ) -> None:
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=row.id,
            details=details,
        )


class ShiftRosterService:
    """Package 22 (O35-O41): the one roster all four shift views read, and the changes
    made on its grid. The resolver decides every live cell; drafts and pending swaps are
    laid over it; the coverage, rest and run-length warnings are computed here (Rule 13),
    never in the browser."""

    def __init__(self, db: Session):
        from app.modules.identity.service import SettingsService
        from app.modules.time_leave.repository import ShiftRotationRepository

        self.db = db
        self.repo = ShiftRotationRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.settings = SettingsService(db)
        self.audit = AuditService(db)

    # who may do what -------------------------------------------------------------------
    def _is_shift_admin(self, actor: User) -> bool:
        from app.core.permissions import has_permission
        from app.modules.identity.models import PermissionLevel, PermissionScope

        return has_permission(
            self.db,
            company_id=actor.company_id,
            role=actor.role,
            key="time_leave.shifts",
            required=PermissionLevel.configure,
            scope=PermissionScope.company,
        )

    def _caller_employee_id(self, company_id: uuid.UUID, actor: User) -> uuid.UUID | None:
        caller = self.employee_repo.get_by_user_id(company_id, actor.id)
        return caller.id if caller is not None else None

    def _can_publish(self, company_id: uuid.UUID, actor: User) -> bool:
        if self._is_shift_admin(actor):
            return True
        return str(self.settings.value(company_id, "shift.published_change_by")) == (
            "hr_and_managers"
        )

    def _can_decide(
        self, company_id: uuid.UUID, actor: User, rows: list[Any], people: dict[uuid.UUID, Any]
    ) -> bool:
        rule = str(self.settings.value(company_id, "shift.swap_approval"))
        if rule in ("hr", "none", "manager_or_hr") and self._is_shift_admin(actor):
            return True
        if rule in ("manager", "manager_or_hr"):
            me = self._caller_employee_id(company_id, actor)
            if me is None:
                return False
            for row in rows:
                emp = people.get(row.employee_id) or self.employee_repo.get_by_id_any_status(
                    row.employee_id, company_id
                )
                if emp is not None and emp.reporting_manager_id == me and emp.id != me:
                    return True
        return False

    def _visible(
        self,
        company_id: uuid.UUID,
        actor: User,
        department_id: uuid.UUID | None = None,
        location_id: uuid.UUID | None = None,
    ) -> list[Any]:
        allowed = AttendanceService(self.db)._resolve_scope(company_id, actor)
        return self.repo.roster_employees(company_id, department_id, allowed, location_id)

    def _person(self, company_id: uuid.UUID, actor: User, employee_id: uuid.UUID) -> Any:
        """A person the caller's roster shows, else 404 (another company, or outside scope)."""
        allowed = AttendanceService(self.db)._resolve_scope(company_id, actor)
        if allowed is not None and employee_id not in allowed:
            raise NotFoundError("Employee not found.")
        emp = self.employee_repo.get_by_id(employee_id, company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    # the roster ----------------------------------------------------------------------
    def roster(
        self,
        company_id: uuid.UUID,
        user: User,
        start: date,
        end: date,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None = None,
        shift_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        from app.modules.time_leave import shift_rules

        if end < start:
            raise ValidationError("The end date cannot be before the start date.")
        if (end - start).days + 1 > ROSTER_MAX_DAYS:
            raise ValidationError(f"A roster covers at most {ROSTER_MAX_DAYS} days.")
        employees = self._visible(company_id, user, department_id, location_id)
        people = {e.id: e for e in employees}
        resolver = ShiftResolver(self.db, company_id)
        shifts = resolver._shift_map()
        name_of = company_name_formatter(self.db, company_id)
        max_run = {
            e.id: int(str(self.settings.value_for(company_id, "shift.max_consecutive_days", e)))
            for e in employees
        }
        lookback = max([1, *max_run.values()])
        first = start - timedelta(days=lookback)
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        all_days = [first + timedelta(days=i) for i in range((end - first).days + 1)]
        changes = {
            (c.employee_id, c.date): c
            for c in self.repo.open_changes(company_id, list(people), first, end)
        }
        swap_rows: dict[uuid.UUID, list[Any]] = {}
        for c in changes.values():
            if c.swap_id is not None:
                swap_rows.setdefault(c.swap_id, []).append(c)

        def cell_shift(emp: Any, day: date) -> tuple[Any, Any, Any]:
            live = resolver.resolve(emp, day)
            change = changes.get((emp.id, day))
            if change is None:
                return live, None, live.shift
            proposed = shifts.get(change.shift_id) if change.shift_id is not None else None
            return live, change, proposed

        rows: list[dict[str, Any]] = []
        intervals: list[Any] = []
        worked: dict[object, set[date]] = {}
        for emp in employees:
            cells = []
            for day in all_days:
                live, change, proposed = cell_shift(emp, day)
                if proposed is not None:
                    iv = shift_rules.shift_interval(
                        emp.id, day, proposed.start_time, proposed.end_time
                    )
                    intervals.append(iv)
                    worked.setdefault(emp.id, set()).add(day)
                if day < start:
                    continue
                shown = live.shift
                cells.append(
                    {
                        "date": day,
                        "shift_id": shown.id if shown is not None else None,
                        "shift_name": shown.name if shown is not None else None,
                        "start_time": shown.start_time if shown is not None else None,
                        "end_time": shown.end_time if shown is not None else None,
                        "crosses_midnight": shown is not None
                        and shown.end_time <= shown.start_time,
                        "source": live.source,
                        "day_off": live.day_off,
                        "override_id": live.override_id,
                        "change": None
                        if change is None
                        else {
                            "id": change.id,
                            "kind": change.kind,
                            "status": change.status,
                            "shift_id": change.shift_id,
                            "shift_name": proposed.name if proposed is not None else None,
                            "swap_id": change.swap_id,
                            "can_decide": change.status == "pending"
                            and self._can_decide(
                                company_id, user, swap_rows.get(change.swap_id, [change]), people
                            ),
                        },
                    }
                )
            if shift_id is not None and not any(c["shift_id"] == shift_id for c in cells):
                continue
            rows.append(
                {
                    "employee_id": emp.id,
                    "employee_name": name_of(emp),
                    "employee_code": emp.employee_code,
                    "department_id": emp.department_id,
                    "days": cells,
                }
            )
        shown_ids = {r["employee_id"] for r in rows}
        intervals = [iv for iv in intervals if iv.employee_id in shown_ids]
        warnings = self._warnings(
            company_id, user, people, shown_ids, intervals, worked, days, changes, name_of
        )
        drafts = sum(1 for c in changes.values() if c.status == "draft" and c.date >= start)
        mode = str(self.settings.value(company_id, "shift.roster_change_mode"))
        return {
            "start": start,
            "end": end,
            "rows": rows,
            "warnings": warnings,
            "shifts": [
                {
                    "id": s.id,
                    "name": s.name,
                    "start_time": s.start_time,
                    "end_time": s.end_time,
                    "crosses_midnight": s.end_time <= s.start_time,
                }
                for s in sorted(shifts.values(), key=lambda s: (s.start_time, s.name))
                if s.is_active
            ],
            "change_mode": mode,
            "draft_count": drafts,
            "can_publish": mode == "batch" and drafts > 0 and self._can_publish(company_id, user),
            "night_window_start": str(self.settings.value(company_id, "shift.night_window_start")),
            "night_window_end": str(self.settings.value(company_id, "shift.night_window_end")),
        }

    def _warnings(
        self,
        company_id: uuid.UUID,
        user: User,
        people: dict[uuid.UUID, Any],
        shown_ids: set[uuid.UUID],
        intervals: list[Any],
        worked: dict[object, set[date]],
        days: list[date],
        changes: dict[tuple[uuid.UUID, date], Any],
        name_of: Any,
    ) -> list[dict[str, Any]]:
        """O39, on the roster as proposed (live cells with drafts and pending swaps laid
        over), so a planner sees a problem before it is published."""
        from app.core.timezone import company_today
        from app.modules.time_leave import shift_rules

        in_range = set(days)
        out: list[dict[str, Any]] = []
        for gap in shift_rules.coverage_gaps(intervals, days):
            out.append(
                {
                    "kind": "no_cover",
                    "date": gap.day,
                    "employee_id": None,
                    "employee_name": None,
                    "from_hour": gap.from_hour,
                    "to_hour": gap.to_hour,
                    "detail": f"Nobody is rostered from {gap.from_hour:02d}:00 "
                    f"to {gap.to_hour:02d}:00.",
                }
            )
        for emp_id in sorted(shown_ids, key=str):
            emp = people[emp_id]
            min_rest = Decimal(
                str(self.settings.value_for(company_id, "shift.min_rest_hours", emp))
            )
            own = [iv for iv in intervals if iv.employee_id == emp_id]
            for breach in shift_rules.rest_breaches(own, min_rest):
                if breach.day in in_range:
                    out.append(
                        {
                            "kind": "min_rest",
                            "date": breach.day,
                            "employee_id": emp_id,
                            "employee_name": name_of(emp),
                            "detail": f"Only {breach.rest_hours.normalize()} hours of rest "
                            f"before this shift (at least {min_rest.normalize()}).",
                        }
                    )
            limit = int(str(self.settings.value_for(company_id, "shift.max_consecutive_days", emp)))
            runs = shift_rules.consecutive_breaches({emp_id: worked.get(emp_id, set())}, limit)
            for run in runs:
                if run.day in in_range:
                    out.append(
                        {
                            "kind": "max_consecutive",
                            "date": run.day,
                            "employee_id": emp_id,
                            "employee_name": name_of(emp),
                            "detail": f"Day {run.run_days} in a row (at most {limit}).",
                        }
                    )
        ahead = int(str(self.settings.value(company_id, "shift.publish_ahead_days")))
        if ahead > 0:
            today = company_today(self.db, company_id, now=utcnow())
            late = sorted(
                {
                    c.date
                    for c in changes.values()
                    if c.status == "draft"
                    and c.employee_id in shown_ids
                    and c.date in in_range
                    and today <= c.date < today + timedelta(days=ahead)
                }
            )
            for day in late:
                out.append(
                    {
                        "kind": "unpublished",
                        "date": day,
                        "employee_id": None,
                        "employee_name": None,
                        "detail": f"Changes for this day are not published yet (publish "
                        f"{ahead} days ahead).",
                    }
                )
        out.sort(key=lambda w: (w["date"], w["kind"], str(w["employee_id"] or "")))
        return out

    # changes -------------------------------------------------------------------------
    def create_change(self, company_id: uuid.UUID, actor: User, data: Any) -> list[Any]:
        """O38: drag to assign (one cell) or drag to swap (two people's cells on one date).
        Batch mode makes drafts; immediate mode applies an assignment at once and sends a
        swap to its approver (or applies it when no approval is needed)."""
        from app.core.timezone import company_today
        from app.modules.time_leave.models import ShiftRosterChange

        emp = self._person(company_id, actor, data.employee_id)
        if data.date < company_today(self.db, company_id, now=utcnow()):
            raise ValidationError(
                "A past day cannot be changed on the roster.", details={"field": "date"}
            )
        mode = str(self.settings.value(company_id, "shift.roster_change_mode"))
        approval = str(self.settings.value(company_id, "shift.swap_approval"))
        resolver = ShiftResolver(self.db, company_id)
        if data.kind == "assign":
            if data.shift_id is not None and not self.repo.live_shift_ids(
                company_id, {data.shift_id}
            ):
                raise NotFoundError("Shift not found.")
            targets = [(emp, data.shift_id)]
        else:
            if data.other_employee_id is None:
                raise ValidationError(
                    "Choose who to swap with.", details={"field": "other_employee_id"}
                )
            other = self._person(company_id, actor, data.other_employee_id)
            if other.id == emp.id:
                raise ValidationError(
                    "A person cannot swap with themselves.",
                    details={"field": "other_employee_id"},
                )
            if (
                bool(self.settings.value(company_id, "shift.swap_same_department"))
                and emp.department_id != other.department_id
            ):
                raise ValidationError(
                    "Your company allows swaps only inside one department.",
                    details={"field": "other_employee_id"},
                )
            mine = resolver.shift_on(emp, data.date)
            theirs = resolver.shift_on(other, data.date)
            if (mine.id if mine else None) == (theirs.id if theirs else None):
                raise ValidationError(
                    "Both people are on the same shift that day; there is nothing to swap.",
                    details={"field": "other_employee_id"},
                )
            targets = [
                (emp, theirs.id if theirs else None),
                (other, mine.id if mine else None),
            ]
        for person, _ in targets:
            existing = self.repo.open_change_for(company_id, person.id, data.date)
            if existing is not None and existing.status == "pending":
                raise ConflictError("A swap for this person and day is waiting for approval.")
            if existing is not None:
                self._close(company_id, existing, "discarded", actor)
        self.db.flush()
        if data.kind == "assign":
            status = "draft" if mode == "batch" else "applied"
        elif mode == "batch":
            status = "draft"
        else:
            status = "applied" if approval == "none" else "pending"
        swap_id = uuid.uuid4() if data.kind == "swap" else None
        rows = []
        for person, new_shift in targets:
            row = ShiftRosterChange(
                company_id=company_id,
                employee_id=person.id,
                date=data.date,
                shift_id=new_shift,
                kind=data.kind,
                swap_id=swap_id,
                status=status,
                requested_by=actor.id,
                note=data.note,
            )
            self.repo.add(row)
            rows.append(row)
        self.db.flush()
        if status == "applied":
            for row in rows:
                self._apply(company_id, row, actor)
        self._audit(
            company_id,
            actor,
            "SHIFT_ROSTER_CHANGED",
            rows[0],
            {"kind": data.kind, "status": status, "date": data.date.isoformat()},
        )
        self.db.commit()
        return rows

    def publish(self, company_id: uuid.UUID, actor: User, start: date, end: date) -> dict[str, int]:
        """Batch mode: every draft of the caller's people in the range becomes live; a swap
        goes to its approver instead when the company requires one."""
        if not self._can_publish(company_id, actor):
            raise ForbiddenError("Your company lets only HR publish the roster.")
        if end < start:
            raise ValidationError("The end date cannot be before the start date.")
        people = [e.id for e in self._visible(company_id, actor)]
        approval = str(self.settings.value(company_id, "shift.swap_approval"))
        applied = pending = 0
        for row in self.repo.open_changes(company_id, people, start, end):
            if row.status != "draft":
                continue
            if row.kind == "swap" and approval != "none":
                row.status = "pending"
                pending += 1
            else:
                row.status = "applied"
                self._apply(company_id, row, actor)
                applied += 1
        self.db.flush()
        self._audit(
            company_id,
            actor,
            "SHIFT_ROSTER_PUBLISHED",
            None,
            {
                "from": start.isoformat(),
                "to": end.isoformat(),
                "applied": applied,
                "pending": pending,
            },
        )
        self.db.commit()
        return {"applied": applied, "pending": pending}

    def _change_in_scope(self, company_id: uuid.UUID, actor: User, change_id: uuid.UUID) -> Any:
        row = self.repo.get_change(company_id, change_id)
        if row is None:
            raise NotFoundError("Roster change not found.")
        self._person(company_id, actor, row.employee_id)
        return row

    def _rows_of(self, company_id: uuid.UUID, row: Any) -> list[Any]:
        return self.repo.swap_rows(company_id, row.swap_id) if row.swap_id else [row]

    def discard(self, company_id: uuid.UUID, actor: User, change_id: uuid.UUID) -> None:
        row = self._change_in_scope(company_id, actor, change_id)
        if row.status not in ("draft", "pending"):
            raise ConflictError("Only a draft or a pending change can be withdrawn.")
        for each in self._rows_of(company_id, row):
            self._close(company_id, each, "discarded", actor)
        self._audit(company_id, actor, "SHIFT_ROSTER_CHANGE_DISCARDED", row, {"kind": row.kind})
        self.db.commit()

    def decide(
        self,
        company_id: uuid.UUID,
        actor: User,
        change_id: uuid.UUID,
        approve: bool,
        note: str | None,
    ) -> list[Any]:
        """A pending swap: its approver (``shift.swap_approval``) applies or rejects both
        halves together."""
        row = self._change_in_scope(company_id, actor, change_id)
        if row.status != "pending":
            raise ConflictError("This change is not waiting for approval.")
        rows = self._rows_of(company_id, row)
        if not self._can_decide(company_id, actor, rows, {}):
            raise ForbiddenError("You are not the approver of this swap.")
        for each in rows:
            if approve:
                each.status = "applied"
                self._apply(company_id, each, actor)
            else:
                each.status = "rejected"
            each.decided_by = actor.id
            each.decided_at = utcnow()
            if note:
                each.note = note
        self._audit(
            company_id,
            actor,
            "SHIFT_SWAP_APPROVED" if approve else "SHIFT_SWAP_REJECTED",
            row,
            {"swap_id": str(row.swap_id)},
        )
        self.db.commit()
        return rows

    def _close(self, company_id: uuid.UUID, row: Any, status: str, actor: User) -> None:
        row.status = status
        row.decided_by = actor.id
        row.decided_at = utcnow()

    def _apply(self, company_id: uuid.UUID, row: Any, actor: User) -> None:
        """A change becomes live as the person's day override for that date: the one way
        a single day's shift is changed (the roster resolver reads it first)."""
        ShiftRotationService(self.db).write_override(
            company_id, row.employee_id, row.date, row.shift_id, row.note
        )

    def _audit(
        self, company_id: uuid.UUID, actor: User, action: str, row: Any, details: dict[str, Any]
    ) -> None:
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=action,
            entity_type="shift_roster_change",
            entity_id=row.id if row is not None else None,
            details=details,
        )

    # export (O41) ----------------------------------------------------------------------
    def export_csv(
        self,
        company_id: uuid.UUID,
        user: User,
        mode: str,
        start: date,
        end: date,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
        shift_id: uuid.UUID | None,
    ) -> str:
        """The list (and timeline) as data, one row per person and day; the calendar and
        the roster as sheets to pin up. The same roster the screen shows."""
        import csv
        import io

        from app.core.csv_safety import csv_safe_cell

        data = self.roster(company_id, user, start, end, department_id, location_id, shift_id)
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        buf = io.StringIO()
        raw = csv.writer(buf)

        def write(cells: list[Any]) -> None:
            raw.writerow([csv_safe_cell(c) for c in cells])

        def label(cell: dict[str, Any]) -> str:
            if cell["shift_name"]:
                return str(cell["shift_name"])
            return "Off" if cell["day_off"] else ""

        if mode in ("list", "timeline"):
            write(["Employee", "Code", "Date", "Shift", "Start", "End", "Next day", "Change"])
            for row in data["rows"]:
                for cell in row["days"]:
                    write(
                        [
                            row["employee_name"],
                            row["employee_code"] or "",
                            cell["date"].isoformat(),
                            label(cell),
                            cell["start_time"].strftime("%H:%M") if cell["start_time"] else "",
                            cell["end_time"].strftime("%H:%M") if cell["end_time"] else "",
                            "yes" if cell["crosses_midnight"] else "",
                            (cell["change"] or {}).get("status", ""),
                        ]
                    )
        elif mode == "roster":
            write(["Employee", "Code", *[d.isoformat() for d in days]])
            for row in data["rows"]:
                write([row["employee_name"], row["employee_code"] or "", *map(label, row["days"])])
        elif mode == "calendar":
            write(["Date", "Shift", "People"])
            for i, day in enumerate(days):
                by_shift: dict[str, list[str]] = {}
                for row in data["rows"]:
                    name = label(row["days"][i])
                    if name and name != "Off":
                        by_shift.setdefault(name, []).append(row["employee_name"])
                for name in sorted(by_shift):
                    write([day.isoformat(), name, "; ".join(by_shift[name])])
        else:
            raise ValidationError("Choose list, timeline, calendar or roster.")
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="SHIFT_ROSTER_EXPORTED",
            entity_type="shift_roster",
            entity_id=None,
            details={"mode": mode, "rows": len(data["rows"])},
        )
        self.db.commit()
        return buf.getvalue()


class ShiftService:
    """Routes 50-54 (10.4)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = ShiftRepository(db)
        self.employee_shift_repo = EmployeeShiftRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.audit = AuditService(db)

    def list_shifts(
        self, company_id: uuid.UUID, page_params: PageParams
    ) -> tuple[list[Shift], int, int]:
        return self.repo.list_shifts(company_id, page_params)

    @staticmethod
    def can_see_shift_pay(user: User) -> bool:
        """Night allowance is pay data: HR level and managers only (BUG-036)."""
        return user.role in (UserRole.hr_admin, UserRole.owner, UserRole.manager)

    def create_shift(
        self, company_id: uuid.UUID, data: ShiftCreateRequest, actor: User | None = None
    ) -> Shift:
        existing = self.repo.get_by_name(company_id, data.name)
        if existing:
            raise ConflictError(f"A shift named '{data.name}' already exists.")
        shift = self.repo.create(company_id=company_id, **data.model_dump())
        if actor:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="SHIFT_CREATED",
                entity_type="shift",
                entity_id=shift.id,
                details={"name": data.name},
            )
        self.db.commit()
        return shift

    def _get_or_404(self, company_id: uuid.UUID, shift_id: uuid.UUID) -> Shift:
        shift = self.repo.get_by_id(shift_id, company_id)
        if shift is None:
            raise NotFoundError("Shift not found.")
        return shift

    def get_shift(self, company_id: uuid.UUID, shift_id: uuid.UUID) -> Shift:
        return self._get_or_404(company_id, shift_id)

    def update_shift(
        self,
        company_id: uuid.UUID,
        shift_id: uuid.UUID,
        data: ShiftUpdateRequest,
        actor: User | None = None,
    ) -> Shift:
        shift = self._get_or_404(company_id, shift_id)
        update_data = data.model_dump(exclude_unset=True)
        if "name" in update_data and update_data["name"] is not None:
            existing = self.repo.get_by_name(company_id, update_data["name"])
            if existing and existing.id != shift.id:
                raise ConflictError(f"A shift named '{update_data['name']}' already exists.")
        self.repo.update(shift, **update_data)
        if actor:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="SHIFT_UPDATED",
                entity_type="shift",
                entity_id=shift.id,
                details={"updated_fields": list(update_data.keys())},
            )
        self.db.commit()
        return shift

    def delete_shift(
        self, company_id: uuid.UUID, shift_id: uuid.UUID, actor: User | None = None
    ) -> None:
        """Route 53: blocked if currently or in future assigned."""
        shift = self._get_or_404(company_id, shift_id)
        from app.core.timezone import company_today

        today = company_today(self.db, company_id, now=utcnow())
        count = self.repo.count_current_and_future_assignments(shift_id, company_id, today)
        if count > 0:
            raise ConflictError(
                f"Cannot delete a shift with {count} current or future assignment(s).",
                details={"assignment_count": count},
            )
        self.repo.soft_delete(shift)
        if actor:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="SHIFT_DELETED",
                entity_type="shift",
                entity_id=shift.id,
                details={"name": shift.name},
            )
        self.db.commit()

    def assign_shift(
        self,
        company_id: uuid.UUID,
        shift_id: uuid.UUID,
        data: ShiftAssignRequest,
        actor: User | None = None,
    ) -> EmployeeShift:
        """Route 54: rejects overlapping assignments for the same employee."""
        shift = self._get_or_404(company_id, shift_id)
        if not shift.is_active:
            raise ConflictError("A deactivated shift cannot be newly assigned.")
        # Row lock on the employee to make overlap checks race-safe
        employee = self.employee_repo.get_by_id_for_update(data.employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        if data.effective_to is not None and data.effective_to < data.effective_from:
            raise ValidationError(
                "effective_to must be on or after effective_from.",
                details={"field": "effective_to"},
            )
        overlapping = self.employee_shift_repo.get_overlapping(
            company_id=company_id,
            employee_id=data.employee_id,
            effective_from=data.effective_from,
            effective_to=data.effective_to,
        )
        if overlapping:
            first_overlap = overlapping[0]
            raise ConflictError(
                f"This employee already has a shift assignment overlapping these dates "
                f"({first_overlap.effective_from} to {first_overlap.effective_to or 'ongoing'})."
            )
        assignment = self.employee_shift_repo.create(
            company_id=company_id,
            employee_id=data.employee_id,
            shift_id=shift_id,
            effective_from=data.effective_from,
            effective_to=data.effective_to,
        )
        if actor:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="SHIFT_ASSIGNED",
                entity_type="employee_shift",
                entity_id=assignment.id,
                details={
                    "shift_id": jsonable(shift_id),
                    "employee_id": jsonable(data.employee_id),
                    "effective_from": jsonable(data.effective_from),
                    "effective_to": jsonable(data.effective_to),
                },
            )
        self.db.commit()
        return assignment

    def assign_department(
        self, company_id: uuid.UUID, shift_id: uuid.UUID, data: Any, actor: User
    ) -> dict[str, Any]:
        """Phase 7: assign the shift to every active employee of a department. An employee
        who already has a shift on those dates is skipped and listed, not changed."""
        shift = self._get_or_404(company_id, shift_id)
        if not shift.is_active:
            raise ConflictError("A deactivated shift cannot be newly assigned.")
        if DepartmentRepository(self.db).get_by_id(data.department_id, company_id) is None:
            raise NotFoundError("Department not found.")
        assigned: list[uuid.UUID] = []
        skipped: list[dict[str, str]] = []
        for employee in self.employee_shift_repo.active_in_department(
            company_id, data.department_id
        ):
            overlapping = self.employee_shift_repo.get_overlapping(
                company_id=company_id,
                employee_id=employee.id,
                effective_from=data.effective_from,
                effective_to=data.effective_to,
            )
            if overlapping:
                skipped.append({"employee_id": str(employee.id), "reason": "has_a_shift"})
                continue
            self.employee_shift_repo.create(
                company_id=company_id,
                employee_id=employee.id,
                shift_id=shift_id,
                effective_from=data.effective_from,
                effective_to=data.effective_to,
            )
            assigned.append(employee.id)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SHIFT_ASSIGNED_TO_DEPARTMENT",
            entity_type="shift",
            entity_id=shift.id,
            details={
                "department_id": str(data.department_id),
                "assigned": len(assigned),
                "skipped": len(skipped),
            },
        )
        self.db.commit()
        return {"assigned": assigned, "skipped": skipped}

    def update_assignment(
        self,
        company_id: uuid.UUID,
        assignment_id: uuid.UUID,
        data: ShiftAssignmentUpdateRequest,
        actor: User | None = None,
    ) -> EmployeeShift:
        assignment = self.employee_shift_repo.get_by_id(assignment_id, company_id)
        if assignment is None:
            raise NotFoundError("Shift assignment not found.")
        if data.effective_to is not None and data.effective_to < assignment.effective_from:
            raise ValidationError(
                "effective_to must be on or after effective_from.",
                details={"field": "effective_to"},
            )
        self._check_assignment_end_not_paid(company_id, assignment.effective_to, data.effective_to)
        self.employee_shift_repo.update(assignment, effective_to=data.effective_to)
        if actor:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="SHIFT_ASSIGNMENT_ENDED",
                entity_type="employee_shift",
                entity_id=assignment.id,
                details={
                    "shift_id": jsonable(assignment.shift_id),
                    "employee_id": jsonable(assignment.employee_id),
                    "effective_to": jsonable(data.effective_to),
                },
            )
        self.db.commit()
        return assignment

    def _check_assignment_end_not_paid(
        self, company_id: uuid.UUID, old_to: date | None, new_to: date | None
    ) -> None:
        """Moving an assignment's end changes the shift of every day between the old
        and the new end. A day already in the past whose month's payroll is paid
        cannot change (shift pay went out on it)."""
        if old_to == new_to:
            return
        first = min(d for d in (old_to, new_to) if d is not None) + timedelta(days=1)
        last = utcnow().date()
        if old_to is not None and new_to is not None:
            last = min(last, max(old_to, new_to))
        checker = AttendanceService(self.db)
        month = first.replace(day=1)
        while month <= last:
            checker._check_attendance_not_payroll_locked(company_id, max(month, first))
            month = (month + timedelta(days=32)).replace(day=1)

    def get_assigned_shift(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        actor: User,
        as_of_date: date | None = None,
    ) -> tuple[EmployeeShift, Shift] | None:
        target_emp = self.employee_repo.get_by_id(employee_id, company_id)
        if target_emp is None:
            raise NotFoundError("Employee not found.")

        if actor.role == UserRole.employee:
            actor_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if actor_emp is None or employee_id != actor_emp.id:
                raise ForbiddenError("You do not have permission to view this shift assignment.")
        elif actor.role == UserRole.manager:
            actor_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if actor_emp is None:
                raise ForbiddenError("You do not have permission to view this shift assignment.")
            if employee_id != actor_emp.id:
                report_ids = self.employee_repo.list_direct_report_ids(company_id, actor_emp.id)
                if employee_id not in report_ids:
                    raise ForbiddenError(
                        "You do not have permission to view this shift assignment."
                    )
        elif actor.role in HR_LEVEL_ROLES:
            pass
        else:
            raise ForbiddenError("You do not have permission to view this shift assignment.")

        from app.core.timezone import company_today

        target_date = as_of_date or company_today(self.db, company_id, now=utcnow())
        return self.employee_shift_repo.get_assigned_shift(
            company_id=company_id,
            employee_id=employee_id,
            as_of_date=target_date,
        )


class HolidayService:
    """Routes 55-57 (10.4)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = HolidayRepository(db)
        self.department_repo = DepartmentRepository(db)
        self.audit = AuditService(db)

    def list_holidays(self, company_id: uuid.UUID, year: int | None = None) -> list[Holiday]:
        """No year given means the company's current year (its ``locale.timezone``)."""
        if year is None:
            from app.core.timezone import company_today

            year = company_today(self.db, company_id, now=utcnow()).year
        return self.repo.list_by_year(company_id, year)

    def import_row(
        self, company_id: uuid.UUID, row: dict[str, str | None], actor: User
    ) -> uuid.UUID:
        """Bulk import (6.6): one CSV row, through the same rules as the create route."""
        optional = (row.get("optional") or "no").strip().lower()
        if optional not in ("yes", "no", "true", "false", "1", "0"):
            raise ValidationError("optional must be yes or no.")
        department_id = None
        if row.get("department_code"):
            dept = self.department_repo.get_by_code(company_id, row["department_code"] or "")
            if dept is None:
                raise ValidationError(f"No department has the code {row['department_code']}.")
            department_id = dept.id
        data = HolidayCreateRequest(
            name=row.get("name") or "",
            date=row.get("date"),  # type: ignore[arg-type]
            is_optional=optional in ("yes", "true", "1"),
            applies_to_department_id=department_id,
        )
        return self.create_holiday(company_id, data, actor).id

    def export_rows(self, company_id: uuid.UUID, year: int) -> list[dict[str, str | None]]:
        codes = {d.id: d.code for d in self.department_repo.all_active(company_id)}
        return [
            {
                "name": h.name,
                "date": h.date.isoformat(),
                "optional": "yes" if h.is_optional else "no",
                "department_code": codes.get(h.applies_to_department_id)
                if h.applies_to_department_id
                else None,
            }
            for h in self.repo.list_by_year(company_id, year)
        ]

    def _check_targets(self, company_id: uuid.UUID, data: HolidayCreateRequest) -> None:
        if data.applies_to_department_id is not None:
            if self.department_repo.get_by_id(data.applies_to_department_id, company_id) is None:
                raise NotFoundError("Department not found.")
        if data.applies_to_location_id is not None:
            from app.modules.identity.repository import CompanyLocationRepository

            if (
                CompanyLocationRepository(self.db).get_by_id(
                    data.applies_to_location_id, company_id
                )
                is None
            ):
                raise NotFoundError("Location not found.")

    def update_holiday(
        self,
        company_id: uuid.UUID,
        holiday_id: uuid.UUID,
        data: HolidayCreateRequest,
        actor: User,
    ) -> Holiday:
        """WP38. An optional holiday someone has taken cannot be made mandatory or moved
        to another date: they would silently lose or move their day off."""
        holiday = self.repo.get_by_id(holiday_id, company_id)
        if holiday is None:
            raise NotFoundError("Holiday not found.")
        self._check_targets(company_id, data)
        if holiday.is_optional and self.repo.has_live_claims(holiday.id):
            if not data.is_optional or data.date != holiday.date:
                raise ConflictError(
                    "Employees have taken this optional holiday. Cancel their choices "
                    "before changing its date or making it mandatory."
                )
        before = {"date": holiday.date, "is_optional": holiday.is_optional}
        for field, value in data.model_dump().items():
            setattr(holiday, field, value)
        try:
            self.db.flush()
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="HOLIDAY_UPDATED",
                entity_type="holiday",
                entity_id=holiday.id,
                details={
                    "before": before,
                    "date": holiday.date,
                    "is_optional": holiday.is_optional,
                    "department_id": holiday.applies_to_department_id,
                    "location_id": holiday.applies_to_location_id,
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A holiday already exists on this date.") from exc
        return holiday

    def copy_year(
        self, company_id: uuid.UUID, from_year: int, to_year: int, actor: User
    ) -> tuple[int, int]:
        """WP38: copy a year's holidays to the same day and month of another year, as a
        starting list. A date that does not exist (29 February) or already has the same
        holiday for the same department and location is skipped. Festivals that move
        each year must be corrected by hand; the screen says so."""
        if from_year == to_year:
            raise ValidationError("Choose two different years.")
        copied = skipped = 0
        for h in self.repo.list_by_year(company_id, from_year):
            try:
                new_date = h.date.replace(year=to_year)
            except ValueError:
                skipped += 1
                continue
            clash = any(
                o.applies_to_department_id == h.applies_to_department_id
                and o.applies_to_location_id == h.applies_to_location_id
                for o in self.repo.list_on_date(company_id, new_date)
            )
            if clash:
                skipped += 1
                continue
            self.repo.create(
                company_id=company_id,
                name=h.name,
                date=new_date,
                is_optional=h.is_optional,
                description=h.description,
                applies_to_department_id=h.applies_to_department_id,
                applies_to_location_id=h.applies_to_location_id,
            )
            copied += 1
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="HOLIDAYS_COPIED",
            entity_type="holiday",
            entity_id=None,
            details={"from_year": from_year, "to_year": to_year, "copied": copied},
        )
        self.db.commit()
        return copied, skipped

    # -- WP38: optional holidays --------------------------------------------------------

    def _allowed_optional(self, company_id: uuid.UUID) -> int:
        from app.modules.identity.service import SettingsService

        return int(SettingsService(self.db).value(company_id, "leave.optional_holidays_per_year"))

    def _employee_for(
        self, company_id: uuid.UUID, actor: User, employee_id: uuid.UUID | None
    ) -> Employee:
        """The caller's own employee record, or (HR only) the one named. Anyone else
        naming another employee gets the same 404 as a missing one."""
        employees = EmployeeRepository(self.db)
        own = employees.get_by_user_id(company_id, actor.id)
        if employee_id is None or (own is not None and own.id == employee_id):
            if own is None:
                raise NotFoundError("Employee not found.")
            return own
        from app.core.permissions import has_permission
        from app.modules.identity.models import PermissionLevel, PermissionScope

        if not has_permission(
            self.db,
            company_id=company_id,
            role=actor.role,
            key="time_leave.holidays",
            required=PermissionLevel.configure,
            scope=PermissionScope.company,
        ):
            raise NotFoundError("Employee not found.")
        target = employees.get_by_id(employee_id, company_id)
        if target is None:
            raise NotFoundError("Employee not found.")
        return target

    def my_optional(
        self,
        company_id: uuid.UUID,
        actor: User,
        year: int | None,
        employee_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        from app.core.timezone import company_today

        employee = self._employee_for(company_id, actor, employee_id)
        if year is None:
            year = company_today(self.db, company_id, now=utcnow()).year
        taken = {
            c.holiday_id: c.id
            for c, _ in self.repo.claims_for_employee_year(company_id, employee.id, year)
        }
        holidays = self.repo.list_applicable_by_year(
            company_id, year, employee.department_id, employee.location_id, optional_only=True
        )
        return {
            "year": year,
            "allowed": self._allowed_optional(company_id),
            "used": len(taken),
            "holidays": [
                {"holiday": h, "taken": h.id in taken, "claim_id": taken.get(h.id)}
                for h in holidays
            ],
        }

    def take_optional(
        self,
        company_id: uuid.UUID,
        holiday_id: uuid.UUID,
        actor: User,
        employee_id: uuid.UUID | None = None,
    ) -> Any:
        from app.core.timezone import company_today

        employee = self._employee_for(company_id, actor, employee_id)
        holiday = self.repo.get_by_id(holiday_id, company_id)
        applies = holiday is not None and (
            holiday.applies_to_department_id in (None, employee.department_id)
            and holiday.applies_to_location_id in (None, employee.location_id)
        )
        if holiday is None or not applies:
            raise NotFoundError("Holiday not found.")
        if not holiday.is_optional:
            raise ValidationError("This holiday is already a day off for everyone it covers.")
        if holiday.date < company_today(self.db, company_id, now=utcnow()):
            raise ValidationError("This holiday has already passed.")
        year_claims = self.repo.claims_for_employee_year(company_id, employee.id, holiday.date.year)
        if any(c.holiday_id == holiday.id for c, _ in year_claims):
            raise ConflictError("This optional holiday is already taken.")
        allowed = self._allowed_optional(company_id)
        if len(year_claims) >= allowed:
            raise ConflictError(
                f"All {allowed} optional holidays for {holiday.date.year} are already taken."
            )
        if LeaveRepository(self.db).get_overlapping(
            company_id=company_id,
            employee_id=employee.id,
            start_date=holiday.date,
            end_date=holiday.date,
        ):
            raise ConflictError(
                "There is a leave request on this date. Cancel it before taking the holiday."
            )
        try:
            claim = self.repo.add_claim(company_id, holiday.id, employee.id)
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="OPTIONAL_HOLIDAY_TAKEN",
                entity_type="optional_holiday_claim",
                entity_id=claim.id,
                details={"holiday_id": holiday.id, "employee_id": employee.id},
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("This optional holiday is already taken.") from exc
        return claim

    def cancel_optional(self, company_id: uuid.UUID, claim_id: uuid.UUID, actor: User) -> None:
        """The employee (or HR) cancels before the day. A passed day stays as it was,
        since attendance and payroll may already have used it."""
        from app.core.timezone import company_today

        claim = self.repo.get_claim(company_id, claim_id)
        if claim is None:
            raise NotFoundError("Optional holiday not found.")
        self._employee_for(company_id, actor, claim.employee_id)
        holiday = self.repo.get_by_id(claim.holiday_id, company_id)
        if holiday is not None and holiday.date < company_today(self.db, company_id, now=utcnow()):
            raise ValidationError("This holiday has already passed and cannot be cancelled.")
        claim.deleted_at = utcnow()
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="OPTIONAL_HOLIDAY_CANCELLED",
            entity_type="optional_holiday_claim",
            entity_id=claim.id,
            details={"holiday_id": claim.holiday_id, "employee_id": claim.employee_id},
        )
        self.db.commit()

    def list_claims(self, company_id: uuid.UUID, year: int) -> list[dict[str, Any]]:
        name_of = company_name_formatter(self.db, company_id)
        return [
            {
                "id": c.id,
                "holiday_id": h.id,
                "employee_id": e.id,
                "holiday_name": h.name,
                "holiday_date": h.date,
                "employee_name": name_of(e),
                "created_at": c.created_at,
            }
            for c, h, e in self.repo.claims_for_year(company_id, year)
        ]

    def create_holiday(
        self, company_id: uuid.UUID, data: HolidayCreateRequest, actor: User
    ) -> Holiday:
        self._check_targets(company_id, data)
        try:
            holiday = self.repo.create(company_id=company_id, **data.model_dump())
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="HOLIDAY_CREATED",
                entity_type="holiday",
                entity_id=holiday.id,
                details={
                    "date": holiday.date,
                    "is_optional": holiday.is_optional,
                    "department_id": holiday.applies_to_department_id,
                    "location_id": holiday.applies_to_location_id,
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A holiday already exists on this date.") from exc
        return holiday

    def delete_holiday(self, company_id: uuid.UUID, holiday_id: uuid.UUID, actor: User) -> None:
        holiday = self.repo.get_by_id(holiday_id, company_id)
        if holiday is None:
            raise NotFoundError("Holiday not found.")
        self.repo.soft_delete(holiday)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="HOLIDAY_DELETED",
            entity_type="holiday",
            entity_id=holiday.id,
            details={"date": holiday.date, "department_id": holiday.applies_to_department_id},
        )
        self.db.commit()

    @staticmethod
    def supported_regions() -> dict:
        return COUNTRY_REGIONS_MAP

    @staticmethod
    def preview_regional_holidays(country: str, state: str, year: int) -> list[dict]:
        """The known statutory list for a region. Country and state must be in the
        project's own region list; the year range is checked by the request schema.
        The lists are not independently verified: HR must confirm them against the
        official notification."""
        from app.modules.time_leave.constants import get_regional_statutory_holidays

        country_key = (country or "").strip().upper()
        region = COUNTRY_REGIONS_MAP.get(country_key)
        if region is None:
            raise ValidationError(
                "Unknown country.",
                details={"field": "country", "allowed": sorted(COUNTRY_REGIONS_MAP)},
            )
        states = {s.lower(): s for s in region["states"]}
        canonical_state = states.get((state or "").strip().lower())
        if canonical_state is None:
            raise ValidationError(
                f"Unknown state or region for {country_key}.", details={"field": "state"}
            )
        holidays_data = get_regional_statutory_holidays(
            state=canonical_state, year=year, country=country_key
        )
        if not holidays_data:
            raise ValidationError(
                f"No statutory holidays are known for {canonical_state} ({country_key}) in {year}.",
                details={"field": "year"},
            )
        return holidays_data

    def import_regional_holidays(
        self,
        company_id: uuid.UUID,
        actor: User,
        state: str = "Gujarat",
        year: int = 2026,
        country: str = "IN",
    ) -> tuple[int, list[Holiday]]:
        from datetime import date as dt_date

        holidays_data = self.preview_regional_holidays(country, state, year)

        # Fetch existing active holidays for this company and year to avoid duplicates
        existing_holidays = self.repo.list_by_year(company_id, year)
        existing_company_wide_dates = {
            h.date for h in existing_holidays if h.applies_to_department_id is None
        }

        imported_count = 0
        try:
            for item in holidays_data:
                d = dt_date.fromisoformat(item["date"])
                if d in existing_company_wide_dates:
                    continue

                self.repo.create(
                    company_id=company_id,
                    name=item["name"],
                    date=d,
                    is_optional=item.get("is_optional", False),
                    applies_to_department_id=None,
                )
                existing_company_wide_dates.add(d)
                imported_count += 1

            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="HOLIDAYS_IMPORTED",
                entity_type="holiday",
                details={"count": imported_count, "year": year},
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                "Holidays were changed by another request while importing. Please try again."
            ) from exc
        all_year_holidays = self.repo.list_by_year(company_id, year)
        return imported_count, all_year_holidays


class LeaveTypeService:
    """Routes 58-60 (10.4)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = LeaveTypeRepository(db)
        self.audit = AuditService(db)

    def list_leave_types(
        self, company_id: uuid.UUID, actor: User, include_inactive: bool = False
    ) -> list[LeaveType]:
        """Everyone lists the active types; only HR-level may also ask for the inactive."""
        if include_inactive and actor.role not in HR_LEVEL_ROLES:
            raise ForbiddenError("Only HR can list deactivated leave types.")
        return self.repo.list_all(company_id, only_active=not include_inactive)

    def _conflict_for(
        self, company_id: uuid.UUID, name: str | None, code: str | None, own_id: uuid.UUID | None
    ) -> ConflictError | None:
        if code is not None:
            other = self.repo.get_by_code(company_id, code)
            if other is not None and other.id != own_id:
                return ConflictError("A leave type with this code already exists.")
        if name is not None:
            other = self.repo.get_by_name(company_id, name)
            if other is not None and other.id != own_id:
                return ConflictError("A leave type with this name already exists.")
        return None

    def _check_group(self, company_id: uuid.UUID, group_id: uuid.UUID | None) -> None:
        from app.modules.hr.repository import GroupRepository

        if group_id is not None and GroupRepository(self.db).get(company_id, group_id) is None:
            raise ValidationError("No such group.", details={"field": "group_id"})

    def create_leave_type(
        self, company_id: uuid.UUID, data: LeaveTypeCreateRequest, actor: User
    ) -> LeaveType:
        conflict = self._conflict_for(company_id, data.name, data.code, None)
        if conflict is not None:
            raise conflict
        try:
            self._check_group(company_id, data.group_id)
            leave_type = self.repo.create(company_id=company_id, **data.model_dump())
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LEAVE_TYPE_CREATED",
                entity_type="leave_type",
                entity_id=leave_type.id,
                details={"leave_type_id": leave_type.id},
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A leave type with this name or code already exists.") from exc
        return leave_type

    def update_leave_type(
        self,
        company_id: uuid.UUID,
        leave_type_id: uuid.UUID,
        data: LeaveTypeUpdateRequest,
        actor: User,
    ) -> LeaveType:
        leave_type = self.repo.get_by_id(leave_type_id, company_id)
        if leave_type is None:
            raise NotFoundError("Leave type not found.")

        # Only values that actually differ count as changes (a same-value request is a no-op).
        changes = {
            field: value
            for field, value in data.model_dump(exclude_unset=True).items()
            if getattr(leave_type, field) != value
        }
        if not changes:
            return leave_type

        merged_allowance = changes.get("annual_allowance", leave_type.annual_allowance)
        merged_carry = changes.get("carry_forward_limit", leave_type.carry_forward_limit)
        if merged_carry > merged_allowance:
            raise ValidationError(
                "carry_forward_limit cannot be more than annual_allowance.",
                details={"field": "carry_forward_limit"},
            )
        if changes.get("group_id") is not None:
            self._check_group(company_id, changes["group_id"])
        conflict = self._conflict_for(
            company_id, changes.get("name"), changes.get("code"), leave_type.id
        )
        if conflict is not None:
            raise conflict
        locked = [f for f in ("code", "is_paid") if f in changes]
        if locked and self.repo.has_leaves_or_balances(leave_type.id):
            raise ConflictError(
                "Code and paid/unpaid cannot change once leaves or balances exist for this type.",
                details={"fields": locked},
            )

        deactivated = changes.get("is_active") is False
        other_fields = sorted(f for f in changes if not (f == "is_active" and deactivated))
        try:
            self.repo.update(leave_type, **changes)
            if other_fields:
                self.audit.record(
                    company_id=company_id,
                    actor=actor,
                    action="LEAVE_TYPE_UPDATED",
                    entity_type="leave_type",
                    entity_id=leave_type.id,
                    details={"changed_fields": other_fields},
                )
            if deactivated:
                self.audit.record(
                    company_id=company_id,
                    actor=actor,
                    action="LEAVE_TYPE_DEACTIVATED",
                    entity_type="leave_type",
                    entity_id=leave_type.id,
                    details={"leave_type_id": leave_type.id},
                )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A leave type with this name or code already exists.") from exc
        return leave_type


class LeaveService:
    """Routes 61-66 (10.4): the eight application validations, in order
    (11.3), and balance recompute in the same transaction as the status
    change (11.4)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = LeaveRepository(db)
        self.leave_type_repo = LeaveTypeRepository(db)
        self.balance_repo = LeaveBalanceRepository(db)
        self.holiday_repo = HolidayRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.attendance_repo = AttendanceRepository(db)
        self.settings_repo = CompanySettingsReader(db)
        self.audit = AuditService(db)
        self.notify = NotificationService(db)

    def _leave_year(self, settings_row: CompanySettingsView | None, on_date: date) -> int:
        if settings_row is None or settings_row.leave_year_type == LeaveYearType.calendar:
            return on_date.year
        start_month = settings_row.leave_year_start_month
        return on_date.year if on_date.month >= start_month else on_date.year - 1

    def _weekend_days(self, settings_row: CompanySettingsView | None) -> set[int]:
        return set(settings_row.weekend_days) if settings_row else {6, 7}

    def _balance_year(self, settings_row: CompanySettingsView | None, leave: Leave) -> int:
        """The leave year the leave is charged to: stored when applied for (7.3)."""
        if leave.balance_year is not None:
            return leave.balance_year
        return self._leave_year(settings_row, leave.start_date)

    def _total_days(
        self,
        company_id: uuid.UUID,
        settings_row: CompanySettingsView | None,
        department_id: uuid.UUID | None,
        start_date: date,
        end_date: date,
        is_half_day: bool,
        employee: Any | None = None,
        leave_type: LeaveType | None = None,
    ) -> Decimal:
        """Spec 11.3: dates inclusive, minus weekends (company_settings.
        weekend_days) and the mandatory holidays applying to the employee's
        department. A range with no working day at all is refused (422); a half
        day on a working day counts 0.5."""
        working = self._working_dates(
            company_id, settings_row, department_id, start_date, end_date, employee
        )
        if not working:
            raise ValidationError(
                "There are no working days in this range.", details={"field": "start_date"}
            )
        if is_half_day:
            return Decimal("0.5")
        # 7.2: a location's half-day weekday counts half.
        resolver = WorkCalendarResolver(self.db, company_id, settings_row)
        total = sum((resolver.weight(employee, d) for d in working), Decimal("0"))
        if leave_type is not None and leave_type.sandwich_rule:
            # 7.3: every day off between the first and last leave day counts too.
            between = (working[-1] - working[0]).days + 1 - len(working)
            total += Decimal(between)
        return total

    def _working_dates(
        self,
        company_id: uuid.UUID,
        settings_row: CompanySettingsView | None,
        department_id: uuid.UUID | None,
        start_date: date,
        end_date: date,
        employee: Any | None = None,
    ) -> list[date]:
        kinds = self._day_kinds(
            company_id, settings_row, department_id, start_date, end_date, employee
        )
        return [day for day, kind in kinds.items() if kind == DAY_WORKING]

    def _day_kinds(
        self,
        company_id: uuid.UUID,
        settings_row: CompanySettingsView | None,
        department_id: uuid.UUID | None,
        start_date: date,
        end_date: date,
        employee: Any | None = None,
        calendar: "WorkCalendarResolver | None" = None,
    ) -> dict[date, str]:
        """Package 22 (O47): every date in the range as working, holiday or week off, from
        the one rule working dates use. A holiday wins over a week off for the label."""
        resolver = calendar or WorkCalendarResolver(self.db, company_id, settings_row)
        holidays = {
            h.date
            for h in self.holiday_repo.list_in_range(
                company_id,
                start_date,
                end_date,
                department_id,
                location_id=getattr(employee, "location_id", None),
                employee_id=getattr(employee, "id", None),
            )
        }
        kinds: dict[date, str] = {}
        current = start_date
        while current <= end_date:
            if current in holidays:
                kinds[current] = DAY_HOLIDAY
            elif resolver.is_off(employee, current):
                kinds[current] = DAY_WEEK_OFF
            else:
                kinds[current] = DAY_WORKING
            current += timedelta(days=1)
        return kinds

    def day_kinds(
        self,
        company_id: uuid.UUID,
        department_id: uuid.UUID | None,
        start_date: date,
        end_date: date,
        employee: Any | None = None,
        calendar: "WorkCalendarResolver | None" = None,
    ) -> dict[date, str]:
        """Public for payroll's attendance resolver: :meth:`_day_kinds` with the company's
        settings. ``calendar`` lets a caller resolving many people share one resolver."""
        settings_row = self.settings_repo.get_by_company(company_id)
        return self._day_kinds(
            company_id, settings_row, department_id, start_date, end_date, employee, calendar
        )

    def working_dates(
        self,
        company_id: uuid.UUID,
        department_id: uuid.UUID | None,
        start_date: date,
        end_date: date,
        employee: Any | None = None,
    ) -> list[date]:
        """Public for other modules (payroll): the dates in [start_date, end_date] that are
        neither a day off for the employee (7.2: shift, location calendar or company
        weekend) nor a mandatory holiday of the department."""
        settings_row = self.settings_repo.get_by_company(company_id)
        return self._working_dates(
            company_id, settings_row, department_id, start_date, end_date, employee
        )

    @staticmethod
    def _leave_year_bounds(
        settings_row: CompanySettingsView | None, year: int
    ) -> tuple[date, date]:
        """First and last day of leave year `year`, following the company settings."""
        if settings_row is None or settings_row.leave_year_type == LeaveYearType.calendar:
            return date(year, 1, 1), date(year, 12, 31)
        first = date(year, settings_row.leave_year_start_month, 1)
        return first, date(year + 1, settings_row.leave_year_start_month, 1) - timedelta(days=1)

    def _new_balance_fields(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, leave_type: LeaveType, year: int
    ) -> dict:
        """A new year opens with the unused balance of the year before, up to the
        type's carry-forward limit; an overspent year carries nothing. With no
        row for the year before, nothing is carried."""
        opening = Decimal("0")
        previous = self.balance_repo.get(employee_id, leave_type.id, year - 1)
        if previous is not None:
            unused = max(self._available(previous), Decimal("0"))
            action = leave_type.year_end_action
            if action == "carry_forward":
                opening = unused
            elif action == "encash":
                # 7.3: recorded as encashed days on the closing year; payroll pays them.
                previous.encashed += unused
            elif action == "carry_forward_cap":
                opening = min(unused, leave_type.carry_forward_limit)
            # lapse: nothing carried
        return {
            "company_id": company_id,
            "employee_id": employee_id,
            "leave_type_id": leave_type.id,
            "year": year,
            "opening_balance": opening,
            "allocated": leave_type.annual_allowance,
        }

    def _get_or_allocate_balance(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        leave_type: LeaveType,
        year: int,
        *,
        lock: bool = False,
    ) -> LeaveBalance:
        """Balance is materialized the first time this employee needs this
        leave type in this year (lazy path); seeding by HR creates the same row.
        With `lock=True` the row is held with SELECT ... FOR UPDATE until commit.
        """
        find = self.balance_repo.get_for_update if lock else self.balance_repo.get
        balance = find(employee_id, leave_type.id, year)
        if balance is None:
            balance, _ = self.balance_repo.create_if_missing(
                **self._new_balance_fields(company_id, employee_id, leave_type, year)
            )
            if lock:
                balance = find(employee_id, leave_type.id, year) or balance
        return balance

    def require_available_balance_locked(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        leave_type: LeaveType,
        year: int,
        requested: Decimal,
        *,
        pending_days: Decimal = Decimal("0"),
        on_date: date | None = None,
    ) -> LeaveBalance | None:
        """Locks the balance row and refuses when a paid type cannot cover
        `requested` days, so the balance never goes negative. `pending_days` are
        days already asked for in other pending leaves (apply time). Unpaid types
        have no balance and no check. Called at apply and again at approval, in the
        same transaction as the deduction."""
        if not leave_type.is_paid:
            return None
        balance = self._get_or_allocate_balance(
            company_id, employee_id, leave_type, year, lock=True
        )
        settings_row = self.settings_repo.get_by_company(company_id)
        from app.core.timezone import company_today

        on = on_date or company_today(self.db, company_id, now=utcnow())
        available = self._spendable(balance, leave_type, settings_row, on) - pending_days
        if available < requested:
            raise InsufficientLeaveBalanceError(available=available, requested=requested)
        return balance

    def current_leave_year(self, company_id: uuid.UUID) -> int:
        from app.core.timezone import company_today

        return self._leave_year(
            self.settings_repo.get_by_company(company_id),
            company_today(self.db, company_id, now=utcnow()),
        )

    @staticmethod
    def _available(balance: LeaveBalance) -> Decimal:
        return balance.opening_balance + balance.allocated - balance.used - balance.encashed

    def _spendable(
        self,
        balance: LeaveBalance,
        leave_type: LeaveType,
        settings_row: CompanySettingsView | None,
        on_date: date,
    ) -> Decimal:
        """What can still be taken on `on_date` under the type's leave policy (7.3):
        monthly accrual counts a twelfth of the allowance for each month of the leave year
        begun by `on_date` (nearest half day); carried-forward days past their expiry
        count only as far as they were used; the negative-balance allowance is added.
        With the default policy this is exactly ``_available``."""
        year_start, _ = self._leave_year_bounds(settings_row, balance.year)
        allocated = balance.allocated
        if leave_type.accrual == "monthly":
            months = (on_date.year - year_start.year) * 12 + on_date.month - year_start.month + 1
            months = max(0, min(12, months))
            share = (balance.allocated * months / Decimal(12) * 2).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            ) / 2
            allocated = min(balance.allocated, share)
        opening = balance.opening_balance
        if leave_type.carry_expiry_months:
            m = year_start.month - 1 + leave_type.carry_expiry_months
            expires = date(year_start.year + m // 12, m % 12 + 1, 1)
            if on_date >= expires:
                opening = min(opening, balance.used)
        return (
            opening
            + allocated
            - balance.used
            - balance.encashed
            + leave_type.negative_balance_limit
        )

    def apply_leave(
        self, company_id: uuid.UUID, data: LeaveApplyRequest, current_user: User
    ) -> Leave:
        """Route 62. Every validation in 11.3, in order — the first failure
        wins."""
        name_of = company_name_formatter(self.db, company_id)
        target_employee_id = data.employee_id
        if target_employee_id is None:
            caller_employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
            if caller_employee is None:
                raise NotFoundError("You do not have an employee record.")
            target_employee_id = caller_employee.id

        # 1. The employee exists, is active, and belongs to the caller's company.
        employee = self.employee_repo.get_by_id(target_employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")

        # 2. The caller is that employee, HR, or that employee's manager.
        is_hr = current_user.role in HR_LEVEL_ROLES
        is_own = employee.user_id == current_user.id
        is_manager = False
        if current_user.role == UserRole.manager:
            caller_employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
            is_manager = (
                caller_employee is not None and employee.reporting_manager_id == caller_employee.id
            )
        if not (is_hr or is_own or is_manager):
            raise ForbiddenError(
                "You do not have permission to apply for leave on behalf of this employee."
            )

        # Everything below checks and then writes this employee's leaves: hold the employee
        # row so two simultaneous applications are handled one after the other.
        self.repo.lock_employee(employee.id)

        # 3. end_date >= start_date.
        if data.end_date < data.start_date:
            raise LeaveValidationError(
                "end_date must be on or after start_date.", details={"field": "end_date"}
            )

        # 4. leave_type_id exists, belongs to this company, and is active.
        leave_type = self.leave_type_repo.get_by_id(data.leave_type_id, company_id)
        if leave_type is None or not leave_type.is_active:
            raise NotFoundError("Leave type not found.")

        # 5. start_date >= today, unless the caller is HR (may back-date; audited).
        from app.core.timezone import company_today
        from app.modules.identity.service import SettingsService

        leave_settings = SettingsService(self.db)
        today = company_today(self.db, company_id, now=utcnow())
        back_dated = data.start_date < today
        # Box 7 `leave.backdate_days`: how far back an employee may apply (0 = not at all).
        backdate = int(str(leave_settings.value_for(company_id, "leave.backdate_days", employee)))
        if back_dated and not is_hr and data.start_date < today - timedelta(days=backdate):
            raise LeaveValidationError(
                "Cannot apply for leave in the past."
                if backdate == 0
                else f"Leave can be applied for at most {backdate} days back.",
                details={"field": "start_date"},
            )

        # 5b. Employees on active notice period (resignation submitted or pending separation)
        # cannot apply for leave unless HR approves/overrides. If resignation is approved with
        # a last working date, leave cannot start after that last working date.
        if not is_hr and (
            getattr(employee, "pending_separation", False)
            or (
                hasattr(employee, "resignation_status")
                and employee.resignation_status == ResignationStatus.submitted
            )
        ):
            raise ValidationError(
                "Leaves cannot be applied while on notice period / active resignation.",
                details={"field": "resignation_status"},
            )

        # 5c. Nothing may start after an approved last working date.
        if (
            employee.resignation_status == ResignationStatus.approved
            and employee.last_working_date is not None
            and data.start_date > employee.last_working_date
        ):
            raise ValidationError(
                "The leave starts after the approved last working date.",
                details={"field": "start_date"},
            )

        # 5b2. 7.3: a leave type kept for a group is only for its members.
        if leave_type.group_id is not None:
            from app.modules.hr.service import GroupService

            if not GroupService(self.db).is_member(company_id, leave_type.group_id, employee.id):
                raise ValidationError(
                    "This leave type is not available to you.",
                    details={"field": "leave_type_id"},
                )

        # 5c. A half day is one date; a leave stays inside one leave year.
        if (
            data.is_half_day
            and str(leave_settings.value_for(company_id, "leave.half_day", employee))
            == "not_allowed"
        ):
            raise ValidationError(
                "Your company takes leave in whole days only.",
                details={"field": "is_half_day"},
            )
        if data.is_half_day and data.start_date != data.end_date:
            raise ValidationError(
                "A half day leave can only be for a single date.",
                details={"field": "is_half_day"},
            )
        if data.is_half_day and data.half_day_session is None:
            raise ValidationError(
                "Choose the first half or the second half for a half day leave.",
                details={"field": "half_day_session"},
            )
        half_day_session = data.half_day_session if data.is_half_day else None
        settings_row = self.settings_repo.get_by_company(company_id)
        if self._leave_year(settings_row, data.start_date) != self._leave_year(
            settings_row, data.end_date
        ):
            raise ValidationError(
                "A leave cannot cross a leave year; apply for each leave year separately.",
                details={"field": "end_date"},
            )

        # 5d. Balances are allocated one leave year at a time, so a leave in a
        # later year has nothing to deduct from and used to be approved against
        # no balance at all. New year, new balance: apply when that year opens.
        current_leave_year = self._leave_year(settings_row, today)
        requested_leave_year = self._leave_year(settings_row, data.start_date)
        if requested_leave_year > current_leave_year:
            raise LeaveValidationError(
                f"Leave for {requested_leave_year} cannot be applied for yet: "
                f"balances are allocated per leave year. Apply once the "
                f"{requested_leave_year} leave year has started.",
                details={"field": "start_date", "leave_year": requested_leave_year},
            )

        total_days = self._total_days(
            company_id,
            settings_row,
            employee.department_id,
            data.start_date,
            data.end_date,
            data.is_half_day,
            employee,
            leave_type,
        )

        # 6. max_consecutive_days on the leave type is not exceeded.
        if (
            leave_type.max_consecutive_days is not None
            and total_days > leave_type.max_consecutive_days
        ):
            raise LeaveValidationError(
                f"This leave type allows at most {leave_type.max_consecutive_days} "
                "consecutive day(s).",
                details={
                    "field": "end_date",
                    "max_consecutive_days": leave_type.max_consecutive_days,
                },
            )

        # 7. No overlap with an existing pending/approved leave for this employee.
        overlapping = self.repo.get_overlapping(
            company_id=company_id,
            employee_id=employee.id,
            start_date=data.start_date,
            end_date=data.end_date,
        )
        if overlapping:
            conflicts = [
                {
                    "id": str(o.id),
                    "start_date": o.start_date.isoformat(),
                    "end_date": o.end_date.isoformat(),
                }
                for o in overlapping
            ]
            raise LeaveOverlapError(conflicts)

        # 8. Sufficient balance for the year, counting the days already pending, unless the
        # leave type is unpaid (LOP).
        leave_year = self._leave_year(settings_row, data.start_date)
        year_start, year_end = self._leave_year_bounds(settings_row, leave_year)
        pending_days = self.repo.sum_pending_days(
            company_id, employee.id, leave_type.id, year_start, year_end
        )
        self.require_available_balance_locked(
            company_id,
            employee.id,
            leave_type,
            leave_year,
            total_days,
            pending_days=pending_days,
            on_date=data.start_date,
        )

        # Only an owner's own leave, or a leave type that needs no approval, is approved at once.
        auto_approve = (not leave_type.requires_approval) or (
            current_user.role == UserRole.owner and is_own
        )

        leave = self.repo.create(
            company_id=company_id,
            employee_id=employee.id,
            leave_type_id=leave_type.id,
            start_date=data.start_date,
            end_date=data.end_date,
            total_days=total_days,
            is_half_day=data.is_half_day,
            half_day_session=half_day_session,
            reason=data.reason,
            status=LeaveStatus.pending,
            balance_year=leave_year,
        )
        applied_details: dict[str, object] = {
            "employee_id": employee.id,
            "leave_type_id": leave_type.id,
            "start_date": leave.start_date,
            "end_date": leave.end_date,
            "days": str(total_days),
        }
        if back_dated:
            applied_details["back_dated"] = True
        self.audit.record(
            company_id=company_id,
            actor=current_user,
            action="LEAVE_APPLIED",
            entity_type="leave",
            entity_id=leave.id,
            details=applied_details,
        )

        if not auto_approve:
            from app.modules.platform.service import ApprovalEngine

            ApprovalEngine(self.db).start(company_id, "leave", leave.id, employee)
        if auto_approve:
            self._approve_leave(
                company_id, leave, employee, leave_type, settings_row, current_user, auto=True
            )
        elif employee.reporting_manager_id:
            # Notify manager if present
            mgr = self.employee_repo.get_by_id_any_status(employee.reporting_manager_id, company_id)
            if mgr and mgr.user_id:
                emp_name = name_of(employee)
                lt_name = leave_type.name if leave_type else "Leave"
                message_text = (
                    f"{emp_name} requested {total_days} day(s) {lt_name} "
                    f"from {data.start_date} to {data.end_date}."
                )
                self.notify.notify(
                    company_id=company_id,
                    user_id=mgr.user_id,
                    type="leave_requested",
                    title="New Leave Request",
                    message=message_text,
                    action_url="/leaves",
                    entity_type="leave",
                    entity_id=leave.id,
                )

        self.db.commit()
        if auto_approve:
            DashboardService.invalidate_company_dashboards(company_id)
        return leave

    def _approve_leave(
        self,
        company_id: uuid.UUID,
        leave: Leave,
        employee: Employee,
        leave_type: LeaveType,
        settings_row: CompanySettingsView | None,
        actor: User,
        *,
        auto: bool,
    ) -> None:
        """The one approval path (manual and automatic): refuse over a real punch, re-check
        the balance under a row lock, deduct, write on_leave days, audit. The caller commits."""
        working = self._working_dates(
            company_id,
            settings_row,
            employee.department_id,
            leave.start_date,
            leave.end_date,
            employee,
        )
        punched = [
            d
            for d in self.attendance_repo.list_real_punch_dates(
                company_id, employee.id, leave.start_date, leave.end_date
            )
            if d in set(working)
        ]
        if punched:
            raise ConflictError(
                "The leave cannot be approved: there is attendance on "
                + ", ".join(d.isoformat() for d in punched)
                + ".",
                details={"dates": [d.isoformat() for d in punched]},
            )
        if leave_type.is_paid:
            balance = self.require_available_balance_locked(
                company_id,
                employee.id,
                leave_type,
                self._balance_year(settings_row, leave),
                leave.total_days,
                on_date=leave.start_date,
            )
            assert balance is not None
            self.balance_repo.update(balance, used=balance.used + leave.total_days)
        self.repo.update(
            leave, status=LeaveStatus.approved, approved_by=actor.id, approved_at=utcnow()
        )
        self._write_attendance_for_leave(company_id, settings_row, employee, leave)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="LEAVE_APPROVED",
            entity_type="leave",
            entity_id=leave.id,
            details={
                "employee_id": employee.id,
                "leave_type_id": leave.leave_type_id,
                "start_date": leave.start_date,
                "end_date": leave.end_date,
                "days": str(leave.total_days),
                "auto_approved": auto,
            },
        )

    def _assert_can_view(self, company_id: uuid.UUID, employee, current_user: User) -> None:
        if current_user.role in HR_LEVEL_ROLES:
            return
        if employee is not None and employee.user_id == current_user.id:
            return
        if current_user.role == UserRole.manager and employee is not None:
            caller_employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
            if caller_employee is not None and employee.reporting_manager_id == caller_employee.id:
                return
        raise ForbiddenError("You do not have permission to view this leave.")

    def get_leave(self, company_id: uuid.UUID, leave_id: uuid.UUID, current_user: User) -> Leave:
        """Route 63: Own, Mgr, HR."""
        leave = self.repo.get_by_id(leave_id, company_id)
        if leave is None:
            raise NotFoundError("Leave not found.")
        employee = self.employee_repo.get_by_id_any_status(leave.employee_id, company_id)
        self._assert_can_view(company_id, employee, current_user)
        return leave

    def list_leaves(
        self,
        company_id: uuid.UUID,
        current_user: User,
        *,
        employee_id: uuid.UUID | None,
        status: LeaveStatus | None,
        leave_type_id: uuid.UUID | None,
        date_from: date | None,
        date_to: date | None,
        page_params: PageParams,
    ) -> tuple[list[Leave], int, int]:
        """Route 61: scoped by role, the same shape as attendance's list."""
        allowed: list[uuid.UUID] | None
        if current_user.role in _SEES_EVERYONE:
            allowed = None
        else:
            caller_employee = self.employee_repo.get_by_user_id(company_id, current_user.id)
            if caller_employee is None:
                return [], 0, 0
            if current_user.role == UserRole.manager:
                allowed = self.employee_repo.list_direct_report_ids(company_id, caller_employee.id)
            else:
                allowed = [caller_employee.id]
            from app.modules.hr.service import DepartmentService

            # WP39: plus the department a head (or deputy) runs, when the company allows it.
            seen = DepartmentService(self.db).visible_employee_ids(company_id, caller_employee.id)
            allowed = allowed + sorted(seen - set(allowed))
        if allowed is not None:
            if not allowed:
                return [], 0, 0
            if employee_id is not None and employee_id not in allowed:
                return [], 0, 0
        return self.repo.list_leaves(
            company_id=company_id,
            allowed_employee_ids=allowed,
            employee_id=employee_id,
            status=status,
            leave_type_id=leave_type_id,
            date_from=date_from,
            date_to=date_to,
            page_params=page_params,
        )

    def _write_attendance_for_leave(
        self,
        company_id: uuid.UUID,
        settings_row: CompanySettingsView | None,
        employee,
        leave: Leave,
    ) -> None:
        resolver = WorkCalendarResolver(self.db, company_id, settings_row)
        holidays = {
            h.date
            for h in self.holiday_repo.list_in_range(
                company_id,
                leave.start_date,
                leave.end_date,
                employee.department_id,
                location_id=employee.location_id,
                employee_id=employee.id,
            )
        }
        current = leave.start_date
        while current <= leave.end_date:
            if not resolver.is_off(employee, current) and current not in holidays:
                self.attendance_repo.upsert_for_leave(
                    company_id=company_id,
                    employee_id=employee.id,
                    on_date=current,
                    status=AttendanceStatus.on_leave,
                )
            current += timedelta(days=1)

    def _reverse_attendance_for_leave(self, company_id: uuid.UUID, employee, leave: Leave) -> None:
        """Undoes exactly what approval wrote: soft-deletes the `on_leave`,
        `source=system` rows the upsert created. A day the employee had
        already marked for real (present/wfh, source=web) before approval,
        if any, was overwritten by the upsert and cannot be recovered — the
        schema keeps no history of what a row was before an upsert; this is
        the only reversal the current data model supports."""
        current = leave.start_date
        while current <= leave.end_date:
            record = self.attendance_repo.get_by_employee_and_date(company_id, employee.id, current)
            if (
                record is not None
                and record.source == AttendanceSource.system
                and record.status == AttendanceStatus.on_leave
            ):
                self.attendance_repo.soft_delete(record)
            current += timedelta(days=1)

    def decide_leave(
        self, company_id: uuid.UUID, leave_id: uuid.UUID, data: LeaveDecisionRequest, actor: User
    ) -> Leave:
        """Route 64: Mgr (own reports only), HR. Approval auto-marks
        attendance and recomputes the balance inside the same transaction
        as the status change (11.4) — one commit, at the end."""
        require_may_attempt_decision(actor)
        leave = self.repo.get_for_update(leave_id, company_id)
        if leave is None:
            _plain_employee_not_found(actor)
            raise NotFoundError("Leave not found.")
        employee = self.employee_repo.get_by_id_any_status(leave.employee_id, company_id)
        if employee is None:
            _plain_employee_not_found(actor)
            raise NotFoundError("Employee for this leave request not found.")
        approval = approval_request_for(
            self.db,
            company_id,
            "leave",
            leave.id,
            employee,
            pending=leave.status == LeaveStatus.pending,
        )
        require_engine_authority(self.db, actor, employee, approval)

        if leave.status != LeaveStatus.pending:
            raise ConflictError(f"Leave is not pending (current status: {leave.status.value}).")

        rejection_reason = (data.rejection_reason or "").strip()
        if data.status == "rejected" and not rejection_reason:
            raise ValidationError(
                "A rejection reason of 1 to 500 characters is required.",
                details={"field": "rejection_reason"},
            )
        from app.modules.platform.service import ApprovalEngine, ApprovalOutcome

        assert approval is not None
        outcome = ApprovalEngine(self.db).decide(
            actor, approval, data.status == "approved", rejection_reason or None
        )
        if outcome == ApprovalOutcome.ADVANCED:
            # Approved at this level of a multi-level flow: the next approver decides.
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LEAVE_APPROVAL_ADVANCED",
                entity_type="leave",
                entity_id=leave.id,
                details={"employee_id": employee.id, "level": approval.current_level},
            )
            self.db.commit()
            return leave

        if data.status == "approved":
            leave_type = self.leave_type_repo.get_by_id(leave.leave_type_id, company_id)
            if leave_type is None:
                raise NotFoundError("Leave type not found.")
            settings_row = self.settings_repo.get_by_company(company_id)
            self._approve_leave(
                company_id, leave, employee, leave_type, settings_row, actor, auto=False
            )
            if employee.user_id is not None:
                self.notify.notify(
                    company_id=company_id,
                    user_id=employee.user_id,
                    type="leave_approved",
                    title="Leave approved",
                    message=f"Your leave from {leave.start_date} to {leave.end_date} was approved.",
                    entity_type="leave",
                    entity_id=leave.id,
                    action_url="/leaves",
                )
            self._send_leave_decision_email(
                employee, leave, status="approved", rejection_reason=None
            )
        else:
            if not rejection_reason:
                raise ValidationError(
                    "A rejection reason of 1 to 500 characters is required.",
                    details={"field": "rejection_reason"},
                )
            self.repo.update(leave, status=LeaveStatus.rejected, rejection_reason=rejection_reason)
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LEAVE_REJECTED",
                entity_type="leave",
                entity_id=leave.id,
                details={
                    "employee_id": employee.id,
                    "leave_type_id": leave.leave_type_id,
                    "start_date": leave.start_date,
                    "end_date": leave.end_date,
                    "days": str(leave.total_days),
                },
            )
            if employee.user_id is not None:
                self.notify.notify(
                    company_id=company_id,
                    user_id=employee.user_id,
                    type="leave_rejected",
                    title="Leave rejected",
                    message=f"Your leave from {leave.start_date} to {leave.end_date} was rejected: "
                    f"{rejection_reason}",
                    entity_type="leave",
                    entity_id=leave.id,
                    action_url="/leaves",
                )
            self._send_leave_decision_email(
                employee, leave, status="rejected", rejection_reason=rejection_reason
            )

        self.db.commit()
        if data.status == "approved":
            # Spec 11.10's literal wording: "on attendance mark, leave approval, and employee
            # create/deactivate" — approval only, not rejection.
            DashboardService.invalidate_company_dashboards(company_id)
        return leave

    def _send_leave_decision_email(
        self, employee, leave: Leave, *, status: str, rejection_reason: str | None
    ) -> None:
        """Matches the in-app notification above (Spec 11.10) — sent to the
        employee's work email, unlike the pre-activation invitation email,
        since deciding a leave only happens after the employee already has
        a working account (or, for HR applying on someone's behalf, is at
        least reachable at their work address either way)."""
        from app.modules.identity.repository import CompanyRepository
        from app.modules.platform.service import NotificationRegistry, TemplateService

        decision = status if status in ("approved", "cancelled") else "rejected"
        if not NotificationRegistry(self.db).enabled(
            leave.company_id, f"leave_{decision}", "employee", "email"
        ):
            return
        company = CompanyRepository(self.db).get_by_id(leave.company_id)
        fmt_date = company_date_formatter(self.db, leave.company_id)
        subject, text_body, html_body = TemplateService(self.db).render(
            leave.company_id,
            "leave.decision",
            {
                "employee.first_name": employee.first_name,
                "company.name": company.name if company else "",
                "leave.decision": decision,
                "leave.start_date": fmt_date(leave.start_date),
                "leave.end_date": fmt_date(leave.end_date),
                "leave.rejection_reason": rejection_reason or "",
            },
            fallback=lambda: leave_decision_email(
                first_name=employee.first_name,
                status=status,
                start_date=fmt_date(leave.start_date),
                end_date=fmt_date(leave.end_date),
                rejection_reason=rejection_reason,
            ),
        )
        send_email_task.delay(
            to=employee.email, subject=subject, text_body=text_body, html_body=html_body
        )

    def cancel_leave(self, company_id: uuid.UUID, leave_id: uuid.UUID, actor: User) -> Leave:
        """Route 65: the employee cancels their own **pending** leave; HR
        may additionally cancel an **approved** leave, reversing the
        attendance rows and restoring the balance (11.3)."""
        leave = self.repo.get_for_update(leave_id, company_id)
        if leave is None:
            raise NotFoundError("Leave not found.")
        employee = self.employee_repo.get_by_id_any_status(leave.employee_id, company_id)
        is_hr = actor.role in HR_LEVEL_ROLES
        is_own = employee is not None and employee.user_id == actor.id
        if not (is_hr or is_own):
            raise ForbiddenError("You do not have permission to cancel this leave.")

        previous_status = leave.status
        if leave.status == LeaveStatus.pending:
            self.repo.update(leave, status=LeaveStatus.cancelled)
            from app.modules.platform.repository import ApprovalRepository
            from app.modules.platform.service import ApprovalEngine

            approval = ApprovalRepository(self.db).get_for_entity(
                company_id, "leave", leave.id, lock=True
            )
            if approval is not None:
                ApprovalEngine(self.db).cancel(approval, actor.id)
        elif leave.status == LeaveStatus.approved:
            if not is_hr:
                raise ForbiddenError("Only HR may cancel an approved leave.")
            assert employee is not None
            settings_row = self.settings_repo.get_by_company(company_id)
            self._reverse_attendance_for_leave(company_id, employee, leave)
            leave_type = self.leave_type_repo.get_by_id(leave.leave_type_id, company_id)
            if leave_type is not None and leave_type.is_paid:
                year = self._balance_year(settings_row, leave)
                balance = self.balance_repo.get_for_update(employee.id, leave_type.id, year)
                if balance is not None:
                    self.balance_repo.update(
                        balance, used=max(balance.used - leave.total_days, Decimal("0"))
                    )
            self.repo.update(leave, status=LeaveStatus.cancelled)
        else:
            raise ConflictError(f"Cannot cancel a leave that is {leave.status.value}.")

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="LEAVE_CANCELLED",
            entity_type="leave",
            entity_id=leave.id,
            details={
                "employee_id": leave.employee_id,
                "leave_type_id": leave.leave_type_id,
                "start_date": leave.start_date,
                "end_date": leave.end_date,
                "days": str(leave.total_days),
                "previous_status": previous_status.value,
            },
        )
        if employee is not None:
            if employee.user_id is not None:
                self.notify.notify(
                    company_id=company_id,
                    user_id=employee.user_id,
                    type="leave_cancelled",
                    title="Leave cancelled",
                    message=(
                        f"Your leave from {leave.start_date} to {leave.end_date} "
                        "has been cancelled."
                    ),
                    entity_type="leave",
                    entity_id=leave.id,
                    action_url="/leaves",
                )
            self._send_leave_decision_email(
                employee, leave, status="cancelled", rejection_reason=None
            )
        self.db.commit()
        if previous_status == LeaveStatus.approved:
            DashboardService.invalidate_company_dashboards(company_id)
        return leave

    def get_balance(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        year: int | None,
        current_user: User,
    ) -> list[tuple[LeaveBalance, str]]:
        """Route 66: the employee, their direct manager (read only), HR-level.
        Another company's employee is the same 404 as a missing one, for every
        role including super_admin. `year` defaults to the company's current
        leave year. Returns (balance, leave_type_name) pairs."""
        employee = self.employee_repo.get_by_id(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        is_hr = current_user.role in HR_LEVEL_ROLES
        is_own = employee.user_id == current_user.id
        is_manager = False
        if current_user.role == UserRole.manager:
            caller = self.employee_repo.get_by_user_id(company_id, current_user.id)
            is_manager = caller is not None and employee.reporting_manager_id == caller.id
        if not (is_hr or is_own or is_manager):
            raise ForbiddenError("You do not have permission to view this balance.")

        target_year = year if year is not None else self.current_leave_year(company_id)
        balances = self.balance_repo.list_for_employee_year(employee_id, target_year)
        leave_type_names = {lt.id: lt.name for lt in self.leave_type_repo.list_all(company_id)}
        return [(b, leave_type_names.get(b.leave_type_id, "Unknown")) for b in balances]

    def allocate_balances_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, year: int | None, actor: User
    ) -> list[tuple["LeaveBalance", str]]:
        """HR-callable batch seeding: creates a LeaveBalance row for every active
        leave type the company has configured, for the given employee and year
        (default: the current leave year). Skips types that already have a row, so
        repeating it changes nothing. Returns all (balance, type_name) pairs
        after seeding, including pre-existing ones.
        """
        employee = self.employee_repo.get_by_id(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        target_year = year if year is not None else self.current_leave_year(company_id)

        all_types = self.leave_type_repo.list_all(company_id)
        created = 0
        for lt in (t for t in all_types if t.is_active):
            if self.balance_repo.get(employee_id, lt.id, target_year) is None:
                _, was_created = self.balance_repo.create_if_missing(
                    **self._new_balance_fields(company_id, employee_id, lt, target_year)
                )
                created += int(was_created)

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="LEAVE_BALANCES_SEEDED",
            entity_type="leave_balance",
            entity_id=employee_id,
            details={"employee_id": employee_id, "year": target_year, "created_count": created},
        )
        self.db.commit()
        balances = self.balance_repo.list_for_employee_year(employee_id, target_year)
        type_name_map = {lt.id: lt.name for lt in all_types}
        return [(b, type_name_map.get(b.leave_type_id, "Unknown")) for b in balances]


# --- Attendance policies (phase 7, package 7.1) ---

_POLICY_FIELDS = (
    "name",
    "group_id",
    "employee_id",
    "department_id",
    "designation_id",
    "grade_id",
    "location_id",
    "user_role",
    "priority",
    "late_grace_minutes",
    "late_marks_per_penalty",
    "late_penalty_days",
    "short_marks_per_penalty",
    "short_penalty_days",
    "missed_punch_penalty_days",
    "deduct_leave_type_id",
)
_POLICY_TARGETS = (
    "employee_id",
    "department_id",
    "designation_id",
    "grade_id",
    "location_id",
    "user_role",
    "group_id",
)


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


class AttendancePolicyService:
    """Attendance policies (phase 7, package 7.1): named rule sets attached to groups,
    and the monthly settlement that turns late marks, short days and missed punches into
    penalties: leave deducted from a chosen type first, the rest loss of pay."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = AttendancePolicyRepository(db)
        self.audit = AuditService(db)

    # --- policies ---

    def list_policies(self, company_id: uuid.UUID) -> list[AttendancePolicy]:
        return self.repo.list_policies(company_id)

    def _check(self, company_id: uuid.UUID, data: Any, exclude: uuid.UUID | None) -> None:
        from app.modules.hr.models import Designation, Grade
        from app.modules.hr.repository import (
            DepartmentRepository,
            EmployeeRepository,
            GroupRepository,
            PeopleListRepository,
        )
        from app.modules.identity.repository import CompanyLocationRepository

        if self.repo.name_taken(company_id, data.name, exclude):
            raise ConflictError("A policy with this name already exists.")
        lists = PeopleListRepository(self.db)
        lookups: dict[str, tuple[str, Any]] = {
            "group_id": ("group", lambda i: GroupRepository(self.db).get(company_id, i)),
            "employee_id": (
                "employee",
                lambda i: EmployeeRepository(self.db).get_by_id(i, company_id),
            ),
            "department_id": (
                "department",
                lambda i: DepartmentRepository(self.db).get_by_id(i, company_id),
            ),
            "designation_id": ("designation", lambda i: lists.get(Designation, company_id, i)),
            "grade_id": ("level", lambda i: lists.get(Grade, company_id, i)),
            "location_id": (
                "location",
                lambda i: CompanyLocationRepository(self.db).get_by_id(i, company_id),
            ),
        }
        for field, (label, find) in lookups.items():
            value = getattr(data, field)
            if value is not None and find(value) is None:
                raise ValidationError(f"No such {label}.", details={"field": field})
        if data.deduct_leave_type_id is not None:
            leave_type = LeaveTypeRepository(self.db).get_by_id(
                data.deduct_leave_type_id, company_id
            )
            if leave_type is None or not leave_type.is_active:
                raise ValidationError(
                    "No such leave type.", details={"field": "deduct_leave_type_id"}
                )
        targets = {field: getattr(data, field) for field in _POLICY_TARGETS}
        if self.repo.target_taken(company_id, targets, exclude):
            raise ConflictError(
                "Another policy already applies to exactly this. Each one can have only one "
                "policy: edit that policy instead.",
                details={"field": next((f for f, v in targets.items() if v is not None), None)},
            )

    def create(self, actor: User, data: Any) -> AttendancePolicy:
        self._check(actor.company_id, data, None)
        row = AttendancePolicy(company_id=actor.company_id, **data.model_dump())
        self.repo.add(row)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="ATTENDANCE_POLICY_CREATED",
            entity_type="attendance_policy",
            entity_id=row.id,
            details={"name": row.name},
        )
        self.db.commit()
        return row

    def update(self, actor: User, policy_id: uuid.UUID, data: Any) -> AttendancePolicy:
        row = self.repo.get(actor.company_id, policy_id)
        if row is None:
            raise NotFoundError("Attendance policy not found.")
        self._check(actor.company_id, data, row.id)
        for field in _POLICY_FIELDS:
            setattr(row, field, getattr(data, field))
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="ATTENDANCE_POLICY_UPDATED",
            entity_type="attendance_policy",
            entity_id=row.id,
            details={"name": row.name},
        )
        self.db.commit()
        return row

    def delete(self, actor: User, policy_id: uuid.UUID) -> None:
        row = self.repo.get(actor.company_id, policy_id)
        if row is None:
            raise NotFoundError("Attendance policy not found.")
        row.deleted_at = utcnow()
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="ATTENDANCE_POLICY_DELETED",
            entity_type="attendance_policy",
            entity_id=row.id,
            details={"name": row.name},
        )
        self.db.commit()

    # --- who gets which policy ---

    def policy_for(
        self,
        company_id: uuid.UUID,
        employee: Employee,
        policies: list[AttendancePolicy],
        members: dict[uuid.UUID, set[uuid.UUID]],
        roles: dict[uuid.UUID, str],
    ) -> AttendancePolicy | None:
        """Exactly one policy per employee. ``policies`` come ordered by
        :meth:`AttendancePolicyRepository.list_policies`: a policy naming the person
        first, then targeted policies by priority, the everyone-policy last. The first
        one that matches the employee wins."""
        from app.modules.hr.service import GroupService

        role = roles.get(employee.user_id) if employee.user_id is not None else None
        for policy in policies:
            if policy.employee_id is not None:
                if policy.employee_id == employee.id:
                    return policy
            elif policy.department_id is not None:
                if policy.department_id == employee.department_id:
                    return policy
            elif policy.designation_id is not None:
                if policy.designation_id == employee.designation_id:
                    return policy
            elif policy.grade_id is not None:
                if policy.grade_id == employee.grade_id:
                    return policy
            elif policy.location_id is not None:
                if policy.location_id == employee.location_id:
                    return policy
            elif policy.user_role is not None:
                if policy.user_role == role:
                    return policy
            elif policy.group_id is not None:
                if policy.group_id not in members:
                    members[policy.group_id] = GroupService(self.db).member_ids(
                        company_id, policy.group_id
                    )
                if employee.id in members[policy.group_id]:
                    return policy
            else:
                return policy
        return None

    # --- the monthly settlement ---

    def evaluate(
        self,
        company_id: uuid.UUID,
        employee: Employee,
        policy: AttendancePolicy,
        start: date,
        end: date,
        full_day_hours: Decimal,
        tz: Any,
    ) -> list[tuple[str, list[date], Decimal]]:
        """(kind, dates marked, penalty days) for each rule that costs something."""
        shifts = ShiftResolver(self.db, company_id)
        late: list[date] = []
        short: list[date] = []
        missed: list[date] = []
        for row in sorted(
            self.repo.attendance_between(company_id, employee.id, start, end), key=lambda r: r.date
        ):
            if row.status == AttendanceStatus.mispunch:
                missed.append(row.date)
                continue
            if (
                policy.late_marks_per_penalty
                and row.check_in is not None
                and row.status in (AttendanceStatus.present, AttendanceStatus.half_day)
            ):
                late_shift = shifts.shift_on(employee, row.date)
                if late_shift is not None:
                    local = row.check_in.astimezone(tz)
                    starts = datetime.combine(local.date(), late_shift.start_time, tzinfo=tz)
                    if local > starts + timedelta(minutes=policy.late_grace_minutes):
                        late.append(row.date)
            if policy.short_marks_per_penalty and row.status == AttendanceStatus.present:
                hours = row.worked_hours if row.worked_hours is not None else row.hours_worked
                if hours is not None and hours < full_day_hours:
                    short.append(row.date)
        out: list[tuple[str, list[date], Decimal]] = []
        if policy.late_marks_per_penalty and policy.late_penalty_days:
            days = policy.late_penalty_days * (len(late) // policy.late_marks_per_penalty)
            if days:
                out.append(("late", late, days))
        if policy.short_marks_per_penalty and policy.short_penalty_days:
            days = policy.short_penalty_days * (len(short) // policy.short_marks_per_penalty)
            if days:
                out.append(("short_hours", short, days))
        if policy.missed_punch_penalty_days and missed:
            out.append(("missed_punch", missed, policy.missed_punch_penalty_days * len(missed)))
        return out

    def settle(self, actor: User, year: int, month: int) -> dict[str, Any]:
        """Compute the month's penalties for every active employee and apply them. Settling
        again first gives back the leave the last settlement took. Refused once the month's
        regular payroll is paid (unless HR unlocked its attendance)."""
        from zoneinfo import ZoneInfo

        from app.modules.identity.service import SettingsService

        company_id = actor.company_id
        start, end = _month_bounds(year, month)
        AttendanceService(self.db)._check_attendance_not_payroll_locked(company_id, start)
        settings_values = SettingsService(self.db)
        tz = ZoneInfo(settings_values.value(company_id, "locale.timezone"))
        leave = LeaveService(self.db)
        settings_row = leave.settings_repo.get_by_company(company_id)
        leave_year = leave._leave_year(settings_row, end)

        for old in self.repo.penalties(company_id, start):
            if old.leave_type_id is not None and old.leave_days:
                balance = leave.balance_repo.get_for_update(
                    old.employee_id, old.leave_type_id, leave_year
                )
                if balance is not None:
                    balance.used -= old.leave_days
            self.repo.delete_penalty(old)
        self.db.flush()

        policies = self.repo.list_policies(company_id)
        members: dict[uuid.UUID, set[uuid.UUID]] = {}
        leave_types = LeaveTypeRepository(self.db)
        created: list[AttendancePenalty] = []
        employees = self.repo.active_employees(company_id) if policies else []
        roles = self.repo.roles_by_user(company_id) if policies else {}
        for employee in employees:
            policy = self.policy_for(company_id, employee, policies, members, roles)
            if policy is None:
                continue
            emp_full_day = Decimal(
                str(settings_values.value_for(company_id, "attendance.full_day_hours", employee))
            )
            for kind, dates, days in self.evaluate(
                company_id, employee, policy, start, end, emp_full_day, tz
            ):
                leave_days = Decimal("0")
                leave_type_id = policy.deduct_leave_type_id
                if leave_type_id is not None:
                    leave_type = leave_types.get_by_id(leave_type_id, company_id)
                    if leave_type is not None:
                        balance = leave._get_or_allocate_balance(
                            company_id, employee.id, leave_type, leave_year, lock=True
                        )
                        leave_days = min(days, max(leave._available(balance), Decimal("0")))
                        balance.used += leave_days
                row = AttendancePenalty(
                    company_id=company_id,
                    employee_id=employee.id,
                    policy_id=policy.id,
                    month=start,
                    kind=kind,
                    marks=len(dates),
                    dates=[d.isoformat() for d in dates],
                    days=days,
                    leave_type_id=leave_type_id if leave_days else None,
                    leave_days=leave_days,
                    lop_days=days - leave_days,
                )
                self.repo.add(row)
                created.append(row)
        # 8.1: the payroll run gate looks for this record.
        record = self.repo.settlement(company_id, start)
        if record is None:
            record = AttendanceSettlement(company_id=company_id, month=start)
            self.db.add(record)
        record.settled_by = actor.id
        record.settled_at = utcnow()
        record.employees = len(employees)
        record.penalties = len(created)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="ATTENDANCE_MONTH_SETTLED",
            entity_type="attendance",
            entity_id=None,
            details={
                "year": year,
                "month": month,
                "employees": len(employees),
                "penalties": len(created),
            },
        )
        self.db.commit()
        return {"month": month, "year": year, "employees": len(employees), "penalties": created}

    def penalties(
        self, company_id: uuid.UUID, year: int, month: int, employee_id: uuid.UUID | None
    ) -> list[dict[str, Any]]:
        """The month's settled penalties, each with the employee's name and code so the
        HR screen can list them (package 25 phase 3, finding 26)."""
        from app.modules.hr.repository import GroupRepository

        rows = self.repo.penalties(company_id, date(year, month, 1), employee_id)
        people = {
            e.id: e
            for e in GroupRepository(self.db).employees_by_ids(
                company_id, list({r.employee_id for r in rows})
            )
        }
        out: list[dict[str, Any]] = []
        for r in rows:
            person = people.get(r.employee_id)
            out.append(
                {
                    "employee_id": r.employee_id,
                    "employee_name": (
                        " ".join(p for p in (person.first_name, person.last_name) if p)
                        if person
                        else None
                    ),
                    "employee_code": person.employee_code if person else None,
                    "policy_id": r.policy_id,
                    "kind": r.kind,
                    "marks": r.marks,
                    "dates": r.dates,
                    "days": r.days,
                    "leave_type_id": r.leave_type_id,
                    "leave_days": r.leave_days,
                    "lop_days": r.lop_days,
                }
            )
        return out


# --- Work calendars (phase 7, package 7.2) ---


class WorkCalendarService:
    """One working week per company location; see ``WorkCalendarResolver``."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = WorkCalendarRepository(db)
        self.audit = AuditService(db)

    def list_calendars(self, company_id: uuid.UUID) -> list[WorkCalendar]:
        return self.repo.list_calendars(company_id)

    def _check(self, company_id: uuid.UUID, data: Any, exclude: uuid.UUID | None) -> None:
        from app.modules.identity.repository import CompanyLocationRepository

        if CompanyLocationRepository(self.db).get_by_id(data.location_id, company_id) is None:
            raise ValidationError("No such location.", details={"field": "location_id"})
        taken = self.repo.for_location(company_id, data.location_id)
        if taken is not None and taken.id != exclude:
            raise ConflictError("This location already has a work calendar.")

    def _record(self, actor: User, action: str, row: WorkCalendar) -> None:
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action=action,
            entity_type="work_calendar",
            entity_id=row.id,
            details={"name": row.name},
        )

    def create(self, actor: User, data: Any) -> WorkCalendar:
        self._check(actor.company_id, data, None)
        row = WorkCalendar(company_id=actor.company_id, **data.model_dump())
        self.repo.add(row)
        self._record(actor, "WORK_CALENDAR_CREATED", row)
        self.db.commit()
        return row

    def update(self, actor: User, calendar_id: uuid.UUID, data: Any) -> WorkCalendar:
        row = self.repo.get(actor.company_id, calendar_id)
        if row is None:
            raise NotFoundError("Work calendar not found.")
        self._check(actor.company_id, data, row.id)
        for field, value in data.model_dump().items():
            setattr(row, field, value)
        self._record(actor, "WORK_CALENDAR_UPDATED", row)
        self.db.commit()
        return row

    def delete(self, actor: User, calendar_id: uuid.UUID) -> None:
        row = self.repo.get(actor.company_id, calendar_id)
        if row is None:
            raise NotFoundError("Work calendar not found.")
        row.deleted_at = utcnow()
        self._record(actor, "WORK_CALENDAR_DELETED", row)
        self.db.commit()


# --- Changing the leave year (phase 7, package 7.3; replaces the 2.3 lock) ---


class LeaveYearService:
    """Changing the month the leave year starts in, once leave already exists. Leaves keep
    the year they were charged to (``leaves.balance_year``). With the new month:

    - if today stays in the same leave year, that year simply runs until the new start
      month, and the next year opens then as usual;
    - if today moves into the next leave year, the current year closes now: each
      balance's year-end action (carry, cap, lapse or encash) applies when the new year's
      balance opens, exactly as at any year end;
    - if today would move back into a year already closed, the change is refused until
      the date it becomes possible.

    ``preview`` shows which of these happens, with each balance's outcome, before
    ``change`` saves it."""

    def __init__(self, db: Session):
        self.db = db
        self.leave = LeaveService(db)
        self.audit = AuditService(db)

    @staticmethod
    def _year(start_month: int, on: date) -> int:
        if start_month == 1:
            return on.year
        return on.year if on.month >= start_month else on.year - 1

    @staticmethod
    def _next_start(start_month: int, after: date) -> date:
        candidate = date(after.year, start_month, 1)
        return candidate if candidate > after else date(after.year + 1, start_month, 1)

    def preview(self, company_id: uuid.UUID, start_month: int) -> dict[str, Any]:
        name_of = company_name_formatter(self.db, company_id)
        from app.modules.identity.service import SettingsService

        if not 1 <= start_month <= 12:
            raise ValidationError("The month is 1 to 12.", details={"field": "start_month"})
        current_month = SettingsService(self.db).value(company_id, "leave.year_start_month")
        from app.core.timezone import company_today

        today = company_today(self.db, company_id, now=utcnow())
        old = self._year(current_month, today)
        new = self._year(start_month, today)
        settings_row = self.leave.settings_repo.get_by_company(company_id)
        _, old_end = self.leave._leave_year_bounds(settings_row, old)
        result: dict[str, Any] = {
            "current_start_month": current_month,
            "start_month": start_month,
            "current_year": old,
            "closing": [],
        }
        if start_month == current_month:
            result.update(effect="unchanged", current_year_ends=old_end, next_year_starts=None)
            return result
        if new < old:
            possible = self._next_start(start_month, today)
            result.update(effect="refused", possible_from=possible)
            return result
        if new == old:
            starts = self._next_start(start_month, today)
            result.update(
                effect="continues",
                current_year_ends=starts - timedelta(days=1),
                next_year_starts=starts,
            )
            return result
        # new == old + 1: the current year closes now.
        result.update(
            effect="closes_now",
            current_year_ends=today - timedelta(days=1),
            next_year_starts=today,
        )
        for balance, leave_type, employee in self.leave.balance_repo.list_for_company_year(
            company_id, old
        ):
            unused = max(self.leave._available(balance), Decimal("0"))
            action = leave_type.year_end_action
            carried = {
                "carry_forward": unused,
                "carry_forward_cap": min(unused, leave_type.carry_forward_limit),
            }.get(action, Decimal("0"))
            result["closing"].append(
                {
                    "employee_id": employee.id,
                    "employee_name": name_of(employee),
                    "leave_type": leave_type.name,
                    "unused": unused,
                    "action": action,
                    "carried": carried,
                    "encashed": unused if action == "encash" else Decimal("0"),
                    "lapsed": unused - carried if action != "encash" else Decimal("0"),
                }
            )
        return result

    def change(self, actor: User, start_month: int) -> dict[str, Any]:
        from app.modules.identity.service import LEAVE_YEAR_KEY, SettingsService

        outcome = self.preview(actor.company_id, start_month)
        if outcome["effect"] == "refused":
            raise ConflictError(
                "The leave year would go back into a year already closed. Change it on or "
                f"after {outcome['possible_from'].isoformat()}.",
                details={"possible_from": outcome["possible_from"].isoformat()},
            )
        if outcome["effect"] == "unchanged":
            return outcome
        SettingsService(self.db).store(actor.company_id, {LEAVE_YEAR_KEY: start_month})
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="LEAVE_YEAR_CHANGED",
            entity_type="company_settings",
            entity_id=None,
            details={
                "from": outcome["current_start_month"],
                "to": start_month,
                "effect": outcome["effect"],
                "balances_closed": len(outcome["closing"]),
            },
        )
        self.db.commit()
        return outcome


# ── Package 22 Part B: the HR attendance report (O42-O48) ─────────────────────────────

#: The code each day state shows in a report cell (O43). The browser only colours them.
REPORT_STATE_CODES: dict[str, tuple[str, str]] = {
    "present": ("P", "Present"),
    "half_day": ("HD", "Half day"),
    "absent": ("A", "Absent"),
    "leave": ("L", "Leave"),
    "holiday": ("H", "Holiday"),
    "week_off": ("WO", "Week off"),
    "missed_punch": ("MP", "Missed punch"),
    "awaiting_correction": ("AC", "Awaiting correction"),
    "not_employed": ("-", "Not employed"),
}
REPORT_MAX_PAGE_SIZE = 200
_TENTH = Decimal("0.1")
_CENT = Decimal("0.01")


class AttendanceReportService:
    """O42-O48: every employee down, the month across, one cell per day. Every state and
    total comes from the pay run's own resolver (``MonthAttendanceResolver``), so a cell
    and the run can never disagree (O47). The month is resolved once per request for the
    whole filtered population (bulk reads), then paged; the column totals cover every
    row, not only the page."""

    def __init__(self, db: Session):
        self.db = db
        self.employee_repo = EmployeeRepository(db)
        self.attendance_repo = AttendanceRepository(db)
        self.leave_repo = LeaveRepository(db)
        self.audit = AuditService(db)

    # the population ------------------------------------------------------------------
    def _population(
        self,
        company_id: uuid.UUID,
        actor: User,
        start: date,
        end: date,
        filters: dict[str, Any],
    ) -> list[Any]:
        from app.modules.payroll.attendance_resolver import employed_in_month, payroll_population

        allowed = AttendanceService(self.db)._resolve_scope(company_id, actor)
        allowed_set = None if allowed is None else set(allowed)
        people = [
            e
            for e in payroll_population(self.db, company_id, start, end)
            if employed_in_month(e, start, end)
            and (allowed_set is None or e.id in allowed_set)
            and (
                filters.get("department_id") is None or e.department_id == filters["department_id"]
            )
            and (filters.get("location_id") is None or e.location_id == filters["location_id"])
            and (
                filters.get("employment_type") is None
                or str(getattr(e.employment_type, "value", e.employment_type))
                == filters["employment_type"]
            )
            and (
                filters.get("manager_id") is None or e.reporting_manager_id == filters["manager_id"]
            )
        ]
        shift_id = filters.get("shift_id")
        if shift_id is not None:
            resolver = ShiftResolver(self.db, company_id)
            days = [start + timedelta(days=i) for i in range((end - start).days + 1)]

            def works(emp: Any) -> bool:
                for day in days:
                    shift = resolver.shift_on(emp, day)
                    if shift is not None and shift.id == shift_id:
                        return True
                return False

            people = [e for e in people if works(e)]
        name_of = company_name_formatter(self.db, company_id)
        people.sort(key=lambda e: (name_of(e).lower(), e.employee_code or "", str(e.id)))
        return people

    @staticmethod
    def _period(year: int, month: int) -> tuple[date, date]:
        import calendar

        if not 1 <= month <= 12 or not 2000 <= year <= 2100:
            raise ValidationError("Choose a month between 2000 and 2100.")
        return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])

    # the grid ------------------------------------------------------------------------
    def _rows(
        self,
        company_id: uuid.UUID,
        actor: User,
        year: int,
        month: int,
        filters: dict[str, Any],
    ) -> tuple[date, date, list[dict[str, Any]], bool]:
        from app.modules.payroll.attendance_resolver import (
            DayState,
            MonthAttendanceResolver,
            attendance_cutoff,
        )
        from app.modules.payroll.repository import OvertimePolicyRepository, PayrollRunRepository

        start, end = self._period(year, month)
        people = self._population(company_id, actor, start, end, filters)
        months = MonthAttendanceResolver(self.db, company_id).resolve_many(
            people, start, end, lop_cutoff=attendance_cutoff(self.db, company_id, year, month)
        )
        overtime = OvertimePolicyRepository(self.db).overtime_hours(company_id, start, end)
        run_lop = PayrollRunRepository(self.db).finalized_lop_days(company_id, year, month)
        name_of = company_name_formatter(self.db, company_id)
        rows: list[dict[str, Any]] = []
        for emp in people:
            m = months[emp.id]
            cells = [
                {
                    "date": d.date,
                    "state": d.state.value,
                    "code": REPORT_STATE_CODES[d.state.value][0],
                    "hours": None if d.hours is None else d.hours.quantize(_CENT, ROUND_HALF_UP),
                    "lop": d.lop,
                    "deferred": d.deferred,
                }
                for d in m.summary.days
            ]
            lop = m.lop_days.quantize(_TENTH, ROUND_HALF_UP)
            finalized = run_lop.get(emp.id)
            rows.append(
                {
                    "employee_id": emp.id,
                    "employee_name": name_of(emp),
                    "employee_code": emp.employee_code,
                    "department_id": emp.department_id,
                    "cells": cells,
                    "totals": {
                        "present": m.days_present,
                        "absent": Decimal(
                            sum(1 for d in m.summary.days if d.state == DayState.absent)
                        ),
                        "leave": Decimal(
                            sum(1 for d in m.summary.days if d.state == DayState.leave)
                        ),
                        "lop": lop,
                        "hours": m.total_hours.quantize(_CENT, ROUND_HALF_UP),
                        "overtime_hours": overtime.get(emp.id, Decimal("0")).quantize(
                            _CENT, ROUND_HALF_UP
                        ),
                    },
                    "run_lop_days": finalized,
                    "lop_differs": finalized is not None and finalized != lop,
                }
            )
        return start, end, rows, bool(run_lop)

    @staticmethod
    def _column_totals(start: date, end: date, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """O44: how many were present each day (a half day counts half), over every row."""
        days = (end - start).days + 1
        present = [Decimal("0")] * days
        for row in rows:
            for i, cell in enumerate(row["cells"]):
                if cell["state"] == "present":
                    present[i] += 1
                elif cell["state"] == "half_day":
                    present[i] += Decimal("0.5")
        return [{"date": start + timedelta(days=i), "present": present[i]} for i in range(days)]

    def report(
        self,
        company_id: uuid.UUID,
        actor: User,
        year: int,
        month: int,
        filters: dict[str, Any],
        page: int,
        limit: int,
    ) -> dict[str, Any]:
        if limit < 1 or limit > REPORT_MAX_PAGE_SIZE:
            raise ValidationError(f"Show between 1 and {REPORT_MAX_PAGE_SIZE} people a page.")
        if page < 1:
            raise ValidationError("The page starts at 1.")
        start, end, rows, finalized = self._rows(company_id, actor, year, month, filters)
        total = len(rows)
        pages = max(1, -(-total // limit))
        first = (page - 1) * limit
        return {
            "year": year,
            "month": month,
            "start": start,
            "end": end,
            "legend": [
                {"state": state, "code": code, "label": label}
                for state, (code, label) in REPORT_STATE_CODES.items()
            ],
            "rows": rows[first : first + limit],
            "column_totals": self._column_totals(start, end, rows),
            "finalized_run": finalized,
            "total": total,
            "page": page,
            "limit": limit,
            "pages": pages,
        }

    # one person's day ----------------------------------------------------------------
    def day(
        self, company_id: uuid.UUID, actor: User, employee_id: uuid.UUID, on: date
    ) -> dict[str, Any]:
        """O45: the drawer behind a cell: the day's state, punches, corrections and leave,
        and who asked and who decided, in order. Someone outside the caller's report (or
        another company) is a 404."""
        from app.modules.payroll.attendance_resolver import (
            MonthAttendanceResolver,
            attendance_cutoff,
        )

        start, end = self._period(on.year, on.month)
        allowed = AttendanceService(self.db)._resolve_scope(company_id, actor)
        if allowed is not None and employee_id not in allowed:
            raise NotFoundError("Employee not found.")
        emp = self.employee_repo.get_by_id(employee_id, company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        month = MonthAttendanceResolver(self.db, company_id).resolve(
            emp, start, end, lop_cutoff=attendance_cutoff(self.db, company_id, on.year, on.month)
        )
        resolved = next(d for d in month.summary.days if d.date == on)
        name_of = company_name_formatter(self.db, company_id)
        names: dict[uuid.UUID, str] = {}

        def user_name(user_id: uuid.UUID | None) -> str | None:
            if user_id is None:
                return None
            if user_id not in names:
                person = self.employee_repo.get_by_user_id(company_id, user_id)
                names[user_id] = name_of(person) if person is not None else "HR"
            return names[user_id]

        record = self.attendance_repo.get_by_employee_and_date(company_id, employee_id, on)
        punches = (
            self.attendance_repo.list_punches_for_attendance(company_id, record.id)
            if record is not None
            else []
        )
        corrections = (
            self.attendance_repo.regularizations_for_attendance(company_id, record.id)
            if record is not None
            else []
        )
        leaves = self.leave_repo.leaves_on(company_id, employee_id, on)
        trail: list[dict[str, Any]] = []
        for r in corrections:
            trail.append(
                {
                    "at": r.created_at,
                    "event": "Correction asked",
                    "by": name_of(emp),
                    "note": r.reason,
                }
            )
            if r.approved_at is not None:
                trail.append(
                    {
                        "at": r.approved_at,
                        "event": f"Correction {r.status.value}",
                        "by": user_name(r.approved_by),
                        "note": r.rejection_reason,
                    }
                )
        for leave, type_name in leaves:
            trail.append(
                {
                    "at": leave.created_at,
                    "event": f"{type_name} asked",
                    "by": name_of(emp),
                    "note": None,
                }
            )
            if leave.approved_at is not None:
                trail.append(
                    {
                        "at": leave.approved_at,
                        "event": f"{type_name} {leave.status.value}",
                        "by": user_name(leave.approved_by),
                        "note": leave.rejection_reason,
                    }
                )
        trail.sort(key=lambda t: t["at"])
        return {
            "employee_id": emp.id,
            "employee_name": name_of(emp),
            "date": on,
            "state": resolved.state.value,
            "code": REPORT_STATE_CODES[resolved.state.value][0],
            "hours": None
            if resolved.hours is None
            else resolved.hours.quantize(_CENT, ROUND_HALF_UP),
            "lop": resolved.lop,
            "paid_leave": resolved.paid_leave,
            "deferred": resolved.deferred,
            "check_in": record.check_in if record else None,
            "check_out": record.check_out if record else None,
            "punches": [
                {"at": p.punched_at, "direction": p.direction.value, "source": p.source.value}
                for p in punches
            ],
            "corrections": [
                {
                    "requested_at": r.created_at,
                    "check_in": r.requested_check_in,
                    "check_out": r.requested_check_out,
                    "reason": r.reason,
                    "status": r.status.value,
                    "decided_by": user_name(r.approved_by),
                    "decided_at": r.approved_at,
                }
                for r in corrections
            ],
            "leaves": [
                {
                    "leave_type": type_name,
                    "status": leave.status.value,
                    "start_date": leave.start_date,
                    "end_date": leave.end_date,
                    "is_half_day": leave.is_half_day,
                    "decided_by": user_name(leave.approved_by),
                    "decided_at": leave.approved_at,
                }
                for leave, type_name in leaves
            ],
            "trail": trail,
        }

    # export --------------------------------------------------------------------------
    def export_csv(
        self,
        company_id: uuid.UUID,
        actor: User,
        year: int,
        month: int,
        filters: dict[str, Any],
        layout: str,
    ) -> str:
        """O46: ``grid`` is the screen (codes, row totals, the present count under each
        day); ``breakdown`` is one line per person and day."""
        import csv
        import io

        from app.core.csv_safety import csv_safe_cell

        if layout not in ("grid", "breakdown"):
            raise ValidationError("Choose grid or breakdown.", details={"field": "layout"})
        start, end, rows, _ = self._rows(company_id, actor, year, month, filters)
        buf = io.StringIO()
        out = csv.writer(buf)

        def write(cells: list[Any]) -> None:
            out.writerow([csv_safe_cell("" if c is None else c) for c in cells])

        totals = ["Present", "Absent", "Leave", "LOP days", "Hours", "Overtime hours"]
        keys = ["present", "absent", "leave", "lop", "hours", "overtime_hours"]
        if layout == "grid":
            days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
            write(["Employee", "Code", *[d.isoformat() for d in days], *totals])
            for row in rows:
                write(
                    [
                        row["employee_name"],
                        row["employee_code"],
                        *[c["code"] for c in row["cells"]],
                        *[row["totals"][k] for k in keys],
                    ]
                )
            write(
                [
                    "Present each day",
                    "",
                    *[c["present"] for c in self._column_totals(start, end, rows)],
                ]
            )
        else:
            write(["Employee", "Code", "Date", "State", "Hours", "LOP days", "After cut-off"])
            for row in rows:
                for c in row["cells"]:
                    write(
                        [
                            row["employee_name"],
                            row["employee_code"],
                            c["date"].isoformat(),
                            REPORT_STATE_CODES[c["state"]][1],
                            c["hours"],
                            c["lop"],
                            "yes" if c["deferred"] else "",
                        ]
                    )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="ATTENDANCE_REPORT_EXPORTED",
            entity_type="attendance_report",
            entity_id=None,
            details={"year": year, "month": month, "layout": layout, "rows": len(rows)},
        )
        self.db.commit()
        return buf.getvalue()
