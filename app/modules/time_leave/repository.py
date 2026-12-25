import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, paginate
from app.core.time import utcnow
from app.modules.hr.models import Employee
from app.modules.identity.models import User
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
    OptionalHolidayClaim,
    PunchDirection,
    PunchSource,
    RegularizationStatus,
    Shift,
    ShiftDayOverride,
    ShiftRosterChange,
    ShiftRotation,
    ShiftRotationAssignment,
    WorkCalendar,
)


class AttendanceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, attendance_id: uuid.UUID, company_id: uuid.UUID) -> Attendance | None:
        return self.db.scalar(
            select(Attendance).where(
                Attendance.id == attendance_id,
                Attendance.company_id == company_id,
                Attendance.deleted_at.is_(None),
            )
        )

    def get_by_employee_and_date(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, on_date: date
    ) -> Attendance | None:
        return self.db.scalar(
            select(Attendance).where(
                Attendance.company_id == company_id,
                Attendance.employee_id == employee_id,
                Attendance.date == on_date,
                Attendance.deleted_at.is_(None),
            )
        )

    def status_by_date(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, start_date: date, end_date: date
    ) -> dict[date, AttendanceStatus]:
        rows = self.db.execute(
            select(Attendance.date, Attendance.status).where(
                Attendance.company_id == company_id,
                Attendance.employee_id == employee_id,
                Attendance.date >= start_date,
                Attendance.date <= end_date,
                Attendance.deleted_at.is_(None),
            )
        ).all()
        return {row_date: row_status for row_date, row_status in rows}

    def employee_ids_worked_between(
        self, company_id: uuid.UUID, start_date: date, end_date: date
    ) -> list[uuid.UUID]:
        """WP37: everyone with a present or half-day attendance row in the range."""
        return list(
            self.db.scalars(
                select(Attendance.employee_id)
                .where(
                    Attendance.company_id == company_id,
                    Attendance.date >= start_date,
                    Attendance.date <= end_date,
                    Attendance.deleted_at.is_(None),
                    Attendance.status.in_([AttendanceStatus.present, AttendanceStatus.half_day]),
                )
                .distinct()
            )
        )

    def hours_by_date(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, start_date: date, end_date: date
    ) -> dict[date, tuple[Decimal | None, Decimal | None]]:
        rows = self.db.execute(
            select(Attendance.date, Attendance.worked_hours, Attendance.span_hours).where(
                Attendance.company_id == company_id,
                Attendance.employee_id == employee_id,
                Attendance.date >= start_date,
                Attendance.date <= end_date,
                Attendance.deleted_at.is_(None),
            )
        ).all()
        return {row_date: (worked, span) for row_date, worked, span in rows}

    def month_rows(
        self,
        company_id: uuid.UUID,
        employee_ids: list[uuid.UUID],
        start_date: date,
        end_date: date,
    ) -> dict[uuid.UUID, dict[date, tuple[AttendanceStatus, Decimal | None, Decimal | None]]]:
        """Package 22 (O47): status, worked and span hours of many people's live attendance
        rows in one query, by employee and date. The attendance resolver's only read."""
        out: dict[
            uuid.UUID, dict[date, tuple[AttendanceStatus, Decimal | None, Decimal | None]]
        ] = {employee_id: {} for employee_id in employee_ids}
        if not employee_ids:
            return out
        rows = self.db.execute(
            select(
                Attendance.employee_id,
                Attendance.date,
                Attendance.status,
                Attendance.worked_hours,
                Attendance.span_hours,
            ).where(
                Attendance.company_id == company_id,
                Attendance.employee_id.in_(employee_ids),
                Attendance.date >= start_date,
                Attendance.date <= end_date,
                Attendance.deleted_at.is_(None),
            )
        ).all()
        for employee_id, row_date, status, worked, span in rows:
            out[employee_id][row_date] = (status, worked, span)
        return out

    def count_open_regularizations_in_month(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, year: int, month: int
    ) -> int:
        """Package 22 (box 5): a person's pending or approved correction requests for days
        in one month (a rejected or withdrawn one does not count)."""
        import calendar

        first = date(year, month, 1)
        last = date(year, month, calendar.monthrange(year, month)[1])
        return int(
            self.db.scalar(
                select(func.count(AttendanceRegularizationRequest.id))
                .join(Attendance, Attendance.id == AttendanceRegularizationRequest.attendance_id)
                .where(
                    AttendanceRegularizationRequest.company_id == company_id,
                    AttendanceRegularizationRequest.employee_id == employee_id,
                    AttendanceRegularizationRequest.deleted_at.is_(None),
                    AttendanceRegularizationRequest.status.in_(
                        (RegularizationStatus.pending, RegularizationStatus.approved)
                    ),
                    Attendance.date >= first,
                    Attendance.date <= last,
                )
            )
            or 0
        )

    def regularizations_for_attendance(
        self, company_id: uuid.UUID, attendance_id: uuid.UUID
    ) -> list[AttendanceRegularizationRequest]:
        """Package 22 (O45): every correction asked for one attendance day, oldest first."""
        return list(
            self.db.scalars(
                select(AttendanceRegularizationRequest)
                .where(
                    AttendanceRegularizationRequest.company_id == company_id,
                    AttendanceRegularizationRequest.attendance_id == attendance_id,
                )
                .order_by(AttendanceRegularizationRequest.created_at.asc())
            ).all()
        )

    def list_punches_for_attendance(
        self, company_id: uuid.UUID, attendance_id: uuid.UUID
    ) -> list[AttendancePunch]:
        return list(
            self.db.scalars(
                select(AttendancePunch)
                .where(
                    AttendancePunch.company_id == company_id,
                    AttendancePunch.attendance_id == attendance_id,
                    AttendancePunch.deleted_at.is_(None),
                )
                .order_by(AttendancePunch.punched_at.asc())
            ).all()
        )

    def add_punch(
        self,
        *,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        attendance_id: uuid.UUID,
        punched_at: datetime,
        direction: PunchDirection,
        source: PunchSource,
        created_by: uuid.UUID | None,
    ) -> AttendancePunch:
        punch = AttendancePunch(
            company_id=company_id,
            employee_id=employee_id,
            attendance_id=attendance_id,
            punched_at=punched_at,
            direction=direction,
            source=source,
            created_by=created_by,
        )
        self.db.add(punch)
        self.db.flush()
        return punch

    def companies_with_open_records(self) -> list[uuid.UUID]:
        """Companies with a row checked in and not out (read as platform admin)."""
        return list(
            self.db.scalars(
                select(Attendance.company_id)
                .where(
                    Attendance.check_in.is_not(None),
                    Attendance.check_out.is_(None),
                    Attendance.deleted_at.is_(None),
                )
                .distinct()
            ).all()
        )

    def list_open_records(self, company_id: uuid.UUID) -> list[Attendance]:
        """The company's rows checked in and not out (phase 7 automatic check-out)."""
        return list(
            self.db.scalars(
                select(Attendance).where(
                    Attendance.company_id == company_id,
                    Attendance.check_in.is_not(None),
                    Attendance.check_out.is_(None),
                    Attendance.deleted_at.is_(None),
                )
            ).all()
        )

    def get_open_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> Attendance | None:
        """Check-out (route 44) must not re-derive "today" independently of
        check-in: for a shift crossing midnight (11.5), check-in creates a
        row dated the day they checked IN, but by check-out time
        "today" may already be the next calendar day. The record
        to close is whichever one is still open, not whichever is dated
        "today" from check-out's own perspective."""
        return self.db.scalar(
            select(Attendance)
            .where(
                Attendance.company_id == company_id,
                Attendance.employee_id == employee_id,
                Attendance.check_in.is_not(None),
                Attendance.check_out.is_(None),
                Attendance.deleted_at.is_(None),
            )
            .order_by(Attendance.date.desc())
            .limit(1)
        )

    def _filtered(
        self,
        *,
        company_id: uuid.UUID,
        allowed_employee_ids: list[uuid.UUID] | None,
        employee_id: uuid.UUID | None,
        date_from: date | None,
        date_to: date | None,
        status: AttendanceStatus | None,
        department_id: uuid.UUID | None,
    ):
        stmt = select(Attendance).where(
            Attendance.company_id == company_id, Attendance.deleted_at.is_(None)
        )
        if allowed_employee_ids is not None:
            stmt = stmt.where(Attendance.employee_id.in_(allowed_employee_ids))
        if employee_id is not None:
            stmt = stmt.where(Attendance.employee_id == employee_id)
        if date_from is not None:
            stmt = stmt.where(Attendance.date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Attendance.date <= date_to)
        if status is not None:
            stmt = stmt.where(Attendance.status == status)
        if department_id is not None:
            stmt = stmt.join(Employee, Employee.id == Attendance.employee_id).where(
                Employee.department_id == department_id
            )
        return stmt

    def list_attendance(
        self,
        *,
        company_id: uuid.UUID,
        allowed_employee_ids: list[uuid.UUID] | None,
        employee_id: uuid.UUID | None,
        date_from: date | None,
        date_to: date | None,
        status: AttendanceStatus | None,
        department_id: uuid.UUID | None,
        page_params: PageParams,
    ) -> tuple[list[Attendance], int, int]:
        stmt = self._filtered(
            company_id=company_id,
            allowed_employee_ids=allowed_employee_ids,
            employee_id=employee_id,
            date_from=date_from,
            date_to=date_to,
            status=status,
            department_id=department_id,
        ).order_by(Attendance.date.desc())
        return paginate(self.db, stmt, page_params)

    def list_for_export(
        self,
        *,
        company_id: uuid.UUID,
        employee_id: uuid.UUID | None,
        date_from: date | None,
        date_to: date | None,
        status: AttendanceStatus | None,
        department_id: uuid.UUID | None,
    ) -> list[Attendance]:
        stmt = self._filtered(
            company_id=company_id,
            allowed_employee_ids=None,
            employee_id=employee_id,
            date_from=date_from,
            date_to=date_to,
            status=status,
            department_id=department_id,
        ).order_by(Attendance.date.asc())
        return list(self.db.scalars(stmt).all())

    def create(self, **kwargs) -> Attendance:
        attendance = Attendance(**kwargs)
        self.db.add(attendance)
        self.db.flush()
        return attendance

    def update(self, attendance: Attendance, **kwargs) -> Attendance:
        for key, value in kwargs.items():
            setattr(attendance, key, value)
        self.db.flush()
        return attendance

    def soft_delete(self, attendance: Attendance) -> None:
        attendance.deleted_at = utcnow()
        self.db.flush()

    def upsert_for_leave(
        self,
        *,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        on_date: date,
        status: AttendanceStatus,
    ) -> None:
        """Spec 11.3: leave approval upserts via a real `ON CONFLICT
        (employee_id, date) DO UPDATE` — not a Python select-then-branch —
        since the employee may already have marked attendance that day."""
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = pg_insert(Attendance).values(
            id=uuid.uuid4(),
            company_id=company_id,
            employee_id=employee_id,
            date=on_date,
            status=status,
            source=AttendanceSource.system,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["employee_id", "date"],
            set_={"status": status, "source": AttendanceSource.system, "deleted_at": None},
        )
        self.db.execute(stmt)

    def create_regularization_request(
        self, request: AttendanceRegularizationRequest
    ) -> AttendanceRegularizationRequest:
        self.db.add(request)
        self.db.flush()
        return request

    def get_regularization_by_id(
        self, regularization_id: uuid.UUID, company_id: uuid.UUID
    ) -> AttendanceRegularizationRequest | None:
        return self.db.scalar(
            select(AttendanceRegularizationRequest).where(
                AttendanceRegularizationRequest.id == regularization_id,
                AttendanceRegularizationRequest.company_id == company_id,
                AttendanceRegularizationRequest.deleted_at.is_(None),
            )
        )

    def get_regularization_for_update(
        self, regularization_id: uuid.UUID, company_id: uuid.UUID
    ) -> AttendanceRegularizationRequest | None:
        """Same lookup as `get_regularization_by_id`, holding a row lock until the
        caller commits, so two decisions at the same moment are serialized."""
        return self.db.scalar(
            select(AttendanceRegularizationRequest)
            .where(
                AttendanceRegularizationRequest.id == regularization_id,
                AttendanceRegularizationRequest.company_id == company_id,
                AttendanceRegularizationRequest.deleted_at.is_(None),
            )
            .with_for_update()
        )

    def get_pending_regularization(
        self, attendance_id: uuid.UUID, company_id: uuid.UUID
    ) -> AttendanceRegularizationRequest | None:
        return self.db.scalar(
            select(AttendanceRegularizationRequest).where(
                AttendanceRegularizationRequest.attendance_id == attendance_id,
                AttendanceRegularizationRequest.company_id == company_id,
                AttendanceRegularizationRequest.status == RegularizationStatus.pending,
                AttendanceRegularizationRequest.deleted_at.is_(None),
            )
        )

    def get_regularization_by_attachment_url(
        self, company_id: uuid.UUID, attachment_url: str
    ) -> AttendanceRegularizationRequest | None:
        return self.db.scalar(
            select(AttendanceRegularizationRequest).where(
                AttendanceRegularizationRequest.company_id == company_id,
                AttendanceRegularizationRequest.attachment_url == attachment_url,
                AttendanceRegularizationRequest.deleted_at.is_(None),
            )
        )

    def has_approved_leave_on(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, on_date: date
    ) -> bool:
        return (
            self.db.scalar(
                select(Leave.id)
                .where(
                    Leave.company_id == company_id,
                    Leave.employee_id == employee_id,
                    Leave.status == LeaveStatus.approved,
                    Leave.deleted_at.is_(None),
                    Leave.start_date <= on_date,
                    Leave.end_date >= on_date,
                )
                .limit(1)
            )
            is not None
        )

    def list_real_punch_dates(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, start: date, end: date
    ) -> list[date]:
        """Days in [start, end] that hold a real punch (a check-in), as opposed to a row the
        system wrote on its own."""
        stmt = (
            select(Attendance.date)
            .where(
                Attendance.company_id == company_id,
                Attendance.employee_id == employee_id,
                Attendance.deleted_at.is_(None),
                Attendance.date >= start,
                Attendance.date <= end,
                Attendance.check_in.is_not(None),
            )
            .order_by(Attendance.date)
        )
        return list(self.db.scalars(stmt).all())

    def get_latest_regularization_for_attendance(
        self, attendance_id: uuid.UUID, company_id: uuid.UUID
    ) -> AttendanceRegularizationRequest | None:
        return self.db.scalar(
            select(AttendanceRegularizationRequest)
            .where(
                AttendanceRegularizationRequest.attendance_id == attendance_id,
                AttendanceRegularizationRequest.company_id == company_id,
                AttendanceRegularizationRequest.deleted_at.is_(None),
            )
            .order_by(AttendanceRegularizationRequest.created_at.desc())
            .limit(1)
        )

    def update_regularization_request(
        self, request: AttendanceRegularizationRequest, **kwargs
    ) -> AttendanceRegularizationRequest:
        for key, value in kwargs.items():
            setattr(request, key, value)
        self.db.flush()
        return request


class ShiftRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, shift_id: uuid.UUID, company_id: uuid.UUID) -> Shift | None:
        return self.db.scalar(
            select(Shift).where(
                Shift.id == shift_id, Shift.company_id == company_id, Shift.deleted_at.is_(None)
            )
        )

    def list_shifts(
        self, company_id: uuid.UUID, page_params: PageParams
    ) -> tuple[list[Shift], int, int]:
        stmt = (
            select(Shift)
            .where(Shift.company_id == company_id, Shift.deleted_at.is_(None))
            .order_by(Shift.name.asc())
        )
        return paginate(self.db, stmt, page_params)

    def create(self, **kwargs) -> Shift:
        shift = Shift(**kwargs)
        self.db.add(shift)
        self.db.flush()
        return shift

    def update(self, shift: Shift, **kwargs) -> Shift:
        for key, value in kwargs.items():
            setattr(shift, key, value)
        self.db.flush()
        return shift

    def soft_delete(self, shift: Shift) -> None:
        shift.deleted_at = utcnow()
        self.db.flush()

    def get_by_name(self, company_id: uuid.UUID, name: str) -> Shift | None:
        trimmed = name.strip() if name else ""
        return self.db.scalar(
            select(Shift).where(
                Shift.company_id == company_id,
                func.lower(Shift.name) == trimmed.lower(),
                Shift.deleted_at.is_(None),
            )
        )

    def count_current_and_future_assignments(
        self, shift_id: uuid.UUID, company_id: uuid.UUID, today: date
    ) -> int:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(EmployeeShift)
                .where(
                    EmployeeShift.company_id == company_id,
                    EmployeeShift.shift_id == shift_id,
                    EmployeeShift.deleted_at.is_(None),
                    or_(
                        EmployeeShift.effective_to.is_(None),
                        EmployeeShift.effective_to >= today,
                    ),
                )
            )
            or 0
        )

    def count_current_assignments(
        self, shift_id: uuid.UUID, company_id: uuid.UUID, today: date
    ) -> int:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(EmployeeShift)
                .where(
                    EmployeeShift.company_id == company_id,
                    EmployeeShift.shift_id == shift_id,
                    EmployeeShift.deleted_at.is_(None),
                    EmployeeShift.effective_from <= today,
                    or_(
                        EmployeeShift.effective_to.is_(None),
                        EmployeeShift.effective_to >= today,
                    ),
                )
            )
            or 0
        )


