"""Support tickets (package 19). Request and response shapes only.

The company-side responses (``SupportTicketOut`` and below) deliberately have **no**
field for the destination email, phone or template (S47, A3): there is nothing to
leak, masked or not. The platform-side shapes are used only by super-admin routes.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

TicketStatus = Literal["open", "in_progress", "waiting_on_company", "resolved", "closed"]
DeliveryStatus = Literal["pending", "sent", "failed"]


def _strip(value: str) -> str:
    return value.strip()


class SupportCategoryOut(BaseModel):
    key: str
    label: str


class SupportAttachmentOut(BaseModel):
    id: uuid.UUID
    file_name: str
    file_size: int


class SupportMessageOut(BaseModel):
    id: uuid.UUID
    side: Literal["company", "support"]
    author: str | None
    body: str
    created_at: datetime


class SupportTicketOut(BaseModel):
    """What a company admin sees of a ticket. No destination, no delivery error text."""

    id: uuid.UUID
    number: int
    reference: str
    subject: str
    category: str
    category_label: str
    status: TicketStatus
    raised_by: str | None
    created_at: datetime
    updated_at: datetime


class SupportTicketDetailOut(SupportTicketOut):
    description: str
    attachments: list[SupportAttachmentOut]
    messages: list[SupportMessageOut]


class SupportMessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)

    _strip_body = field_validator("body")(_strip)

    @field_validator("body")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v:
            raise ValueError("Write a reply.")
        return v


# -- platform (super admin) -----------------------------------------------------------


class SupportDestinationIn(BaseModel):
    """The platform default (S48) or one company's override (S49). Empty means "not set
    here": a company override with no email keeps the platform's."""

    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    subject_template: str | None = Field(default=None, max_length=255)
    body_template: str | None = Field(default=None, max_length=10000)

    @field_validator("phone", "subject_template", "body_template", mode="before")
    @classmethod
    def _blank_is_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v

    @field_validator("email", mode="before")
    @classmethod
    def _blank_email(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v


class SupportDestinationOut(BaseModel):
    company_id: uuid.UUID | None
    company_name: str | None
    email: str | None
    phone: str | None
    subject_template: str | None
    body_template: str | None
    updated_at: datetime | None


class SupportPlaceholderOut(BaseModel):
    name: str
    description: str


class SupportConfigOut(BaseModel):
    platform: SupportDestinationOut
    overrides: list[SupportDestinationOut]
    placeholders: list[SupportPlaceholderOut]
    default_subject: str
    default_body: str


class SupportTemplatePreviewIn(BaseModel):
    subject_template: str = Field(default="", max_length=255)
    body_template: str = Field(default="", max_length=10000)


class SupportTemplatePreviewOut(BaseModel):
    subject: str
    body: str


class PlatformSupportTicketOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    number: int
    reference: str
    subject: str
    category: str
    status: TicketStatus
    raised_by: str | None
    delivery_status: DeliveryStatus
    delivery_attempts: int
    delivery_error: str | None
    last_attempt_at: datetime | None
    delivered_at: datetime | None
    created_at: datetime


class PlatformSupportTicketDetailOut(PlatformSupportTicketOut):
    description: str
    attachments: list[SupportAttachmentOut]
    messages: list[SupportMessageOut]


class PlatformTicketStatusIn(BaseModel):
    status: TicketStatus
