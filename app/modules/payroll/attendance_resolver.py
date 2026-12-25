"""O47 (package 22): the one place a month's attendance becomes day states and loss of pay.

The pay run, its loss-of-pay corrections, the six-step pay run's attendance screens and the
HR attendance report all call :class:`MonthAttendanceResolver`. Nothing else classifies a
day or counts loss of pay, so the report cannot show HR a figure the pay run does not pay.

Business rules only: the resolver reads through repositories and never writes.
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.modules.identity.models import (
    AttendancePayMode,
    PayrollWorkingDaysBasis,
    WorkedHoursBasis,
)
from app.modules.time_leave.models import AttendanceStatus, Leave

_ONE = Decimal("1")
_HALF = Decimal("0.5")
_ZERO = Decimal("0")


class DayState(str, enum.Enum):
    """The state a report cell shows (O43). ``not_employed``: before joining or after the
    approved last working day."""

    present = "present"
    absent = "absent"
    half_day = "half_day"
    leave = "leave"
    holiday = "holiday"
    week_off = "week_off"
    missed_punch = "missed_punch"
    awaiting_correction = "awaiting_correction"
    not_employed = "not_employed"


#: An attendance status, read on its own, as a day state.
_STATUS_STATE: dict[AttendanceStatus, DayState] = {
    AttendanceStatus.present: DayState.present,
    AttendanceStatus.wfh: DayState.present,
    AttendanceStatus.absent: DayState.absent,
    AttendanceStatus.half_day: DayState.half_day,
    AttendanceStatus.on_leave: DayState.leave,
    AttendanceStatus.holiday: DayState.holiday,
    AttendanceStatus.weekend: DayState.week_off,
    AttendanceStatus.mispunch: DayState.missed_punch,
    AttendanceStatus.pending_regularization: DayState.awaiting_correction,
}

#: Box 5 ``attendance.missed_punch_pay``: the loss of pay of a day left as a missed punch
#: or awaiting a correction when the run reads the month.
_MISSED_PUNCH_LOP: dict[str, Decimal] = {
    "not_deducted": _ZERO,
    "half_day": _HALF,
    "full_day": _ONE,
}

#: The calendar kind of a non-working day as a day state (``LeaveService.day_kinds``).
_KIND_STATE = {"holiday": DayState.holiday, "week_off": DayState.week_off}


@dataclass(frozen=True)
class ResolvedDay:
    """One person's day: its state, the loss of pay and paid leave it carries, and the
    hours worked on the company's worked-hours basis. ``deferred``: after the attendance
    cut-off, so its loss of pay is settled by next month's correction, not this run."""

    date: date
    state: DayState
    lop: Decimal
    paid_leave: Decimal
    hours: Decimal | None
    deferred: bool = False


@dataclass(frozen=True)
class AttendanceSummary:
    lop_days: Decimal
    absent_days: Decimal
    half_days: Decimal
    paid_leave_days: Decimal
    # The loss of pay of each date, so that a month split across salary rows charges every
    # such day at the daily rate of the segment that contains it (5.3 / 5.4, B3).
    lop_by_date: tuple[tuple[date, Decimal], ...] = ()
    #: Package 22: every date of the month with its state (O43).
    days: tuple[ResolvedDay, ...] = ()