class ShiftRotationRepository:
    """WP37: rotations, their assignments and one-day overrides. Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def add(self, row: object) -> None:
        self.db.add(row)
        self.db.flush()

    def get(self, company_id: uuid.UUID, rotation_id: uuid.UUID) -> ShiftRotation | None:
        return self.db.scalar(
            select(ShiftRotation).where(
                ShiftRotation.id == rotation_id,
                ShiftRotation.company_id == company_id,
                ShiftRotation.deleted_at.is_(None),
            )
        )

    def list_rotations(self, company_id: uuid.UUID) -> list[ShiftRotation]:
        return list(
            self.db.scalars(
                select(ShiftRotation)
                .where(ShiftRotation.company_id == company_id, ShiftRotation.deleted_at.is_(None))
                .order_by(func.lower(ShiftRotation.name))
            )
        )

    def name_taken(
        self, company_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
    ) -> bool:
        stmt = select(ShiftRotation.id).where(
            ShiftRotation.company_id == company_id,
            func.lower(ShiftRotation.name) == name.lower(),
            ShiftRotation.deleted_at.is_(None),
        )
        if exclude_id is not None:
            stmt = stmt.where(ShiftRotation.id != exclude_id)
        return self.db.scalar(stmt) is not None

    def live_shift_ids(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> set[uuid.UUID]:
        if not ids:
            return set()
        return set(
            self.db.scalars(
                select(Shift.id).where(
                    Shift.company_id == company_id,
                    Shift.id.in_(ids),
                    Shift.deleted_at.is_(None),
                )
            )
        )

    def shifts_by_id(self, company_id: uuid.UUID) -> dict[uuid.UUID, Shift]:
        return {
            s.id: s
            for s in self.db.scalars(
                select(Shift).where(Shift.company_id == company_id, Shift.deleted_at.is_(None))
            )
        }

    def get_assignment(
        self, company_id: uuid.UUID, assignment_id: uuid.UUID
    ) -> ShiftRotationAssignment | None:
        return self.db.scalar(
            select(ShiftRotationAssignment).where(
                ShiftRotationAssignment.id == assignment_id,
                ShiftRotationAssignment.company_id == company_id,
                ShiftRotationAssignment.deleted_at.is_(None),
            )
        )

    def list_assignments(
        self, company_id: uuid.UUID, rotation_id: uuid.UUID | None = None
    ) -> list[ShiftRotationAssignment]:
        stmt = select(ShiftRotationAssignment).where(
            ShiftRotationAssignment.company_id == company_id,
            ShiftRotationAssignment.deleted_at.is_(None),
        )
        if rotation_id is not None:
            stmt = stmt.where(ShiftRotationAssignment.rotation_id == rotation_id)
        return list(
            self.db.scalars(
                stmt.order_by(
                    ShiftRotationAssignment.anchor_date, ShiftRotationAssignment.created_at
                )
            )
        )

    def overlapping_assignment(
        self,
        company_id: uuid.UUID,
        *,
        employee_id: uuid.UUID | None,
        department_id: uuid.UUID | None,
        group_id: uuid.UUID | None,
        start: date,
        end: date | None,
    ) -> ShiftRotationAssignment | None:
        stmt = select(ShiftRotationAssignment).where(
            ShiftRotationAssignment.company_id == company_id,
            ShiftRotationAssignment.deleted_at.is_(None),
            ShiftRotationAssignment.employee_id.is_(None)
            if employee_id is None
            else ShiftRotationAssignment.employee_id == employee_id,
            ShiftRotationAssignment.department_id.is_(None)
            if department_id is None
            else ShiftRotationAssignment.department_id == department_id,
            ShiftRotationAssignment.group_id.is_(None)
            if group_id is None
            else ShiftRotationAssignment.group_id == group_id,
            or_(
                ShiftRotationAssignment.effective_to.is_(None),
                ShiftRotationAssignment.effective_to >= start,
            ),
        )
        if end is not None:
            stmt = stmt.where(ShiftRotationAssignment.anchor_date <= end)
        return self.db.scalar(stmt.limit(1))

    def overrides_between(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID], start: date, end: date
    ) -> list[ShiftDayOverride]:
        if not employee_ids:
            return []
        return list(
            self.db.scalars(
                select(ShiftDayOverride).where(
                    ShiftDayOverride.company_id == company_id,
                    ShiftDayOverride.employee_id.in_(employee_ids),
                    ShiftDayOverride.date >= start,
                    ShiftDayOverride.date <= end,
                    ShiftDayOverride.deleted_at.is_(None),
                )
            )
        )

    def get_override(
        self, company_id: uuid.UUID, override_id: uuid.UUID
    ) -> ShiftDayOverride | None:
        return self.db.scalar(
            select(ShiftDayOverride).where(
                ShiftDayOverride.id == override_id,
                ShiftDayOverride.company_id == company_id,
                ShiftDayOverride.deleted_at.is_(None),
            )
        )

    def override_for(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, on: date
    ) -> ShiftDayOverride | None:
        return self.db.scalar(
            select(ShiftDayOverride).where(
                ShiftDayOverride.company_id == company_id,
                ShiftDayOverride.employee_id == employee_id,
                ShiftDayOverride.date == on,
                ShiftDayOverride.deleted_at.is_(None),
            )
        )

    # Package 22 (O38): roster-grid changes ---------------------------------------------
    def open_changes(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID], start: date, end: date
    ) -> list[ShiftRosterChange]:
        """Draft and pending changes of these people in the range."""
        if not employee_ids:
            return []
        return list(
            self.db.scalars(
                select(ShiftRosterChange).where(
                    ShiftRosterChange.company_id == company_id,
                    ShiftRosterChange.employee_id.in_(employee_ids),
                    ShiftRosterChange.date >= start,
                    ShiftRosterChange.date <= end,
                    ShiftRosterChange.status.in_(("draft", "pending")),
                    ShiftRosterChange.deleted_at.is_(None),
                )
            )
        )

    def get_change(self, company_id: uuid.UUID, change_id: uuid.UUID) -> ShiftRosterChange | None:
        return self.db.scalar(
            select(ShiftRosterChange).where(
                ShiftRosterChange.id == change_id,
                ShiftRosterChange.company_id == company_id,
                ShiftRosterChange.deleted_at.is_(None),
            )
        )

    def swap_rows(self, company_id: uuid.UUID, swap_id: uuid.UUID) -> list[ShiftRosterChange]:
        return list(
            self.db.scalars(
                select(ShiftRosterChange)
                .where(
                    ShiftRosterChange.company_id == company_id,
                    ShiftRosterChange.swap_id == swap_id,
                    ShiftRosterChange.deleted_at.is_(None),
                )
                .order_by(ShiftRosterChange.created_at)
            )
        )

    def open_change_for(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, on: date
    ) -> ShiftRosterChange | None:
        return self.db.scalar(
            select(ShiftRosterChange).where(
                ShiftRosterChange.company_id == company_id,
                ShiftRosterChange.employee_id == employee_id,
                ShiftRosterChange.date == on,
                ShiftRosterChange.status.in_(("draft", "pending")),
                ShiftRosterChange.deleted_at.is_(None),
            )
        )

    def roster_employees(
        self,
        company_id: uuid.UUID,
        department_id: uuid.UUID | None,
        allowed_ids: list[uuid.UUID] | None,
        location_id: uuid.UUID | None = None,
    ) -> list[Employee]:
        stmt = select(Employee).where(
            Employee.company_id == company_id,
            Employee.deleted_at.is_(None),
            Employee.is_active.is_(True),
        )
        if department_id is not None:
            stmt = stmt.where(Employee.department_id == department_id)
        if location_id is not None:
            stmt = stmt.where(Employee.location_id == location_id)
        if allowed_ids is not None:
            stmt = stmt.where(Employee.id.in_(allowed_ids))
        return list(
            self.db.scalars(stmt.order_by(Employee.first_name, Employee.last_name).limit(500))
        )

    def direct_assignments(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID], start: date, end: date
    ) -> list[EmployeeShift]:
        if not employee_ids:
            return []
        return list(
            self.db.scalars(
                select(EmployeeShift).where(
                    EmployeeShift.company_id == company_id,
                    EmployeeShift.employee_id.in_(employee_ids),
                    EmployeeShift.deleted_at.is_(None),
                    EmployeeShift.effective_from <= end,
                    or_(EmployeeShift.effective_to.is_(None), EmployeeShift.effective_to >= start),
                )
            )
        )


class EmployeeShiftRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, assignment_id: uuid.UUID, company_id: uuid.UUID) -> EmployeeShift | None:
        return self.db.scalar(
            select(EmployeeShift).where(
                EmployeeShift.id == assignment_id,
                EmployeeShift.company_id == company_id,
                EmployeeShift.deleted_at.is_(None),
            )
        )

    def update(self, assignment: EmployeeShift, **kwargs) -> EmployeeShift:
        for key, value in kwargs.items():
            setattr(assignment, key, value)
        self.db.flush()
        return assignment

    def get_overlapping(
        self,
        *,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        effective_from: date,
        effective_to: date | None,
    ) -> list[EmployeeShift]:
        """Two [from, to] ranges (NULL `to` meaning ongoing) overlap iff each
        range's start is not after the other's end."""
        stmt = select(EmployeeShift).where(
            EmployeeShift.company_id == company_id,
            EmployeeShift.employee_id == employee_id,
            EmployeeShift.deleted_at.is_(None),
            EmployeeShift.effective_from <= (effective_to or date.max),
            or_(
                EmployeeShift.effective_to.is_(None),
                EmployeeShift.effective_to >= effective_from,
            ),
        )
        return list(self.db.scalars(stmt).all())

    def get_assigned_shift(
        self,
        *,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        as_of_date: date,
    ) -> tuple[EmployeeShift, Shift] | None:
        """Find the active shift assignment for an employee as of a date."""
        stmt = (
            select(EmployeeShift, Shift)
            .join(Shift, EmployeeShift.shift_id == Shift.id)
            .where(
                EmployeeShift.company_id == company_id,
                EmployeeShift.employee_id == employee_id,
                EmployeeShift.deleted_at.is_(None),
                Shift.deleted_at.is_(None),
                EmployeeShift.effective_from <= as_of_date,
                or_(
                    EmployeeShift.effective_to.is_(None),
                    EmployeeShift.effective_to >= as_of_date,
                ),
            )
            .order_by(EmployeeShift.effective_from.desc())
            .limit(1)
        )
        result = self.db.execute(stmt).first()
        if result:
            return result[0], result[1]
        return None

    def active_in_department(
        self, company_id: uuid.UUID, department_id: uuid.UUID
    ) -> list[Employee]:
        return list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.department_id == department_id,
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
            ).all()
        )

    def all_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[tuple[EmployeeShift, Shift]]:
        """Every live assignment of an employee with its shift (7.2 work calendar)."""
        rows = self.db.execute(
            select(EmployeeShift, Shift)
            .join(Shift, EmployeeShift.shift_id == Shift.id)
            .where(
                EmployeeShift.company_id == company_id,
                EmployeeShift.employee_id == employee_id,
                EmployeeShift.deleted_at.is_(None),
                Shift.deleted_at.is_(None),
            )
            .order_by(EmployeeShift.effective_from.desc())
        ).all()
        return [(a, s) for a, s in rows]

    def create(self, **kwargs) -> EmployeeShift:
        employee_shift = EmployeeShift(**kwargs)
        self.db.add(employee_shift)
        self.db.flush()
        return employee_shift


class HolidayRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, holiday_id: uuid.UUID, company_id: uuid.UUID) -> Holiday | None:
        return self.db.scalar(
            select(Holiday).where(
                Holiday.id == holiday_id,
                Holiday.company_id == company_id,
                Holiday.deleted_at.is_(None),
            )
        )

    def list_by_year(self, company_id: uuid.UUID, year: int) -> list[Holiday]:
        stmt = (
            select(Holiday)
            .where(
                Holiday.company_id == company_id,
                Holiday.deleted_at.is_(None),
                func.extract("year", Holiday.date) == year,
            )
            .order_by(Holiday.date.asc())
        )
        return list(self.db.scalars(stmt).all())

    def list_in_range(
        self,
        company_id: uuid.UUID,
        start_date: date,
        end_date: date,
        department_id: uuid.UUID | None,
        *,
        location_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
    ) -> list[Holiday]:
        """The holidays that are days off in [start_date, end_date] for one employee:
        mandatory ones for the whole company, the employee's department and the
        employee's location (Spec 11.3; WP38 adds the location), plus the optional ones
        that employee has taken. Without ``employee_id`` no optional holiday counts."""
        stmt = select(Holiday).where(
            Holiday.company_id == company_id,
            Holiday.deleted_at.is_(None),
            Holiday.date >= start_date,
            Holiday.date <= end_date,
            self.applies_clause(department_id, location_id),
            self.day_off_clause(employee_id),
        )
        return list(self.db.scalars(stmt).all())

    @staticmethod
    def applies_clause(
        department_id: uuid.UUID | None, location_id: uuid.UUID | None
    ) -> ColumnElement[bool]:
        """A holiday applies when its department (if any) and its location (if any) are
        the employee's."""
        dept: ColumnElement[bool] = Holiday.applies_to_department_id.is_(None)
        if department_id is not None:
            dept = or_(dept, Holiday.applies_to_department_id == department_id)
        loc: ColumnElement[bool] = Holiday.applies_to_location_id.is_(None)
        if location_id is not None:
            loc = or_(loc, Holiday.applies_to_location_id == location_id)
        return and_(dept, loc)

    @staticmethod
    def day_off_clause(employee_id: uuid.UUID | None) -> ColumnElement[bool]:
        mandatory = Holiday.is_optional.is_(False)
        if employee_id is None:
            return mandatory
        taken = (
            select(OptionalHolidayClaim.id)
            .where(
                OptionalHolidayClaim.holiday_id == Holiday.id,
                OptionalHolidayClaim.employee_id == employee_id,
                OptionalHolidayClaim.deleted_at.is_(None),
            )
            .exists()
        )
        return or_(mandatory, taken)

    def list_applicable_by_year(
        self,
        company_id: uuid.UUID,
        year: int,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
        *,
        optional_only: bool = False,
    ) -> list[Holiday]:
        stmt = select(Holiday).where(
            Holiday.company_id == company_id,
            Holiday.deleted_at.is_(None),
            func.extract("year", Holiday.date) == year,
            self.applies_clause(department_id, location_id),
        )
        if optional_only:
            stmt = stmt.where(Holiday.is_optional.is_(True))
        return list(self.db.scalars(stmt.order_by(Holiday.date.asc())).all())

    def list_on_date(self, company_id: uuid.UUID, day: date) -> list[Holiday]:
        stmt = select(Holiday).where(
            Holiday.company_id == company_id,
            Holiday.deleted_at.is_(None),
            Holiday.date == day,
        )
        return list(self.db.scalars(stmt).all())

    def has_live_claims(self, holiday_id: uuid.UUID) -> bool:
        stmt = select(OptionalHolidayClaim.id).where(
            OptionalHolidayClaim.holiday_id == holiday_id,
            OptionalHolidayClaim.deleted_at.is_(None),
        )
        return self.db.scalar(stmt.limit(1)) is not None

    # -- WP38: optional holiday claims -------------------------------------------------

    def add_claim(self, company_id: uuid.UUID, holiday_id: uuid.UUID, employee_id: uuid.UUID):
        claim = OptionalHolidayClaim(
            company_id=company_id, holiday_id=holiday_id, employee_id=employee_id
        )
        self.db.add(claim)
        self.db.flush()
        return claim

    def get_claim(self, company_id: uuid.UUID, claim_id: uuid.UUID) -> OptionalHolidayClaim | None:
        return self.db.scalar(
            select(OptionalHolidayClaim).where(
                OptionalHolidayClaim.id == claim_id,
                OptionalHolidayClaim.company_id == company_id,
                OptionalHolidayClaim.deleted_at.is_(None),
            )
        )

    def claims_for_employee_year(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, year: int
    ) -> list[tuple[OptionalHolidayClaim, Holiday]]:
        stmt = (
            select(OptionalHolidayClaim, Holiday)
            .join(Holiday, Holiday.id == OptionalHolidayClaim.holiday_id)
            .where(
                OptionalHolidayClaim.company_id == company_id,
                OptionalHolidayClaim.employee_id == employee_id,
                OptionalHolidayClaim.deleted_at.is_(None),
                Holiday.deleted_at.is_(None),
                func.extract("year", Holiday.date) == year,
            )
        )
        return [(c, h) for c, h in self.db.execute(stmt).all()]

    def claims_for_year(
        self, company_id: uuid.UUID, year: int
    ) -> list[tuple[OptionalHolidayClaim, Holiday, Employee]]:
        stmt = (
            select(OptionalHolidayClaim, Holiday, Employee)
            .join(Holiday, Holiday.id == OptionalHolidayClaim.holiday_id)
            .join(Employee, Employee.id == OptionalHolidayClaim.employee_id)
            .where(
                OptionalHolidayClaim.company_id == company_id,
                OptionalHolidayClaim.deleted_at.is_(None),
                Holiday.deleted_at.is_(None),
                func.extract("year", Holiday.date) == year,
            )
            .order_by(Holiday.date.asc(), Employee.first_name.asc())
        )
        return [(c, h, e) for c, h, e in self.db.execute(stmt).all()]

    def create(self, **kwargs) -> Holiday:
        holiday = Holiday(**kwargs)
        self.db.add(holiday)
        self.db.flush()
        return holiday

    def soft_delete(self, holiday: Holiday) -> None:
        holiday.deleted_at = utcnow()
        self.db.flush()


class LeaveTypeRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, leave_type_id: uuid.UUID, company_id: uuid.UUID) -> LeaveType | None:
        return self.db.scalar(
            select(LeaveType).where(
                LeaveType.id == leave_type_id,
                LeaveType.company_id == company_id,
                LeaveType.deleted_at.is_(None),
            )
        )

    def get_by_code(self, company_id: uuid.UUID, code: str) -> LeaveType | None:
        return self.db.scalar(
            select(LeaveType).where(
                LeaveType.company_id == company_id,
                func.lower(LeaveType.code) == code.lower(),
                LeaveType.deleted_at.is_(None),
            )
        )

    def get_by_name(self, company_id: uuid.UUID, name: str) -> LeaveType | None:
        return self.db.scalar(
            select(LeaveType).where(
                LeaveType.company_id == company_id,
                func.lower(LeaveType.name) == name.lower(),
                LeaveType.deleted_at.is_(None),
            )
        )

    def list_all(self, company_id: uuid.UUID, *, only_active: bool = False) -> list[LeaveType]:
        stmt = (
            select(LeaveType)
            .where(LeaveType.company_id == company_id, LeaveType.deleted_at.is_(None))
            .order_by(LeaveType.name.asc())
        )
        if only_active:
            stmt = stmt.where(LeaveType.is_active.is_(True))
        return list(self.db.scalars(stmt).all())

    def has_leaves_or_balances(self, leave_type_id: uuid.UUID) -> bool:
        has_leave = self.db.scalar(
            select(Leave.id).where(Leave.leave_type_id == leave_type_id).limit(1)
        )
        if has_leave is not None:
            return True
        return (
            self.db.scalar(
                select(LeaveBalance.id).where(LeaveBalance.leave_type_id == leave_type_id).limit(1)
            )
            is not None
        )

    def create(self, **kwargs) -> LeaveType:
        leave_type = LeaveType(**kwargs)
        self.db.add(leave_type)
        self.db.flush()
        return leave_type

    def update(self, leave_type: LeaveType, **kwargs) -> LeaveType:
        for key, value in kwargs.items():
            setattr(leave_type, key, value)
        self.db.flush()
        return leave_type


class LeaveRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, leave_id: uuid.UUID, company_id: uuid.UUID) -> Leave | None:
        return self.db.scalar(
            select(Leave).where(
                Leave.id == leave_id, Leave.company_id == company_id, Leave.deleted_at.is_(None)
            )
        )

    def get_for_update(self, leave_id: uuid.UUID, company_id: uuid.UUID) -> Leave | None:
        """Same lookup as `get_by_id`, holding a row lock until the caller commits."""
        return self.db.scalar(
            select(Leave)
            .where(Leave.id == leave_id, Leave.company_id == company_id, Leave.deleted_at.is_(None))
            .with_for_update()
        )

    def lock_employee(self, employee_id: uuid.UUID) -> None:
        """Serializes everything that checks and then writes one employee's leaves (overlap,
        pending days) by holding the employee row until the caller commits."""
        self.db.scalar(select(Employee.id).where(Employee.id == employee_id).with_for_update())

    def sum_pending_days(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        leave_type_id: uuid.UUID,
        year_start: date,
        year_end: date,
    ) -> Decimal:
        """Days of the employee's PENDING leaves of one type that start inside one leave year
        (a leave never crosses a leave year)."""
        total = self.db.scalar(
            select(func.coalesce(func.sum(Leave.total_days), 0)).where(
                Leave.company_id == company_id,
                Leave.employee_id == employee_id,
                Leave.leave_type_id == leave_type_id,
                Leave.status == LeaveStatus.pending,
                Leave.deleted_at.is_(None),
                Leave.start_date >= year_start,
                Leave.start_date <= year_end,
            )
        )
        return Decimal(total or 0)

    def get_overlapping(
        self,
        *,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        start_date: date,
        end_date: date,
    ) -> list[Leave]:
        """Spec 11.3 step 7: overlap against any existing `pending` or
        `approved` leave for this employee — `existing.start <= new.end AND
        existing.end >= new.start`."""
        stmt = select(Leave).where(
            Leave.company_id == company_id,
            Leave.employee_id == employee_id,
            Leave.deleted_at.is_(None),
            Leave.status.in_([LeaveStatus.pending, LeaveStatus.approved]),
            Leave.start_date <= end_date,
            Leave.end_date >= start_date,
        )
        return list(self.db.scalars(stmt).all())

    def list_leaves(
        self,
        *,
        company_id: uuid.UUID,
        allowed_employee_ids: list[uuid.UUID] | None,
        employee_id: uuid.UUID | None,
        status: LeaveStatus | None,
        leave_type_id: uuid.UUID | None,
        date_from: date | None,
        date_to: date | None,
        page_params: PageParams,
    ) -> tuple[list[Leave], int, int]:
        stmt = select(Leave).where(Leave.company_id == company_id, Leave.deleted_at.is_(None))
        if allowed_employee_ids is not None:
            stmt = stmt.where(Leave.employee_id.in_(allowed_employee_ids))
        if employee_id is not None:
            stmt = stmt.where(Leave.employee_id == employee_id)
        if status is not None:
            stmt = stmt.where(Leave.status == status)
        if leave_type_id is not None:
            stmt = stmt.where(Leave.leave_type_id == leave_type_id)
        if date_from is not None:
            stmt = stmt.where(Leave.end_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Leave.start_date <= date_to)
        stmt = stmt.order_by(Leave.start_date.desc())
        return paginate(self.db, stmt, page_params)

    def list_approved_overlapping(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        start_date: date,
        end_date: date,
    ) -> list[tuple[Leave, bool]]:
        """Approved leaves touching [start_date, end_date], each with its type's is_paid."""
        rows = self.db.execute(
            select(Leave, LeaveType.is_paid)
            .join(LeaveType, Leave.leave_type_id == LeaveType.id)
            .where(
                Leave.company_id == company_id,
                Leave.employee_id == employee_id,
                Leave.deleted_at.is_(None),
                Leave.status == LeaveStatus.approved,
                Leave.start_date <= end_date,
                Leave.end_date >= start_date,
            )
            .order_by(Leave.start_date)
        ).all()
        return [(leave, bool(is_paid)) for leave, is_paid in rows]

    def leaves_on(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, day: date
    ) -> list[tuple[Leave, str]]:
        """Package 22 (O45): every leave request covering one day, any status, with its
        leave type's name."""
        rows = self.db.execute(
            select(Leave, LeaveType.name)
            .join(LeaveType, LeaveType.id == Leave.leave_type_id)
            .where(
                Leave.company_id == company_id,
                Leave.employee_id == employee_id,
                Leave.start_date <= day,
                Leave.end_date >= day,
                Leave.deleted_at.is_(None),
            )
            .order_by(Leave.created_at.asc())
        ).all()
        return [(leave, name) for leave, name in rows]

    def approved_overlapping_many(
        self,
        company_id: uuid.UUID,
        employee_ids: list[uuid.UUID],
        start_date: date,
        end_date: date,
    ) -> dict[uuid.UUID, list[tuple[Leave, bool]]]:
        """Package 22 (O47): :meth:`list_approved_overlapping` for many people in one
        query, in the same order per person (start date)."""
        out: dict[uuid.UUID, list[tuple[Leave, bool]]] = {i: [] for i in employee_ids}
        if not employee_ids:
            return out
        rows = self.db.execute(
            select(Leave, LeaveType.is_paid)
            .join(LeaveType, Leave.leave_type_id == LeaveType.id)
            .where(
                Leave.company_id == company_id,
                Leave.employee_id.in_(employee_ids),
                Leave.deleted_at.is_(None),
                Leave.status == LeaveStatus.approved,
                Leave.start_date <= end_date,
                Leave.end_date >= start_date,
            )
            .order_by(Leave.start_date)
        ).all()
        for leave, is_paid in rows:
            out[leave.employee_id].append((leave, bool(is_paid)))
        return out

    def create(self, **kwargs) -> Leave:
        leave = Leave(**kwargs)
        self.db.add(leave)
        self.db.flush()
        return leave

    def update(self, leave: Leave, **kwargs) -> Leave:
        for key, value in kwargs.items():
            setattr(leave, key, value)
        self.db.flush()
        return leave


