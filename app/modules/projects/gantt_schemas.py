import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class DependencyCreateRequest(BaseModel):
    predecessor_id: uuid.UUID
    successor_id: uuid.UUID
    dependency_type: str = Field(default="FS", pattern="^(FS|SS|FF|SF)$")
    lag_days: int = 0


class DependencyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    predecessor_id: uuid.UUID
    successor_id: uuid.UUID
    dependency_type: str
    lag_days: int


class GanttTaskBar(BaseModel):
    id: uuid.UUID
    title: str
    start_date: date | None = None
    due_date: date | None = None
    duration_days: int
    slack_days: int
    is_critical: bool


class GanttChartResponse(BaseModel):
    project_id: uuid.UUID
    tasks: list[GanttTaskBar]
    dependencies: list[DependencyResponse]
    critical_path_ids: list[uuid.UUID]


class BaselineCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)


class BaselineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    snapshot_json: list[dict]
    created_at: datetime


class WorkflowRuleCreateRequest(BaseModel):
    project_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=150)
    trigger_event: str = Field(min_length=1, max_length=100)
    conditions_json: dict = Field(default_factory=dict)
    actions_json: list[dict] = Field(default_factory=list)


class WorkflowRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None = None
    name: str
    trigger_event: str
    conditions_json: dict
    actions_json: list[dict]
    is_active: bool
