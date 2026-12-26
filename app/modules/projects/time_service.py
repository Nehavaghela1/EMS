import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.core.timezone import company_today
from app.modules.identity.models import User
from app.modules.projects.models import RunningTimer, Task
from app.modules.projects.time_repository import ProjectTimeRepository
from app.modules.projects.time_schemas import (
    EmployeeUtilizationRow,
    IssueCreateRequest,
    IssueResponse,
    PlanVsActualResponse,
    PlanVsActualRow,
    RunningTimerResponse,
    TimerStopResponse,
    UtilizationResponse,
    WeeklyGridCellInput,
    WeeklyGridResponse,
    WeeklyGridRow,
)

if TYPE_CHECKING:
    from app.modules.projects.service import ProjectService

TWO_PLACES = Decimal("0.01")
MINUTES_PER_HOUR = Decimal(60)


@dataclass(frozen=True)
class TimesheetRules:
    """Package 25, phase 2: the timesheet settings that decide whether time may be logged.
    Read from the company's settings, never the catalogue default alone."""

    allow_future_dates: bool
    lookback_days: int
    description_required: bool
    granularity_minutes: int
    max_per_day: Decimal
    max_per_week: Decimal
    billable_by_default: bool

    @classmethod
    def of(cls, values: dict[str, Any]) -> "TimesheetRules":
        return cls(
            allow_future_dates=bool(values["timesheet.allow_future_dates"]),
            lookback_days=int(values["timesheet.edit_lookback_days"]),
            description_required=bool(values["timesheet.mandatory_description"]),
            granularity_minutes=int(values["timesheet.min_granularity_minutes"]),
            max_per_day=Decimal(str(values["timesheet.max_hours_per_day"])),
            max_per_week=Decimal(str(values["timesheet.max_hours_per_week"])),
            billable_by_default=bool(values["timesheet.billable_by_default"]),
        )

    def check_date(self, on: date, today: date) -> None:
        if on > today and not self.allow_future_dates:
            raise ValidationError("Time entry date cannot be in the future.")
        if (today - on).days > self.lookback_days:
            raise ValidationError(
                f"Time entry date cannot be older than {self.lookback_days} days."
            )

    def check_description(self, text: str | None) -> str | None:
        desc = (text or "").strip()
        if len(desc) > 500:
            raise ValidationError("Description must be at most 500 characters.")
        if not desc:
            if self.description_required:
                raise ValidationError("Description must be between 1 and 500 characters.")
            return None
        return desc

    def check_hours(self, hours: Decimal) -> None:
        if hours <= Decimal("0.00") or hours > Decimal("24.00"):
            raise ValidationError("Hours must be greater than 0 and at most 24.")
        minutes = (hours * MINUTES_PER_HOUR).quantize(Decimal(1), ROUND_HALF_UP)
        if self.granularity_minutes > 1 and minutes % self.granularity_minutes:
            raise ValidationError(f"Hours must be in steps of {self.granularity_minutes} minutes.")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_elapsed_seconds(
    started_at: datetime,
    accumulated_seconds: int,
    paused_at: datetime | None,
    now: datetime,
) -> int:
    """Compute total elapsed seconds across pause/resume cycles."""
    if paused_at is not None:
        return max(0, accumulated_seconds)
    delta = int((_ensure_utc(now) - _ensure_utc(started_at)).total_seconds())
    return max(0, accumulated_seconds + max(0, delta))


def should_auto_stop(
    started_at: datetime,
    paused_at: datetime | None,
    idle_limit_minutes: int,
    now: datetime,
) -> bool:
    """Return True if an active (unpaused) timer has exceeded the idle limit."""
    if paused_at is not None:
        return False
    if idle_limit_minutes <= 0:
        return False
    elapsed_since_start = (_ensure_utc(now) - _ensure_utc(started_at)).total_seconds()
    return elapsed_since_start >= idle_limit_minutes * 60


