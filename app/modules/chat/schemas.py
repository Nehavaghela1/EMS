import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatThreadCreate(BaseModel):
    kind: Literal["direct", "group"] = "direct"
    name: str | None = Field(default=None, max_length=200)
    member_employee_ids: list[uuid.UUID] = Field(..., min_length=1)


class ChatMembersAdd(BaseModel):
    """9A G2: people to add to a group chat."""

    member_employee_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=50)


class ChatMessageCreate(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)
    mention_employee_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class ChatMessageUpdate(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)


class ChatReadIn(BaseModel):
    """Read up to and including this message. Omitted: the whole thread."""

    message_id: uuid.UUID | None = None


class ChatPerson(BaseModel):
    """Someone the caller may chat with. ``avatar_url`` is the employee's own profile
    photo (no second photo for chat), or null when they keep it to themselves."""

    employee_id: uuid.UUID
    name: str
    avatar_url: str | None = None


class ChatAttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    file_name: str
    mime_type: str
    size_bytes: int
    #: The chat link route; it answers with a short-lived signed download URL.
    file_url: str


class ChatAttachmentLink(BaseModel):
    url: str
    expires_in_seconds: int


class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    sender_employee_id: uuid.UUID
    sender_name: str | None = None
    sender_avatar_url: str | None = None
    body: str
    is_deleted: bool = False
    created_at: datetime
    edited_at: datetime | None = None
    attachments: list[ChatAttachmentOut] = []
    mention_employee_ids: list[uuid.UUID] = []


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
    members: list[ChatPerson] = []
    #: 9A G2: the employee who manages a group's members (its creator, or who took over).
    created_by: uuid.UUID | None = None
    #: The newest message the caller has read, to jump to the unread marker.
    last_read_message_id: uuid.UUID | None = None
    last_read_at: datetime | None = None


ChatTheme = Literal["plain", "mist", "dusk", "mint", "dots", "grid"]


class ChatSettingsResponse(BaseModel):
    """9A G5: the signed-in person's chat display choices."""

    theme: ChatTheme = "plain"
    #: Package 23 (box 18): the backgrounds this company offers (plain is always one).
    available_themes: list[ChatTheme] = ["plain"]


class ChatSettingsUpdate(BaseModel):
    theme: ChatTheme
