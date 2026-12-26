"""Schemas for Continuous Review (Package 12 Part A, D9, spec §9)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Frequency = Literal["weekly", "fortnightly", "monthly", "quarterly", "custom"]
CheckInStatus = Literal["open", "self_submitted", "reviewed", "published"]
ExtensionStatus = Literal["pending", "approved", "rejected"]


class ProgramCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=150)
    # None: the company's setting (package 25, phase 2): performance.continuous_review_period,
    # performance.continuous_review_publish, performance.rating_scale_max.
    frequency: Frequency | None = None
    custom_interval_days: int | None = Field(default=None, ge=1, le=365)
    self_review_enabled: bool = True
    publish_enabled: bool | None = None
    rating_scale_max: int | None = Field(default=None, ge=1, le=10)

    @model_validator(mode="after")
    def _check_custom(self) -> "ProgramCreate":
        if self.frequency == "custom" and self.custom_interval_days is None:
            raise ValueError("custom_interval_days is required when frequency is custom.")
        return self


class ProgramOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    frequency: Frequency
    custom_interval_days: int | None
    self_review_enabled: bool
    publish_enabled: bool
    rating_scale_max: int
    is_active: bool
    created_at: datetime


class CheckInGenerateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period_start: date | None = None
    period_end: date | None = None
    deadline: date | None = None
    employee_ids: list[uuid.UUID] | None = None


class ReviewEntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Literal["goal", "kra"]
    item_id: uuid.UUID
    rating: Decimal | None = Field(default=None, ge=0, le=10)
    comment: str | None = Field(default=None, max_length=4000)


class SelfReviewSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[ReviewEntryIn] = Field(default_factory=list)
    overall_comment: str | None = Field(default=None, max_length=4000)


class ReviewerSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[ReviewEntryIn] = Field(default_factory=list)
    overall_rating: Decimal | None = Field(default=None, ge=0, le=10)
    overall_comment: str | None = Field(default=None, max_length=4000)


class LiveGoalOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    weightage: Decimal
    progress_pct: int
    status: str
    due_date: date | None


class LiveKRAOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    weightage: Decimal


class CheckInOut(BaseModel):
    id: uuid.UUID
    program_id: uuid.UUID
    program_name: str
    employee_id: uuid.UUID
    employee_name: str
    reviewer_id: uuid.UUID | None
    reviewer_name: str | None
    period_start: date
    period_end: date
    deadline: date
    status: CheckInStatus
    publish_enabled: bool
    rating_scale_max: int
    self_entries: list[dict]
    self_overall_comment: str | None
    self_submitted_at: datetime | None
    reviewer_entries: list[dict]
    reviewer_overall_rating: Decimal | None
    reviewer_overall_comment: str | None
    reviewed_at: datetime | None
    published_at: datetime | None
    live_goals: list[LiveGoalOut]
    live_kras: list[LiveKRAOut]


class ExtensionRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requested_deadline: date
    reason: str = Field(min_length=3, max_length=2000)


class ExtensionDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    decision_note: str | None = Field(default=None, max_length=2000)


class ExtensionOut(BaseModel):
    id: uuid.UUID
    checkin_id: uuid.UUID
    requested_by: uuid.UUID
    requested_by_name: str
    requested_deadline: date
    reason: str
    status: ExtensionStatus
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    decision_note: str | None
    created_at: datetime