@dataclass(frozen=True)
class MonthAttendance:
    """One employee's month as the pay run computes it."""

    working_days: Decimal
    working_dates: list[date]
    summary: AttendanceSummary
    #: Loss of pay the run deducts: attendance and leave, settled penalties, and the
    #: six-step pay run's LOP adjustment (P23).
    lop_days: Decimal
    lop_by_date: tuple[tuple[date, Decimal], ...]
    #: Settled attendance-penalty days included in ``lop_days`` (8.2).
    penalty_lop_days: Decimal = _ZERO
    #: P23: the adjustment HR saved on the LOP summary, as applied (after clamping).
    lop_adjustment_days: Decimal = _ZERO

    @property
    def actual_lop_days(self) -> Decimal:
        """P23 "Actual LOP": what attendance, leave and penalties give, before HR's
        adjustment."""
        return self.lop_days - self.lop_adjustment_days

    @property
    def paid_days(self) -> Decimal:
        """The days the run pays as present: working days less loss of pay and paid
        leave, never below zero."""
        return max(Decimal("0.0"), self.working_days - self.lop_days - self.summary.paid_leave_days)

    @property
    def days_present(self) -> Decimal:
        """Days actually attended: a present day 1, a half day 0.5 (O44)."""
        return sum(
            (
                _ONE if d.state == DayState.present else _HALF
                for d in self.summary.days
                if d.state in (DayState.present, DayState.half_day)
            ),
            _ZERO,
        )

    @property
    def total_hours(self) -> Decimal:
        return sum((d.hours for d in self.summary.days if d.hours is not None), _ZERO)


def _observed_state(
    status: AttendanceStatus | None, kind: str | None, *, working: bool
) -> DayState:
    """The state of a day nothing else decides: a non-working day shows its calendar kind
    unless the person worked; a working day with no row is absent."""
    if not working:
        if status in (AttendanceStatus.present, AttendanceStatus.wfh, AttendanceStatus.half_day):
            return _STATUS_STATE[status]
        return _KIND_STATE.get(kind or "", DayState.week_off)
    if status is None:
        return DayState.absent
    return _STATUS_STATE[status]


def summarise_attendance(
    *,
    month_start: date,
    month_end: date,
    working_dates: list[date],
    joined_on: date,
    last_working_date: date | None,
    attendance: dict[date, AttendanceStatus],
    leaves: list[tuple[Leave, bool]],
    attendance_exempt: bool,
    pay_mode: AttendancePayMode = AttendancePayMode.fixed,
    worked_hours_basis: WorkedHoursBasis = WorkedHoursBasis.intervals,
    full_day_hours: Decimal = Decimal("8"),
    attendance_hours: dict[date, tuple[Decimal | None, Decimal | None]] | None = None,
    lop_cutoff: date | None = None,
    day_kinds: Mapping[date, str] | None = None,
    missed_punch_lop: Decimal = _ZERO,
) -> AttendanceSummary:
    """Loss of pay for one employee and month, one date at a time so that no date is counted
    twice. A calendar day before joining or after the approved last working date is loss of
    pay. On a working date, an approved leave decides (unpaid = loss of pay, paid = none) and
    attendance is not looked at; otherwise a missing or `absent` row is a full day and a
    `half_day` row half a day. Weekends and holidays are never loss of pay. Mispunch and
    pending_regularization rows cost `missed_punch_lop` (box 5, default nothing).

    WP40: with `lop_cutoff`, a date after it while employed is not loss of pay this month
    (absence and unpaid leave there are recovered by the next run's correction); days
    before joining or after leaving still are.

    Package 22: every date also gets its state (O43) from the same branch that decides its
    loss of pay, so a report cell and the pay run cannot disagree."""
    working = set(working_dates)
    kinds = day_kinds or {}
    hours_of = attendance_hours or {}
    leave_on: dict[date, tuple[bool, Decimal]] = {}
    for leave, is_paid in leaves:
        fraction = _HALF if leave.is_half_day else _ONE
        day = max(leave.start_date, month_start)
        stop = min(leave.end_date, month_end)
        while day <= stop:
            leave_on.setdefault(day, (is_paid, fraction))
            day += timedelta(days=1)

    lop = absent = half = paid_leave = _ZERO
    lop_dates: list[tuple[date, Decimal]] = []
    resolved: list[ResolvedDay] = []
    day = month_start
    while day <= month_end:
        lop_before = lop
        paid_before = paid_leave
        status = attendance.get(day)
        worked, span = hours_of.get(day, (None, None))
        day_hours = worked if worked_hours_basis == WorkedHoursBasis.intervals else span
        deferred = False
        if day < joined_on or (last_working_date is not None and day > last_working_date):
            lop += _ONE
            state = DayState.not_employed
        elif lop_cutoff is not None and day > lop_cutoff:
            # after the attendance cut-off: settled by next month's correction
            deferred = True
            state = (
                DayState.leave
                if day in working and day in leave_on
                else _observed_state(status, kinds.get(day), working=day in working)
            )
        elif day in working:
            covered = leave_on.get(day)
            if covered is not None:
                is_paid, fraction = covered
                if is_paid:
                    paid_leave += fraction
                else:
                    lop += fraction
                state = DayState.leave
            elif attendance_exempt:
                state = DayState.present if status is None else _STATUS_STATE[status]
            else:
                state = _observed_state(status, kinds.get(day), working=True)
                if status is None or status == AttendanceStatus.absent:
                    lop += _ONE
                    absent += _ONE
                elif status == AttendanceStatus.half_day:
                    lop += _HALF
                    half += _ONE
                elif status in (
                    AttendanceStatus.mispunch,
                    AttendanceStatus.pending_regularization,
                ):
                    # Box 5 `attendance.missed_punch_pay`: 0 (paid), 0.5 or 1 day.
                    lop += missed_punch_lop
                elif (
                    status == AttendanceStatus.present
                    and pay_mode == AttendancePayMode.hourly_prorata
                    and attendance_hours is not None
                    and full_day_hours > _ZERO
                ):
                    if day_hours is not None and day_hours < full_day_hours:
                        shortfall = ((full_day_hours - day_hours) / full_day_hours).quantize(
                            Decimal("0.0001"), rounding=ROUND_HALF_UP
                        )
                        lop += max(_ZERO, min(_ONE, shortfall))
        else:
            state = _observed_state(status, kinds.get(day), working=False)
        if lop != lop_before:
            lop_dates.append((day, lop - lop_before))
        resolved.append(
            ResolvedDay(
                date=day,
                state=state,
                lop=lop - lop_before,
                paid_leave=paid_leave - paid_before,
                hours=day_hours,
                deferred=deferred,
            )
        )
        day += timedelta(days=1)
    return AttendanceSummary(lop, absent, half, paid_leave, tuple(lop_dates), tuple(resolved))


