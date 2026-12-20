import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class TimerStartRequest(BaseModel):
    task_id: uuid.UUID


class TimerPauseRequest(BaseModel):
    pause_note: str | None = Field(default=None, max_length=2000)


class RunningTimerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    user_id: uuid.UUID
    employee_id: uuid.UUID
    project_id: uuid.UUID
    task_id: uuid.UUID
    started_at: datetime
    accumulated_seconds: int
    paused_at: datetime | None = None
    pause_note: str | None = None
    is_paused: bool = False
    elapsed_seconds: int = 0


class TimerStopResponse(BaseModel):
    time_entry_id: uuid.UUID
    hours: Decimal
    is_auto_stopped: bool = False
    pause_note: str | None = None
    stopped_previous: bool = False
    message: str | None = None


class WeeklyGridCellInput(BaseModel):
    task_id: uuid.UUID
    entry_date: date
    hours: Decimal = Field(ge=Decimal("0"), le=Decimal("24"))
    is_billable: bool = True
    description: str | None = None


class WeeklyGridSaveRequest(BaseModel):
    week_start: date
    cells: list[WeeklyGridCellInput]


class WeeklyGridCopyRequest(BaseModel):
    target_week_start: date


class WeeklyGridRow(BaseModel):
    task_id: uuid.UUID
    task_title: str
    project_id: uuid.UUID
    project_name: str
    days: dict[str, Decimal]
    row_total: Decimal


class WeeklyGridResponse(BaseModel):
    week_start: date
    week_end: date
    dates: list[date]
    rows: list[WeeklyGridRow]
    column_totals: dict[str, Decimal]
    grand_total: Decimal


class EmployeeUtilizationRow(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    capacity_hours: Decimal
    logged_hours: Decimal
    utilization_pct: Decimal
    status: str  # under_utilized, optimal, over_allocated


class UtilizationResponse(BaseModel):
    start_date: date
    end_date: date
    optimal_min_pct: int
    optimal_max_pct: int
    rows: list[EmployeeUtilizationRow]


class RebalanceTaskRequest(BaseModel):
    task_id: uuid.UUID
    target_employee_id: uuid.UUID
    start_date: date
    end_date: date


class PlanVsActualRow(BaseModel):
    key_id: uuid.UUID
    label: str
    planned_hours: Decimal
    actual_hours: Decimal
    variance_hours: Decimal  # actual - planned


class PlanVsActualResponse(BaseModel):
    by_task: list[PlanVsActualRow]
    by_project: list[PlanVsActualRow]
    by_person: list[PlanVsActualRow]
    total_planned: Decimal
    total_actual: Decimal
    total_variance: Decimal


class IssueCreateRequest(BaseModel):
    project_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    severity: str = Field(default="medium")  # low, medium, high, critical -> mapped to priority
    due_date: date | None = None
    estimated_hours: Decimal | None = None


class IssueResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str | None = None
    severity: str
    status: str
    reporter_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None
    due_date: date | None = None
    created_at: datetime