def seconds_to_billable_hours(total_seconds: int, min_granularity_minutes: int = 1) -> Decimal:
    """Convert seconds to Decimal hours rounded to 2 decimal places (ROUND_HALF_UP)."""
    if total_seconds <= 0:
        # A timer stopped at once still logs one step, never a sliver below it.
        total_seconds = 1
    granularity_sec = max(1, min_granularity_minutes) * 60
    if min_granularity_minutes > 1:
        # Round up to nearest granularity block if > 0
        blocks = (total_seconds + granularity_sec - 1) // granularity_sec
        effective_seconds = blocks * granularity_sec
    else:
        effective_seconds = total_seconds
    hours = (Decimal(effective_seconds) / Decimal(3600)).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )
    return max(Decimal("0.01"), min(Decimal("24.00"), hours))


def compute_overtime_amount(hours: Decimal, hourly_rate: Decimal, multiplier: Decimal) -> Decimal:
    """Compute overtime amount using Decimal ROUND_HALF_UP."""
    return (hours * hourly_rate * multiplier).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def compute_utilization_pct(logged_hours: Decimal, capacity_hours: Decimal) -> Decimal:
    """Compute utilization percentage against capacity."""
    if capacity_hours <= Decimal("0"):
        return Decimal("0.00")
    return ((logged_hours / capacity_hours) * Decimal("100")).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )


def classify_utilization(
    utilization_pct: Decimal, optimal_min_pct: int, optimal_max_pct: int
) -> str:
    """Classify utilization as under_utilized, optimal, or over_allocated."""
    if utilization_pct > Decimal(optimal_max_pct):
        return "over_allocated"
    if utilization_pct >= Decimal(optimal_min_pct):
        return "optimal"
    return "under_utilized"


def check_daily_weekly_limits(
    day_hours: Decimal,
    week_hours: Decimal,
    max_daily: Decimal,
    max_weekly: Decimal,
) -> None:
    """Raise ValidationError naming the limit if daily or weekly max is exceeded."""
    if day_hours > max_daily:
        raise ValidationError(
            f"Daily hours ({day_hours}h) exceed the configured maximum of {max_daily}h/day"
        )
    if week_hours > max_weekly:
        raise ValidationError(
            f"Weekly hours ({week_hours}h) exceed the configured maximum of {max_weekly}h/week"
        )


