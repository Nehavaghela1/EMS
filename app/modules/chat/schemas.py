import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatThreadCreate(BaseModel):
    kind: Literal["direct", "group"] = "direct"
    name: str | None = Field(default=None, max_length=200)
    member_employee_ids: list[uuid.UUID] = Field(..., min_length=1)


class ChatMessageCreate(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)


class ChatMessageUpdate(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)


class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    sender_employee_id: uuid.UUID
    sender_name: str | None = None
    body: str
    is_deleted: bool = False
    created_at: datetime
    edited_at: datetime | None = None


class ChatThreadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    name: str | None
    last_message_at: datetime | None
    created_at: datetime
    unread_count: int = 0
    last_message_preview: str | None = None
    member_employee_ids: list[uuid.UUID] = []
