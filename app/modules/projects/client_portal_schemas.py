import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ClientUserCreateRequest(BaseModel):
    user_id: uuid.UUID
    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=255)
    client_org_name: str | None = Field(default=None, max_length=255)


class ClientUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    client_org_name: str | None = None
    is_active: bool
    portal_enabled: bool


class ClientProjectAccessRequest(BaseModel):
    project_id: uuid.UUID
    modules_json: dict[str, bool] = Field(
        default_factory=lambda: {
            "tasks": True,
            "milestones": True,
            "forums": False,
            "documents": True,
            "invoices": False,
        }
    )


class ClientProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    status: str
    start_date: date | None = None
    end_date: date | None = None
    modules: dict[str, bool]


class ClientTaskOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str | None = None
    status: str
    priority: str
    due_date: date | None = None
    created_at: datetime


class ClientMilestoneOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str | None = None
    due_date: date | None = None
    status: str
    completion_percentage: str