class ProjectTimeService:
    """The timer, weekly grid, utilization, plan-vs-actual and issues (Projects pass 2).

    Package 25, phase 2: these routes queried an async session that never existed, so
    every one answered 500. Now sync. Writes go through ``ProjectService`` so the timer
    and the grid obey exactly the rules a manual time entry does (membership, locked
    entries, the timesheet settings), and reads honour the company's settings."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = ProjectTimeRepository(db)

    def _projects(self) -> "ProjectService":
        from app.modules.projects.service import ProjectService

        return ProjectService(self.db)

    def _values(self, company_id: uuid.UUID) -> dict[str, Any]:
        return self._projects().settings_values(company_id)

    def employee_for(self, actor: User) -> uuid.UUID:
        emp = self.repo.employee_for_user(actor.company_id, actor.id)
        if emp is None:
            raise NotFoundError("Employee profile not found for current user")
        return emp.id

    # --- the timer ------------------------------------------------------------------

    @staticmethod
    def _timer_out(timer: RunningTimer, elapsed: int) -> RunningTimerResponse:
        return RunningTimerResponse(
            id=timer.id,
            company_id=timer.company_id,
            user_id=timer.user_id,
            employee_id=timer.employee_id,
            project_id=timer.project_id,
            task_id=timer.task_id,
            started_at=timer.started_at,
            accumulated_seconds=timer.accumulated_seconds,
            paused_at=timer.paused_at,
            pause_note=timer.pause_note,
            is_paused=timer.paused_at is not None,
            elapsed_seconds=elapsed,
        )

    def _finalize(
        self,
        actor: User,
        timer: RunningTimer,
        now: datetime,
        values: dict[str, Any],
        auto_stopped: bool = False,
    ) -> uuid.UUID:
        """Turn the timer into a draft time entry through the manual-entry rules, and
        delete the timer in the same commit. A refused entry keeps the timer."""
        from app.modules.projects.schemas import TimeEntryCreate

        idle = int(values["timesheet.timer_idle_limit_minutes"])
        if auto_stopped:
            total = timer.accumulated_seconds + idle * 60
        else:
            total = compute_elapsed_seconds(
                timer.started_at, timer.accumulated_seconds, timer.paused_at, now
            )
        hours = seconds_to_billable_hours(total, int(values["timesheet.min_granularity_minutes"]))
        task = self.repo.task(timer.company_id, timer.task_id) if timer.task_id else None
        note = (timer.pause_note or "").strip()
        description = note or (f"Timer: {task.title}" if task else "Timer")
        self.repo.delete(timer)
        created = self._projects().create_time_entry(
            timer.company_id,
            timer.employee_id,
            TimeEntryCreate(
                project_id=timer.project_id,
                task_id=timer.task_id,
                date=company_today(self.db, timer.company_id, now=now),
                hours=hours,
                description=description[:500],
                is_billable=None,
                overtime_multiplier=None,
            ),
            actor=actor,
        )
        if auto_stopped or note:
            entry = self._projects().repo.get_time_entry_by_id(timer.company_id, created.id)
            if entry is not None:
                entry.is_auto_stopped = auto_stopped
                entry.pause_note = note or None
                self.db.commit()
        return created.id

    def get_running_timer(
        self, actor: User, now: datetime | None = None
    ) -> RunningTimerResponse | None:
        now = now or utcnow()
        timer = self.repo.timer_for_user(actor.company_id, actor.id)
        if not timer:
            return None
        values = self._values(actor.company_id)
        idle = int(values["timesheet.timer_idle_limit_minutes"])
        if should_auto_stop(timer.started_at, timer.paused_at, idle, now):
            self._finalize(actor, timer, now, values, auto_stopped=True)
            return None
        return self._timer_out(
            timer,
            compute_elapsed_seconds(
                timer.started_at, timer.accumulated_seconds, timer.paused_at, now
            ),
        )

    def start_timer(
        self, actor: User, task_id: uuid.UUID, now: datetime | None = None
    ) -> RunningTimerResponse:
        now = now or utcnow()
        employee_id = self.employee_for(actor)
        task = self.repo.task(actor.company_id, task_id)
        if task is None:
            raise NotFoundError("Task not found")
        # The same rules as logging the time by hand, checked now rather than at stop.
        self._projects().assert_may_log(
            actor.company_id, employee_id, task.project_id, task.id, actor
        )
        existing = self.repo.timer_for_user(actor.company_id, actor.id)
        if existing:
            values = self._values(actor.company_id)
            if values["timesheet.second_start_behavior"] == "refuse":
                raise ConflictError(
                    "Another timer is already running. Stop it before starting a new one."
                )
            self._finalize(actor, existing, now, values)
        timer = RunningTimer(
            company_id=actor.company_id,
            user_id=actor.id,
            employee_id=employee_id,
            project_id=task.project_id,
            task_id=task.id,
            started_at=now,
            accumulated_seconds=0,
            # The running_timers migration gave these no database default.
            created_at=now,
            updated_at=now,
        )
        self.repo.add(timer)
        self.db.commit()
        self.db.refresh(timer)
        return self._timer_out(timer, 0)

    def pause_timer(
        self, actor: User, pause_note: str | None = None, now: datetime | None = None
    ) -> RunningTimerResponse:
        now = now or utcnow()
        timer = self.repo.timer_for_user(actor.company_id, actor.id)
        if not timer:
            raise NotFoundError("No running timer found")
        if timer.paused_at is None:
            timer.accumulated_seconds = compute_elapsed_seconds(
                timer.started_at, timer.accumulated_seconds, None, now
            )
            timer.paused_at = now
        if pause_note is not None:
            timer.pause_note = pause_note
        self.db.commit()
        self.db.refresh(timer)
        return self._timer_out(timer, timer.accumulated_seconds)

    def resume_timer(self, actor: User, now: datetime | None = None) -> RunningTimerResponse:
        now = now or utcnow()
        timer = self.repo.timer_for_user(actor.company_id, actor.id)
        if not timer:
            raise NotFoundError("No running timer found")
        if timer.paused_at is not None:
            timer.paused_at = None
            timer.started_at = now
        self.db.commit()
        self.db.refresh(timer)
        return self._timer_out(timer, timer.accumulated_seconds)

    def stop_timer(self, actor: User, now: datetime | None = None) -> TimerStopResponse:
        now = now or utcnow()
        timer = self.repo.timer_for_user(actor.company_id, actor.id)
        if not timer:
            raise NotFoundError("No running timer found")
        values = self._values(actor.company_id)
        idle = int(values["timesheet.timer_idle_limit_minutes"])
        auto = should_auto_stop(timer.started_at, timer.paused_at, idle, now)
        entry_id = self._finalize(actor, timer, now, values, auto_stopped=auto)
        entry = self._projects().repo.get_time_entry_by_id(actor.company_id, entry_id)
        assert entry is not None
        return TimerStopResponse(
            time_entry_id=entry.id,
            hours=entry.hours,
            is_auto_stopped=entry.is_auto_stopped,
            pause_note=entry.pause_note,
        )

    # --- the weekly grid ------------------------------------------------------------

    def get_weekly_grid(self, actor: User, week_start: date) -> WeeklyGridResponse:
        employee_id = self.employee_for(actor)
        dates = [week_start + timedelta(days=i) for i in range(7)]
        rows_map: dict[uuid.UUID, WeeklyGridRow] = {}
        col_totals: dict[str, Decimal] = {d.isoformat(): Decimal("0.00") for d in dates}
        for entry, task, project in self.repo.grid_rows(
            actor.company_id, employee_id, week_start, dates[-1]
        ):
            if task.id not in rows_map:
                rows_map[task.id] = WeeklyGridRow(
                    task_id=task.id,
                    task_title=task.title,
                    project_id=project.id,
                    project_name=project.name,
                    days={d.isoformat(): Decimal("0.00") for d in dates},
                    row_total=Decimal("0.00"),
                )
            key = entry.date.isoformat()
            row = rows_map[task.id]
            row.days[key] = (row.days[key] + entry.hours).quantize(TWO_PLACES, ROUND_HALF_UP)
            row.row_total = (row.row_total + entry.hours).quantize(TWO_PLACES, ROUND_HALF_UP)
            col_totals[key] = (col_totals[key] + entry.hours).quantize(TWO_PLACES, ROUND_HALF_UP)
        return WeeklyGridResponse(
            week_start=week_start,
            week_end=dates[-1],
            dates=dates,
            rows=list(rows_map.values()),
            column_totals=col_totals,
            grand_total=sum(col_totals.values(), Decimal("0.00")).quantize(
                TWO_PLACES, ROUND_HALF_UP
            ),
        )

    def save_weekly_grid(
        self, actor: User, week_start: date, cells: list[WeeklyGridCellInput]
    ) -> WeeklyGridResponse:
        """Every cell passes the manual-entry rules. The whole grid is checked before
        anything is written, so a refused cell never leaves half a week saved."""
        from app.modules.projects.schemas import TimeEntryCreate, TimeEntryUpdate

        company_id = actor.company_id
        employee_id = self.employee_for(actor)
        projects = self._projects()
        rules = TimesheetRules.of(projects.settings_values(company_id))
        today = company_today(self.db, company_id, now=utcnow())
        week_end = week_start + timedelta(days=6)
        existing = {
            (e.task_id, e.date): e
            for e in self.repo.entries_between(company_id, employee_id, week_start, week_end)
        }
        plan: list[tuple[WeeklyGridCellInput, Task]] = []
        new_hours: dict[date, Decimal] = {}
        replaced: set[uuid.UUID] = set()
        for cell in cells:
            if cell.hours <= Decimal("0"):
                continue
            if not week_start <= cell.entry_date <= week_end:
                raise ValidationError("Every cell must fall inside the week being saved.")
            task = self.repo.task(company_id, cell.task_id)
            if task is None:
                raise NotFoundError("Task not found.")
            projects.assert_may_log(company_id, employee_id, task.project_id, task.id, actor)
            rules.check_date(cell.entry_date, today)
            rules.check_hours(cell.hours)
            rules.check_description(cell.description)
            old = existing.get((task.id, cell.entry_date))
            if old is not None:
                if old.status in ("approved", "submitted"):
                    raise ConflictError(
                        f"The {cell.entry_date} entry on {task.title} is {old.status} and "
                        "cannot be changed here."
                    )
                replaced.add(old.id)
            new_hours[cell.entry_date] = new_hours.get(cell.entry_date, Decimal("0")) + cell.hours
            plan.append((cell, task))
        counted = [
            e
            for e in self.repo.entries_between(
                company_id,
                employee_id,
                week_start - timedelta(days=week_start.weekday()),
                week_end + timedelta(days=6),
            )
            if e.status != "rejected" and e.id not in replaced
        ]
        week_total = sum((e.hours for e in counted if week_start <= e.date <= week_end), Decimal(0))
        week_total += sum(new_hours.values(), Decimal(0))
        for day, hours in new_hours.items():
            day_total = sum((e.hours for e in counted if e.date == day), Decimal(0)) + hours
            check_daily_weekly_limits(day_total, week_total, rules.max_per_day, rules.max_per_week)
        for cell, task in plan:
            old = existing.get((task.id, cell.entry_date))
            if old is not None:
                projects.update_time_entry(
                    company_id,
                    old.id,
                    employee_id,
                    TimeEntryUpdate(
                        hours=cell.hours,
                        is_billable=cell.is_billable,
                        description=cell.description,
                        status=None,
                        overtime_multiplier=None,
                    ),
                    actor=actor,
                )
            else:
                projects.create_time_entry(
                    company_id,
                    employee_id,
                    TimeEntryCreate(
                        project_id=task.project_id,
                        task_id=task.id,
                        date=cell.entry_date,
                        hours=cell.hours,
                        description=cell.description,
                        is_billable=cell.is_billable,
                        overtime_multiplier=None,
                    ),
                    actor=actor,
                )
        return self.get_weekly_grid(actor, week_start)

    def copy_previous_week(self, actor: User, target_week_start: date) -> list[dict]:
        employee_id = self.employee_for(actor)
        prev_start = target_week_start - timedelta(days=7)
        return [
            {
                "task_id": str(task_id),
                "task_title": title,
                "project_id": str(project_id),
                "project_name": project_name,
            }
            for task_id, title, project_id, project_name in self.repo.tasks_logged_between(
                actor.company_id, employee_id, prev_start, prev_start + timedelta(days=6)
            )
        ]

    # --- utilization and plan vs actual (company scope) ------------------------------

    def get_utilization(
        self, company_id: uuid.UUID, start_date: date, end_date: date
    ) -> UtilizationResponse:
        if end_date < start_date:
            raise ValidationError("The end date must be on or after the start date.")
        if (end_date - start_date).days > 366:
            raise ValidationError("Choose a range of at most a year.")
        values = self._values(company_id)
        opt_min = int(values["timesheet.utilization_optimal_min_pct"])
        opt_max = int(values["timesheet.utilization_optimal_max_pct"])
        # Capacity: the company's full-day hours on each working day (its weekly offs
        # excluded), not a fixed 8 hours Monday to Friday.
        day_hours = Decimal(str(values["attendance.full_day_hours"]))
        offs = {int(d) for d in (values["attendance.weekend_days"] or [])}
        working_days = sum(
            1
            for i in range((end_date - start_date).days + 1)
            if (start_date + timedelta(days=i)).weekday() not in offs
        )
        capacity = (day_hours * working_days).quantize(TWO_PLACES, ROUND_HALF_UP)
        logged_by_emp: dict[uuid.UUID, Decimal] = {}
        for entry in self.repo.company_entries_between(company_id, start_date, end_date):
            logged_by_emp[entry.employee_id] = (
                logged_by_emp.get(entry.employee_id, Decimal("0.00")) + entry.hours
            )
        rows: list[EmployeeUtilizationRow] = []
        for emp in self.repo.active_employees(company_id):
            logged = logged_by_emp.get(emp.id, Decimal("0.00")).quantize(TWO_PLACES, ROUND_HALF_UP)
            pct = compute_utilization_pct(logged, capacity)
            rows.append(
                EmployeeUtilizationRow(
                    employee_id=emp.id,
                    employee_name=f"{emp.first_name} {emp.last_name}".strip(),
                    capacity_hours=capacity,
                    logged_hours=logged,
                    utilization_pct=pct,
                    status=classify_utilization(pct, opt_min, opt_max),
                )
            )
        return UtilizationResponse(
            start_date=start_date,
            end_date=end_date,
            optimal_min_pct=opt_min,
            optimal_max_pct=opt_max,
            rows=rows,
        )

    def rebalance_task(
        self,
        actor: User,
        task_id: uuid.UUID,
        target_employee_id: uuid.UUID,
        start_date: date,
        end_date: date,
    ) -> UtilizationResponse:
        company_id = actor.company_id
        task = self.repo.task(company_id, task_id)
        if not task:
            raise NotFoundError("Task not found")
        target = self.repo.employee(company_id, target_employee_id)
        if target is None:
            raise NotFoundError("Target employee not found")
        project = self.repo.project(company_id, task.project_id)
        if project is None:
            raise NotFoundError("Task not found")
        if project.manager_id != target.id and not self.repo.is_member(
            company_id, project.id, target.id
        ):
            raise ValidationError("The person must be a member of the task's project.")
        util = self.get_utilization(company_id, start_date, end_date)
        target_row = next((r for r in util.rows if r.employee_id == target_employee_id), None)
        task_hours = Decimal(str(task.estimated_hours or "0.00"))
        if target_row and target_row.capacity_hours > Decimal("0"):
            projected = compute_utilization_pct(
                target_row.logged_hours + task_hours, target_row.capacity_hours
            )
            if projected > Decimal(util.optimal_max_pct):
                raise ValidationError(
                    f"Rebalancing would push {target_row.employee_name} to {projected}% "
                    f"(exceeds optimal limit of {util.optimal_max_pct}%)"
                )
        task.assigned_to = target_employee_id
        self.db.commit()
        return self.get_utilization(company_id, start_date, end_date)

    def get_plan_vs_actual(
        self, company_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> PlanVsActualResponse:
        zero = Decimal("0.00")
        actual_by_task: dict[uuid.UUID, Decimal] = {}
        actual_by_project: dict[uuid.UUID, Decimal] = {}
        actual_by_person: dict[uuid.UUID, Decimal] = {}
        for e in self.repo.entries_for(company_id, project_id):
            if e.task_id:
                actual_by_task[e.task_id] = actual_by_task.get(e.task_id, zero) + e.hours
            actual_by_project[e.project_id] = actual_by_project.get(e.project_id, zero) + e.hours
            actual_by_person[e.employee_id] = actual_by_person.get(e.employee_id, zero) + e.hours

        by_task: list[PlanVsActualRow] = []
        planned_by_project: dict[uuid.UUID, Decimal] = {}
        project_names: dict[uuid.UUID, str] = {}
        planned_by_person: dict[uuid.UUID, Decimal] = {}
        total_planned = zero
        total_actual = zero
        for task, proj in self.repo.tasks_with_projects(company_id, project_id):
            planned = Decimal(str(task.estimated_hours or "0.00")).quantize(
                TWO_PLACES, ROUND_HALF_UP
            )
            actual = actual_by_task.get(task.id, zero).quantize(TWO_PLACES, ROUND_HALF_UP)
            total_planned += planned
            total_actual += actual
            project_names[proj.id] = proj.name
            planned_by_project[proj.id] = planned_by_project.get(proj.id, zero) + planned
            if task.assigned_to:
                planned_by_person[task.assigned_to] = (
                    planned_by_person.get(task.assigned_to, zero) + planned
                )
            by_task.append(
                PlanVsActualRow(
                    key_id=task.id,
                    label=task.title,
                    planned_hours=planned,
                    actual_hours=actual,
                    variance_hours=(actual - planned).quantize(TWO_PLACES, ROUND_HALF_UP),
                )
            )

        def _row(key: uuid.UUID, label: str, planned: Decimal, actual: Decimal) -> PlanVsActualRow:
            return PlanVsActualRow(
                key_id=key,
                label=label,
                planned_hours=planned,
                actual_hours=actual,
                variance_hours=(actual - planned).quantize(TWO_PLACES, ROUND_HALF_UP),
            )

        by_project = [
            _row(
                pid,
                project_names.get(pid, str(pid)),
                planned_by_project.get(pid, zero),
                actual_by_project.get(pid, zero),
            )
            for pid in set(planned_by_project) | set(actual_by_project)
        ]
        people_ids = set(planned_by_person) | set(actual_by_person)
        people = self.repo.employees_by_ids(company_id, people_ids)
        by_person = [
            _row(
                eid,
                (
                    f"{people[eid].first_name} {people[eid].last_name}".strip()
                    if eid in people
                    else str(eid)
                ),
                planned_by_person.get(eid, zero),
                actual_by_person.get(eid, zero),
            )
            for eid in people_ids
        ]
        return PlanVsActualResponse(
            by_task=by_task,
            by_project=by_project,
            by_person=by_person,
            total_planned=total_planned.quantize(TWO_PLACES, ROUND_HALF_UP),
            total_actual=total_actual.quantize(TWO_PLACES, ROUND_HALF_UP),
            total_variance=(total_actual - total_planned).quantize(TWO_PLACES, ROUND_HALF_UP),
        )

    # --- issues ----------------------------------------------------------------------

    @staticmethod
    def _issue_out(t: Task) -> IssueResponse:
        return IssueResponse(
            id=t.id,
            project_id=t.project_id,
            title=t.title,
            description=t.description,
            severity=t.priority,
            status=t.status,
            reporter_id=t.created_by,
            assigned_to=t.assigned_to,
            due_date=t.due_date,
            created_at=t.created_at,
        )

    def list_issues(
        self, company_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[IssueResponse]:
        """Issues are Tasks with a configurable vocabulary (severity/reporter)."""
        return [self._issue_out(t) for t in self.repo.tasks_for(company_id, project_id)]

    def create_issue(self, actor: User, data: IssueCreateRequest) -> IssueResponse:
        if self.repo.project(actor.company_id, data.project_id) is None:
            raise NotFoundError("Project not found")
        task = Task(
            company_id=actor.company_id,
            project_id=data.project_id,
            title=data.title,
            description=data.description,
            priority=data.severity,
            status="todo",
            due_date=data.due_date,
            estimated_hours=data.estimated_hours,
            created_by=actor.id,
        )
        self.repo.add(task)
        self.db.commit()
        self.db.refresh(task)
        return self._issue_out(task)