def _peel(
    lop_by_date: tuple[tuple[date, Decimal], ...], amount: Decimal
) -> tuple[tuple[date, Decimal], ...]:
    """Take ``amount`` days of loss of pay off the latest dates first (a negative P23
    adjustment), so no date is left with a negative charge."""
    out: list[tuple[date, Decimal]] = []
    left = amount
    for day, days in sorted(lop_by_date, key=lambda item: item[0], reverse=True):
        taken = min(days, left)
        left -= taken
        if days - taken > _ZERO:
            out.append((day, days - taken))
    return tuple(sorted(out, key=lambda item: item[0]))


def apply_month_charges(
    *,
    summary: AttendanceSummary,
    working_days: Decimal,
    penalty_days: Decimal,
    adjustment_days: Decimal | None,
    charged_on: date,
) -> tuple[Decimal, tuple[tuple[date, Decimal], ...], Decimal, Decimal]:
    """The month's loss of pay after settled penalties (8.2) and HR's P23 adjustment.

    A penalty is never more than the days still paid; it is charged on the last day
    employed. The adjustment may be negative ("deduct less"); the result never goes below
    zero nor above the days not on paid leave. A positive adjustment is charged on the
    last day employed, a negative one comes off the latest loss-of-pay dates.

    Returns (lop_days, lop_by_date, penalty applied, adjustment applied)."""
    lop_days = summary.lop_days
    lop_by_date = summary.lop_by_date
    penalty = min(penalty_days, max(_ZERO, working_days - lop_days - summary.paid_leave_days))
    if penalty > _ZERO:
        lop_days += penalty
        lop_by_date = (*lop_by_date, (charged_on, penalty))
    else:
        penalty = _ZERO
    applied = _ZERO
    if adjustment_days is not None and adjustment_days != _ZERO:
        ceiling = max(lop_days, working_days - summary.paid_leave_days)
        target = max(_ZERO, min(ceiling, lop_days + adjustment_days))
        applied = target - lop_days
        if applied > _ZERO:
            lop_by_date = (*lop_by_date, (charged_on, applied))
        elif applied < _ZERO:
            lop_by_date = _peel(lop_by_date, -applied)
        lop_days = target
    return lop_days, lop_by_date, penalty, applied


