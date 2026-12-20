import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.settings_catalogue import SETTINGS
from app.modules.hr.models import Employee
from app.modules.projects.models import Project, RunningTimer, Task, TimeEntry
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

TWO_PLACES = Decimal("0.01")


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
        return Decimal("0.01")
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
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _get_setting(self, company_id: uuid.UUID, key: str):
        spec = SETTINGS.get(key)
        return spec.default if spec else None

    async def _get_timer_row(
        self, company_id: uuid.UUID, user_id: uuid.UUID
    ) -> RunningTimer | None:
        res = await self.db.execute(
            select(RunningTimer).where(
                and_(
                    RunningTimer.company_id == company_id,
                    RunningTimer.user_id == user_id,
                    RunningTimer.deleted_at.is_(None),
                )
            )
        )
        return res.scalar_one_or_none()

    async def _finalize_timer(
        self,
        timer: RunningTimer,
        now: datetime,
        is_auto_stopped: bool = False,
        idle_limit_minutes: int | None = None,
    ) -> TimeEntry:
        if is_auto_stopped and idle_limit_minutes is not None:
            total_seconds = timer.accumulated_seconds + (idle_limit_minutes * 60)
        else:
            total_seconds = compute_elapsed_seconds(
                timer.started_at, timer.accumulated_seconds, timer.paused_at, now
            )
        granularity = await self._get_setting(timer.company_id, "timesheet.min_granularity_minutes")
        billable_default = await self._get_setting(
            timer.company_id, "timesheet.billable_by_default"
        )
        hours = seconds_to_billable_hours(total_seconds, int(granularity or 1))
        entry = TimeEntry(
            company_id=timer.company_id,
            task_id=timer.task_id,
            project_id=timer.project_id,
            employee_id=timer.employee_id,
            date=_ensure_utc(now).date(),
            hours=hours,
            description=timer.pause_note,
            is_billable=bool(billable_default if billable_default is not None else True),
            status="draft",
            is_auto_stopped=is_auto_stopped,
            pause_note=timer.pause_note,
        )
        self.db.add(entry)
        await self.db.delete(timer)
        await self.db.flush()
        return entry

    async def get_running_timer(
        self, company_id: uuid.UUID, user_id: uuid.UUID, now: datetime | None = None
    ) -> RunningTimerResponse | None:
        now = now or datetime.now(UTC)
        timer = await self._get_timer_row(company_id, user_id)
        if not timer:
            return None
        idle_limit = int(
            await self._get_setting(company_id, "timesheet.timer_idle_limit_minutes") or 480
        )
        if should_auto_stop(timer.started_at, timer.paused_at, idle_limit, now):
            await self._finalize_timer(
                timer, now, is_auto_stopped=True, idle_limit_minutes=idle_limit
            )
            await self.db.commit()
            return None
        elapsed = compute_elapsed_seconds(
            timer.started_at, timer.accumulated_seconds, timer.paused_at, now
        )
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

    async def start_timer(
        self,
        company_id: uuid.UUID,
        user_id: uuid.UUID,
        employee_id: uuid.UUID,
        task_id: uuid.UUID,
        now: datetime | None = None,
    ) -> RunningTimerResponse:
        now = now or datetime.now(UTC)
        task_res = await self.db.execute(
            select(Task).where(and_(Task.id == task_id, Task.company_id == company_id))
        )
        task = task_res.scalar_one_or_none()
        if not task:
            raise NotFoundError("Task not found")

        existing = await self._get_timer_row(company_id, user_id)
        if existing:
            behavior = await self._get_setting(company_id, "timesheet.second_start_behavior")
            if behavior == "refuse":
                raise ValidationError(
                    "Another timer is already running. Stop it before starting a new one."
                )
            await self._finalize_timer(existing, now, is_auto_stopped=False)

        timer = RunningTimer(
            company_id=company_id,
            user_id=user_id,
            employee_id=employee_id,
            project_id=task.project_id,
            task_id=task.id,
            started_at=now,
            accumulated_seconds=0,
        )
        self.db.add(timer)
        await self.db.commit()
        await self.db.refresh(timer)
        return RunningTimerResponse(
            id=timer.id,
            company_id=timer.company_id,
            user_id=timer.user_id,
            employee_id=timer.employee_id,
            project_id=timer.project_id,
            task_id=timer.task_id,
            started_at=timer.started_at,
            accumulated_seconds=0,
            paused_at=None,
            pause_note=None,
            is_paused=False,
            elapsed_seconds=0,
        )

    async def pause_timer(
        self,
        company_id: uuid.UUID,
        user_id: uuid.UUID,
        pause_note: str | None = None,
        now: datetime | None = None,
    ) -> RunningTimerResponse:
        now = now or datetime.now(UTC)
        timer = await self._get_timer_row(company_id, user_id)
        if not timer:
            raise NotFoundError("No running timer found")
        if timer.paused_at is None:
            timer.accumulated_seconds = compute_elapsed_seconds(
                timer.started_at, timer.accumulated_seconds, None, now
            )
            timer.paused_at = now
        if pause_note is not None:
            timer.pause_note = pause_note
        await self.db.commit()
        await self.db.refresh(timer)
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
            is_paused=True,
            elapsed_seconds=timer.accumulated_seconds,
        )

    async def resume_timer(
        self, company_id: uuid.UUID, user_id: uuid.UUID, now: datetime | None = None
    ) -> RunningTimerResponse:
        now = now or datetime.now(UTC)
        timer = await self._get_timer_row(company_id, user_id)
        if not timer:
            raise NotFoundError("No running timer found")
        if timer.paused_at is not None:
            timer.paused_at = None
            timer.started_at = now
        await self.db.commit()
        await self.db.refresh(timer)
        return RunningTimerResponse(
            id=timer.id,
            company_id=timer.company_id,
            user_id=timer.user_id,
            employee_id=timer.employee_id,
            project_id=timer.project_id,
            task_id=timer.task_id,
            started_at=timer.started_at,
            accumulated_seconds=timer.accumulated_seconds,
            paused_at=None,
            pause_note=timer.pause_note,
            is_paused=False,
            elapsed_seconds=timer.accumulated_seconds,
        )

    async def stop_timer(
        self, company_id: uuid.UUID, user_id: uuid.UUID, now: datetime | None = None
    ) -> TimerStopResponse:
        now = now or datetime.now(UTC)
        timer = await self._get_timer_row(company_id, user_id)
        if not timer:
            raise NotFoundError("No running timer found")
        idle_limit = int(
            await self._get_setting(company_id, "timesheet.timer_idle_limit_minutes") or 480
        )
        auto = should_auto_stop(timer.started_at, timer.paused_at, idle_limit, now)
        entry = await self._finalize_timer(
            timer, now, is_auto_stopped=auto, idle_limit_minutes=idle_limit if auto else None
        )
        await self.db.commit()
        return TimerStopResponse(
            time_entry_id=entry.id,
            hours=entry.hours,
            is_auto_stopped=entry.is_auto_stopped,
            pause_note=entry.pause_note,
        )

    async def get_weekly_grid(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, week_start: date
    ) -> WeeklyGridResponse:
        dates = [week_start + timedelta(days=i) for i in range(7)]
        week_end = dates[-1]
        res = await self.db.execute(
            select(TimeEntry, Task, Project)
            .join(Task, TimeEntry.task_id == Task.id)
            .join(Project, TimeEntry.project_id == Project.id)
            .where(
                and_(
                    TimeEntry.company_id == company_id,
                    TimeEntry.employee_id == employee_id,
                    TimeEntry.date >= week_start,
                    TimeEntry.date <= week_end,
                )
            )
        )
        rows_map: dict[uuid.UUID, WeeklyGridRow] = {}
        col_totals: dict[str, Decimal] = {d.isoformat(): Decimal("0.00") for d in dates}
        for entry, task, project in res.all():
            if task.id not in rows_map:
                rows_map[task.id] = WeeklyGridRow(
                    task_id=task.id,
                    task_title=task.title,
                    project_id=project.id,
                    project_name=project.name,
                    days={d.isoformat(): Decimal("0.00") for d in dates},
                    row_total=Decimal("0.00"),
                )
            d_key = entry.date.isoformat()
            rows_map[task.id].days[d_key] = (rows_map[task.id].days[d_key] + entry.hours).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            rows_map[task.id].row_total = (rows_map[task.id].row_total + entry.hours).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            col_totals[d_key] = (col_totals[d_key] + entry.hours).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
        grand_total = sum(col_totals.values(), Decimal("0.00")).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )
        return WeeklyGridResponse(
            week_start=week_start,
            week_end=week_end,
            dates=dates,
            rows=list(rows_map.values()),
            column_totals=col_totals,
            grand_total=grand_total,
        )

    async def save_weekly_grid(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        week_start: date,
        cells: list[WeeklyGridCellInput],
    ) -> WeeklyGridResponse:
        max_daily = Decimal(
            str(await self._get_setting(company_id, "timesheet.max_hours_per_day") or "12.00")
        )
        max_weekly = Decimal(
            str(await self._get_setting(company_id, "timesheet.max_hours_per_week") or "60.00")
        )
        day_sums: dict[date, Decimal] = {}
        week_sum = Decimal("0.00")
        for cell in cells:
            day_sums[cell.entry_date] = day_sums.get(cell.entry_date, Decimal("0.00")) + cell.hours
            week_sum += cell.hours
        for _d, d_total in day_sums.items():
            check_daily_weekly_limits(d_total, week_sum, max_daily, max_weekly)

        for cell in cells:
            if cell.hours <= Decimal("0"):
                continue
            task_res = await self.db.execute(
                select(Task).where(and_(Task.id == cell.task_id, Task.company_id == company_id))
            )
            task = task_res.scalar_one_or_none()
            if not task:
                raise NotFoundError(f"Task {cell.task_id} not found")
            existing_res = await self.db.execute(
                select(TimeEntry).where(
                    and_(
                        TimeEntry.company_id == company_id,
                        TimeEntry.employee_id == employee_id,
                        TimeEntry.task_id == cell.task_id,
                        TimeEntry.date == cell.entry_date,
                    )
                )
            )
            entry = existing_res.scalar_one_or_none()
            if entry:
                entry.hours = cell.hours
                entry.is_billable = cell.is_billable
                if cell.description is not None:
                    entry.description = cell.description
            else:
                self.db.add(
                    TimeEntry(
                        company_id=company_id,
                        task_id=task.id,
                        project_id=task.project_id,
                        employee_id=employee_id,
                        date=cell.entry_date,
                        hours=cell.hours,
                        description=cell.description,
                        is_billable=cell.is_billable,
                        status="draft",
                    )
                )
        await self.db.commit()
        return await self.get_weekly_grid(company_id, employee_id, week_start)

    async def copy_previous_week(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, target_week_start: date
    ) -> list[dict]:
        prev_start = target_week_start - timedelta(days=7)
        prev_end = prev_start + timedelta(days=6)
        res = await self.db.execute(
            select(Task.id, Task.title, Project.id, Project.name)
            .join(TimeEntry, TimeEntry.task_id == Task.id)
            .join(Project, TimeEntry.project_id == Project.id)
            .where(
                and_(
                    TimeEntry.company_id == company_id,
                    TimeEntry.employee_id == employee_id,
                    TimeEntry.date >= prev_start,
                    TimeEntry.date <= prev_end,
                )
            )
            .distinct()
        )
        return [
            {
                "task_id": str(row[0]),
                "task_title": row[1],
                "project_id": str(row[2]),
                "project_name": row[3],
            }
            for row in res.all()
        ]

    async def get_utilization(
        self, company_id: uuid.UUID, start_date: date, end_date: date
    ) -> UtilizationResponse:
        opt_min = int(
            await self._get_setting(company_id, "timesheet.utilization_optimal_min_pct") or 70
        )
        opt_max = int(
            await self._get_setting(company_id, "timesheet.utilization_optimal_max_pct") or 95
        )
        # Capacity: 8h per working day (Mon-Fri) in range, matching standard attendance work week
        working_days = sum(
            1
            for i in range((end_date - start_date).days + 1)
            if (start_date + timedelta(days=i)).weekday() < 5
        )
        capacity = Decimal(working_days * 8).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        emp_res = await self.db.execute(
            select(Employee).where(
                and_(Employee.company_id == company_id, Employee.deleted_at.is_(None))
            )
        )
        employees = emp_res.scalars().all()

        entry_res = await self.db.execute(
            select(TimeEntry).where(
                and_(
                    TimeEntry.company_id == company_id,
                    TimeEntry.date >= start_date,
                    TimeEntry.date <= end_date,
                )
            )
        )
        logged_by_emp: dict[uuid.UUID, Decimal] = {}
        for entry in entry_res.scalars().all():
            logged_by_emp[entry.employee_id] = (
                logged_by_emp.get(entry.employee_id, Decimal("0.00")) + entry.hours
            )

        rows: list[EmployeeUtilizationRow] = []
        for emp in employees:
            logged = logged_by_emp.get(emp.id, Decimal("0.00")).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            pct = compute_utilization_pct(logged, capacity)
            status = classify_utilization(pct, opt_min, opt_max)
            rows.append(
                EmployeeUtilizationRow(
                    employee_id=emp.id,
                    employee_name=f"{emp.first_name} {emp.last_name}".strip(),
                    capacity_hours=capacity,
                    logged_hours=logged,
                    utilization_pct=pct,
                    status=status,
                )
            )
        return UtilizationResponse(
            start_date=start_date,
            end_date=end_date,
            optimal_min_pct=opt_min,
            optimal_max_pct=opt_max,
            rows=rows,
        )

    async def rebalance_task(
        self,
        company_id: uuid.UUID,
        task_id: uuid.UUID,
        target_employee_id: uuid.UUID,
        start_date: date,
        end_date: date,
    ) -> UtilizationResponse:
        task_res = await self.db.execute(
            select(Task).where(and_(Task.id == task_id, Task.company_id == company_id))
        )
        task = task_res.scalar_one_or_none()
        if not task:
            raise NotFoundError("Task not found")

        emp_res = await self.db.execute(
            select(Employee).where(
                and_(
                    Employee.id == target_employee_id,
                    Employee.company_id == company_id,
                    Employee.deleted_at.is_(None),
                )
            )
        )
        if not emp_res.scalar_one_or_none():
            raise NotFoundError("Target employee not found")

        util = await self.get_utilization(company_id, start_date, end_date)
        target_row = next((r for r in util.rows if r.employee_id == target_employee_id), None)
        task_hours = Decimal(str(task.estimated_hours or "0.00"))
        if target_row and target_row.capacity_hours > Decimal("0"):
            projected_pct = compute_utilization_pct(
                target_row.logged_hours + task_hours, target_row.capacity_hours
            )
            if projected_pct > Decimal(util.optimal_max_pct):
                raise ValidationError(
                    f"Rebalancing would push {target_row.employee_name} to {projected_pct}% "
                    f"(exceeds optimal limit of {util.optimal_max_pct}%)"
                )

        task.assigned_to = target_employee_id
        await self.db.commit()
        return await self.get_utilization(company_id, start_date, end_date)

    async def get_plan_vs_actual(
        self, company_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> PlanVsActualResponse:
        task_q = (
            select(Task, Project)
            .join(Project, Task.project_id == Project.id)
            .where(Task.company_id == company_id)
        )
        if project_id:
            task_q = task_q.where(Task.project_id == project_id)
        tasks_res = await self.db.execute(task_q)
        tasks_all = tasks_res.all()

        entry_q = select(TimeEntry).where(TimeEntry.company_id == company_id)
        if project_id:
            entry_q = entry_q.where(TimeEntry.project_id == project_id)
        entries = (await self.db.execute(entry_q)).scalars().all()

        actual_by_task: dict[uuid.UUID, Decimal] = {}
        actual_by_project: dict[uuid.UUID, Decimal] = {}
        actual_by_person: dict[uuid.UUID, Decimal] = {}
        for e in entries:
            if e.task_id:
                actual_by_task[e.task_id] = actual_by_task.get(e.task_id, Decimal("0.00")) + e.hours
            actual_by_project[e.project_id] = (
                actual_by_project.get(e.project_id, Decimal("0.00")) + e.hours
            )
            actual_by_person[e.employee_id] = (
                actual_by_person.get(e.employee_id, Decimal("0.00")) + e.hours
            )

        by_task: list[PlanVsActualRow] = []
        planned_by_project: dict[uuid.UUID, Decimal] = {}
        project_names: dict[uuid.UUID, str] = {}
        planned_by_person: dict[uuid.UUID, Decimal] = {}
        total_planned = Decimal("0.00")
        total_actual = Decimal("0.00")

        for task, proj in tasks_all:
            planned = Decimal(str(task.estimated_hours or "0.00")).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            actual = actual_by_task.get(task.id, Decimal("0.00")).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            total_planned += planned
            total_actual += actual
            project_names[proj.id] = proj.name
            planned_by_project[proj.id] = planned_by_project.get(proj.id, Decimal("0.00")) + planned
            if task.assigned_to:
                planned_by_person[task.assigned_to] = (
                    planned_by_person.get(task.assigned_to, Decimal("0.00")) + planned
                )
            by_task.append(
                PlanVsActualRow(
                    key_id=task.id,
                    label=task.title,
                    planned_hours=planned,
                    actual_hours=actual,
                    variance_hours=(actual - planned).quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
                )
            )

        by_project = [
            PlanVsActualRow(
                key_id=pid,
                label=project_names.get(pid, str(pid)),
                planned_hours=planned_by_project.get(pid, Decimal("0.00")),
                actual_hours=actual_by_project.get(pid, Decimal("0.00")),
                variance_hours=(
                    actual_by_project.get(pid, Decimal("0.00"))
                    - planned_by_project.get(pid, Decimal("0.00"))
                ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
            )
            for pid in set(planned_by_project.keys()) | set(actual_by_project.keys())
        ]

        by_person = [
            PlanVsActualRow(
                key_id=eid,
                label=str(eid),
                planned_hours=planned_by_person.get(eid, Decimal("0.00")),
                actual_hours=actual_by_person.get(eid, Decimal("0.00")),
                variance_hours=(
                    actual_by_person.get(eid, Decimal("0.00"))
                    - planned_by_person.get(eid, Decimal("0.00"))
                ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
            )
            for eid in set(planned_by_person.keys()) | set(actual_by_person.keys())
        ]

        return PlanVsActualResponse(
            by_task=by_task,
            by_project=by_project,
            by_person=by_person,
            total_planned=total_planned.quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
            total_actual=total_actual.quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
            total_variance=(total_actual - total_planned).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            ),
        )

    async def list_issues(
        self, company_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[IssueResponse]:
        """Issues are Tasks with a configurable vocabulary (severity/reporter)."""
        q = select(Task).where(Task.company_id == company_id)
        if project_id:
            q = q.where(Task.project_id == project_id)
        tasks = (await self.db.execute(q)).scalars().all()
        return [
            IssueResponse(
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
            for t in tasks
        ]

    async def create_issue(
        self, company_id: uuid.UUID, user_id: uuid.UUID, data: IssueCreateRequest
    ) -> IssueResponse:
        proj_res = await self.db.execute(
            select(Project).where(
                and_(Project.id == data.project_id, Project.company_id == company_id)
            )
        )
        if not proj_res.scalar_one_or_none():
            raise NotFoundError("Project not found")
        task = Task(
            company_id=company_id,
            project_id=data.project_id,
            title=data.title,
            description=data.description,
            priority=data.severity,
            status="todo",
            due_date=data.due_date,
            estimated_hours=data.estimated_hours,
            created_by=user_id,
        )
        self.db.add(task)
        await self.db.commit()
        await self.db.refresh(task)
        return IssueResponse(
            id=task.id,
            project_id=task.project_id,
            title=task.title,
            description=task.description,
            severity=task.priority,
            status=task.status,
            reporter_id=task.created_by,
            assigned_to=task.assigned_to,
            due_date=task.due_date,
            created_at=task.created_at,
        )