class LeaveHistoryRepository:
    """Whether a company has used leave at all (package 2.3: the leave year may only
    change before any leave balance or request exists)."""

    def __init__(self, db: Session):
        self.db = db

    def company_has_leave_history(self, company_id: uuid.UUID) -> bool:
        for model in (Leave, LeaveBalance):
            found = self.db.scalar(select(model.id).where(model.company_id == company_id).limit(1))
            if found is not None:
                return True
        return False


class LeaveBalanceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(
        self, employee_id: uuid.UUID, leave_type_id: uuid.UUID, year: int
    ) -> LeaveBalance | None:
        return self.db.scalar(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.leave_type_id == leave_type_id,
                LeaveBalance.year == year,
            )
        )

    def get_for_update(
        self, employee_id: uuid.UUID, leave_type_id: uuid.UUID, year: int
    ) -> LeaveBalance | None:
        """Same lookup as `get`, holding a row lock until the caller commits."""
        return self.db.scalar(
            select(LeaveBalance)
            .where(
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.leave_type_id == leave_type_id,
                LeaveBalance.year == year,
            )
            .with_for_update()
        )

    def create_if_missing(self, **kwargs) -> tuple[LeaveBalance, bool]:
        """Insert inside a savepoint; if another request created the same
        (employee, leave type, year) row first, return that row instead of
        failing. Returns (balance, created)."""
        try:
            with self.db.begin_nested():
                balance = LeaveBalance(**kwargs)
                self.db.add(balance)
                self.db.flush()
            return balance, True
        except IntegrityError:
            existing = self.get(kwargs["employee_id"], kwargs["leave_type_id"], kwargs["year"])
            if existing is None:
                raise
            return existing, False

    def list_for_company_year(
        self, company_id: uuid.UUID, year: int
    ) -> list[tuple[LeaveBalance, LeaveType, Employee]]:
        """Every balance of the company for one leave year, of live employees (7.3)."""
        rows = self.db.execute(
            select(LeaveBalance, LeaveType, Employee)
            .join(LeaveType, LeaveType.id == LeaveBalance.leave_type_id)
            .join(Employee, Employee.id == LeaveBalance.employee_id)
            .where(
                LeaveBalance.company_id == company_id,
                LeaveBalance.year == year,
                LeaveBalance.deleted_at.is_(None),
                Employee.deleted_at.is_(None),
            )
            .order_by(Employee.first_name, LeaveType.name)
        ).all()
        return [(b, lt, e) for b, lt, e in rows]

    def list_for_employee_year(self, employee_id: uuid.UUID, year: int) -> list[LeaveBalance]:
        stmt = select(LeaveBalance).where(
            LeaveBalance.employee_id == employee_id, LeaveBalance.year == year
        )
        return list(self.db.scalars(stmt).all())

    def create(self, **kwargs) -> LeaveBalance:
        balance = LeaveBalance(**kwargs)
        self.db.add(balance)
        self.db.flush()
        return balance

    def update(self, balance: LeaveBalance, **kwargs) -> LeaveBalance:
        for key, value in kwargs.items():
            setattr(balance, key, value)
        self.db.flush()
        return balance