def attendance_cutoff(db: Session, company_id: uuid.UUID, year: int, month: int) -> date | None:
    """WP40: the attendance cut-off date of the month (setting
    ``payroll.attendance_cutoff_day``), None when it is 0 (the month end). The pay run and
    the attendance report both read it here."""
    from app.modules.identity.service import SettingsService

    day = int(SettingsService(db).value(company_id, "payroll.attendance_cutoff_day"))
    return date(year, month, day) if day else None


def approved_last_working_date(emp: Any) -> date | None:
    """The last working day an approved resignation fixed, else None."""
    from app.modules.hr.models import ResignationStatus

    if emp.resignation_status == ResignationStatus.approved:
        return emp.last_working_date
    return None


def payroll_population(
    db: Session, company_id: uuid.UUID, month_start: date, month_end: date
) -> list[Any]:
    """Who a month's regular run looks at: every active employee, then the people who left
    during the month (8.2: inactive by now, their final month is still paid). The run
    skips anyone not employed in the month; :func:`employed_in_month` says who that is."""
    from app.core.pagination import PageParams
    from app.modules.hr.repository import EmployeeRepository
    from app.modules.payroll.repository import PayrollRunRepository

    employee_repo = EmployeeRepository(db)
    employees: list[Any] = []
    page = 1
    while True:
        batch, _, pages = employee_repo.list_employees(
            company_id=company_id,
            q=None,
            department_id=None,
            is_active=True,
            level=None,
            employment_type=None,
            reporting_manager_id=None,
            sort=None,
            page_params=PageParams(page=page, limit=1000),
        )
        employees.extend(batch)
        if page >= pages:
            break
        page += 1
    seen = {e.id for e in employees}
    employees.extend(
        e
        for e in PayrollRunRepository(db).leavers_in_month(company_id, month_start, month_end)
        if e.id not in seen
    )
    return employees


def employed_in_month(emp: Any, month_start: date, month_end: date) -> bool:
    """Joined by the month's end and not gone (approved last day) before its start."""
    last_working_date = approved_last_working_date(emp)
    return emp.hire_date <= month_end and (
        last_working_date is None or last_working_date >= month_start
    )


class MonthAttendanceResolver:
    """Resolves employees' months the way the pay run pays them. Everything the month
    needs is read once per call to :meth:`resolve_many`, for every employee at once (the
    report resolves a whole company; the run resolves one person through the same path)."""

    def __init__(self, db: Session, company_id: uuid.UUID):
        from app.modules.identity.service import CompanySettingsReader, SettingsService
        from app.modules.payroll.payrun_steps_repository import PayrunStepsRepository
        from app.modules.time_leave.repository import (
            AttendancePolicyRepository,
            AttendanceRepository,
            LeaveRepository,
        )
        from app.modules.time_leave.service import LeaveService, WorkCalendarResolver

        self.db = db
        self.company_id = company_id
        self.attendance_repo = AttendanceRepository(db)
        self.leave_repo = LeaveRepository(db)
        self.penalty_repo = AttendancePolicyRepository(db)
        self.steps_repo = PayrunStepsRepository(db)
        self.leave_service = LeaveService(db)
        # One resolver is one batch (a run, a report request): nothing writes settings
        # while it works, so each setting and its overrides are read once.
        self.settings = SettingsService(db, cache=True)
        self.settings_row = CompanySettingsReader(db).get_by_company(company_id)
        self.calendar = WorkCalendarResolver(db, company_id, self.settings_row, self.settings)

    def resolve(
        self,
        emp: Any,
        month_start: date,
        month_end: date,
        *,
        lop_cutoff: date | None = None,
    ) -> MonthAttendance:
        return self.resolve_many([emp], month_start, month_end, lop_cutoff=lop_cutoff)[emp.id]

    def resolve_many(
        self,
        employees: Iterable[Any],
        month_start: date,
        month_end: date,
        *,
        lop_cutoff: date | None = None,
    ) -> dict[uuid.UUID, MonthAttendance]:
        people = list(employees)
        ids = [e.id for e in people]
        rows = self.attendance_repo.month_rows(self.company_id, ids, month_start, month_end)
        leaves = self.leave_repo.approved_overlapping_many(
            self.company_id, ids, month_start, month_end
        )
        penalties = self.penalty_repo.lop_days_for_many(self.company_id, ids, month_start)
        adjustments = {
            row.employee_id: row.lop_adjustment_days
            for row in self.steps_repo.list_lop_summaries(
                self.company_id, month_start.year, month_start.month
            )
            if row.lop_adjustment_days is not None
        }
        return {
            emp.id: self._one(
                emp,
                month_start,
                month_end,
                lop_cutoff,
                rows[emp.id],
                leaves[emp.id],
                penalties[emp.id],
                adjustments.get(emp.id),
            )
            for emp in people
        }

    def _one(
        self,
        emp: Any,
        month_start: date,
        month_end: date,
        lop_cutoff: date | None,
        rows: dict[date, tuple[AttendanceStatus, Decimal | None, Decimal | None]],
        leaves: list[tuple[Leave, bool]],
        penalty_days: Decimal,
        adjustment_days: Decimal | None,
    ) -> MonthAttendance:
        kinds = self.leave_service._day_kinds(
            self.company_id,
            self.settings_row,
            emp.department_id,
            month_start,
            month_end,
            emp,
            self.calendar,
        )
        working_dates = [d for d, kind in kinds.items() if kind == "working"]
        basis = (
            getattr(self.settings_row, "payroll_working_days_basis", None)
            or PayrollWorkingDaysBasis.calendar_days
        )
        if basis == PayrollWorkingDaysBasis.calendar_days:
            working_days = Decimal(str(month_end.day))
        elif basis == PayrollWorkingDaysBasis.working_days:
            working_days = Decimal(str(len(working_dates)))
        elif basis == PayrollWorkingDaysBasis.fixed_30:
            working_days = Decimal("30.0")
        else:
            raise ValueError(f"Unsupported payroll working days basis: {basis}")

        value_for = self.settings.value_for
        pay_mode = (
            AttendancePayMode(emp.attendance_pay_mode)
            if getattr(emp, "attendance_pay_mode", None) is not None
            else AttendancePayMode(str(value_for(self.company_id, "attendance.pay_mode", emp)))
        )
        last_working_date = approved_last_working_date(emp)
        summary = summarise_attendance(
            month_start=month_start,
            month_end=month_end,
            working_dates=working_dates,
            joined_on=emp.hire_date,
            last_working_date=last_working_date,
            attendance={d: r[0] for d, r in rows.items()},
            leaves=leaves,
            attendance_exempt=emp.is_attendance_exempt,
            pay_mode=pay_mode,
            worked_hours_basis=WorkedHoursBasis(
                str(value_for(self.company_id, "attendance.worked_hours_basis", emp))
            ),
            full_day_hours=Decimal(
                str(value_for(self.company_id, "attendance.full_day_hours", emp))
            ),
            attendance_hours={d: (r[1], r[2]) for d, r in rows.items()},
            lop_cutoff=lop_cutoff,
            day_kinds=kinds,
            missed_punch_lop=_MISSED_PUNCH_LOP[
                str(value_for(self.company_id, "attendance.missed_punch_pay", emp))
            ],
        )
        lop_days, lop_by_date, penalty, applied = apply_month_charges(
            summary=summary,
            working_days=working_days,
            penalty_days=penalty_days,
            adjustment_days=adjustment_days,
            charged_on=min(last_working_date or month_end, month_end),
        )
        return MonthAttendance(
            working_days=working_days,
            working_dates=working_dates,
            summary=summary,
            lop_days=lop_days,
            lop_by_date=lop_by_date,
            penalty_lop_days=penalty,
            lop_adjustment_days=applied,
        )