class AttendancePolicyRepository:
    """Attendance policies and settled penalties (phase 7, package 7.1). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def list_policies(self, company_id: uuid.UUID) -> list[AttendancePolicy]:
        return list(
            self.db.scalars(
                select(AttendancePolicy)
                .where(
                    AttendancePolicy.company_id == company_id,
                    AttendancePolicy.deleted_at.is_(None),
                )
                .order_by(
                    AttendancePolicy.employee_id.is_(None),
                    and_(
                        AttendancePolicy.group_id.is_(None),
                        AttendancePolicy.department_id.is_(None),
                        AttendancePolicy.designation_id.is_(None),
                        AttendancePolicy.grade_id.is_(None),
                        AttendancePolicy.location_id.is_(None),
                        AttendancePolicy.user_role.is_(None),
                    ),
                    AttendancePolicy.priority,
                    func.lower(AttendancePolicy.name),
                )
            ).all()
        )

    def get(self, company_id: uuid.UUID, policy_id: uuid.UUID) -> AttendancePolicy | None:
        return self.db.scalar(
            select(AttendancePolicy).where(
                AttendancePolicy.id == policy_id,
                AttendancePolicy.company_id == company_id,
                AttendancePolicy.deleted_at.is_(None),
            )
        )

    def name_taken(
        self, company_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
    ) -> bool:
        stmt = select(AttendancePolicy.id).where(
            AttendancePolicy.company_id == company_id,
            func.lower(AttendancePolicy.name) == name.lower(),
            AttendancePolicy.deleted_at.is_(None),
        )
        if exclude is not None:
            stmt = stmt.where(AttendancePolicy.id != exclude)
        return self.db.scalar(stmt.limit(1)) is not None

    def target_taken(
        self,
        company_id: uuid.UUID,
        targets: dict[str, Any],
        exclude: uuid.UUID | None = None,
    ) -> bool:
        """Whether another live policy has exactly this target (all target columns
        equal; all NULL is the everyone-policy)."""
        stmt = select(AttendancePolicy.id).where(
            AttendancePolicy.company_id == company_id,
            AttendancePolicy.deleted_at.is_(None),
            *(
                getattr(AttendancePolicy, field).is_(None)
                if value is None
                else getattr(AttendancePolicy, field) == value
                for field, value in targets.items()
            ),
        )
        if exclude is not None:
            stmt = stmt.where(AttendancePolicy.id != exclude)
        return self.db.scalar(stmt.limit(1)) is not None

    def roles_by_user(self, company_id: uuid.UUID) -> dict[uuid.UUID, str]:
        """Each company user's system role, by user id."""
        rows = self.db.execute(
            select(User.id, User.role).where(User.company_id == company_id)
        ).all()
        return {uid: (role.value if hasattr(role, "value") else str(role)) for uid, role in rows}

    def add(self, row: AttendancePolicy | AttendancePenalty) -> None:
        self.db.add(row)
        self.db.flush()

    def active_employees(self, company_id: uuid.UUID) -> list[Employee]:
        return list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
            ).all()
        )

    def attendance_between(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, start: date, end: date
    ) -> list[Attendance]:
        return list(
            self.db.scalars(
                select(Attendance).where(
                    Attendance.company_id == company_id,
                    Attendance.employee_id == employee_id,
                    Attendance.deleted_at.is_(None),
                    Attendance.date >= start,
                    Attendance.date <= end,
                )
            ).all()
        )

    def penalties(
        self, company_id: uuid.UUID, month: date, employee_id: uuid.UUID | None = None
    ) -> list[AttendancePenalty]:
        stmt = select(AttendancePenalty).where(
            AttendancePenalty.company_id == company_id,
            AttendancePenalty.month == month,
            AttendancePenalty.deleted_at.is_(None),
        )
        if employee_id is not None:
            stmt = stmt.where(AttendancePenalty.employee_id == employee_id)
        return list(self.db.scalars(stmt.order_by(AttendancePenalty.created_at)).all())

    def settlement(self, company_id: uuid.UUID, month: date) -> AttendanceSettlement | None:
        return self.db.scalar(
            select(AttendanceSettlement).where(
                AttendanceSettlement.company_id == company_id,
                AttendanceSettlement.month == month,
                AttendanceSettlement.deleted_at.is_(None),
            )
        )

    def delete_penalty(self, row: AttendancePenalty) -> None:
        self.db.delete(row)

    def lop_days_for(self, company_id: uuid.UUID, employee_id: uuid.UUID, month: date) -> Decimal:
        """Settled penalty loss of pay of one employee and month (for payroll)."""
        total = self.db.scalar(
            select(func.coalesce(func.sum(AttendancePenalty.lop_days), 0)).where(
                AttendancePenalty.company_id == company_id,
                AttendancePenalty.employee_id == employee_id,
                AttendancePenalty.month == month,
                AttendancePenalty.deleted_at.is_(None),
            )
        )
        return Decimal(total or 0)

    def lop_days_for_many(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID], month: date
    ) -> dict[uuid.UUID, Decimal]:
        """Package 22 (O47): :meth:`lop_days_for` for many people in one query."""
        out = {employee_id: Decimal("0") for employee_id in employee_ids}
        if not employee_ids:
            return out
        rows = self.db.execute(
            select(AttendancePenalty.employee_id, func.sum(AttendancePenalty.lop_days))
            .where(
                AttendancePenalty.company_id == company_id,
                AttendancePenalty.employee_id.in_(employee_ids),
                AttendancePenalty.month == month,
                AttendancePenalty.deleted_at.is_(None),
            )
            .group_by(AttendancePenalty.employee_id)
        ).all()
        for employee_id, total in rows:
            out[employee_id] = Decimal(total or 0)
        return out


class WorkCalendarRepository:
    """Location work calendars (phase 7, package 7.2). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def list_calendars(self, company_id: uuid.UUID) -> list[WorkCalendar]:
        return list(
            self.db.scalars(
                select(WorkCalendar)
                .where(WorkCalendar.company_id == company_id, WorkCalendar.deleted_at.is_(None))
                .order_by(func.lower(WorkCalendar.name))
            ).all()
        )

    def get(self, company_id: uuid.UUID, calendar_id: uuid.UUID) -> WorkCalendar | None:
        return self.db.scalar(
            select(WorkCalendar).where(
                WorkCalendar.id == calendar_id,
                WorkCalendar.company_id == company_id,
                WorkCalendar.deleted_at.is_(None),
            )
        )

    def for_location(self, company_id: uuid.UUID, location_id: uuid.UUID) -> WorkCalendar | None:
        return self.db.scalar(
            select(WorkCalendar).where(
                WorkCalendar.company_id == company_id,
                WorkCalendar.location_id == location_id,
                WorkCalendar.deleted_at.is_(None),
            )
        )

    def add(self, row: WorkCalendar) -> None:
        self.db.add(row)
        self.db.flush()
