"""Schemas for the shared Performance Library (Package 12 Part E: KRA, Skill, Competency)."""

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LibraryKind = Literal["kra", "skill", "competency"]


class LibraryItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    weightage: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    category: str = Field(default="core", max_length=100)


class LibraryItemOut(BaseModel):
    id: uuid.UUID
    kind: LibraryKind
    name: str
    description: str | None
    weightage: Decimal
    is_active: bool


class LibraryBulkImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[LibraryItemCreate] = Field(min_length=1, max_length=500)


class TagCriteriaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    designation_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    role: str | None = Field(default=None, max_length=50)
    location_id: uuid.UUID | None = None
    weightage: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)


class TagRuleOut(BaseModel):
    id: uuid.UUID
    kind: LibraryKind
    item_id: uuid.UUID
    item_name: str
    designation_id: uuid.UUID | None
    department_id: uuid.UUID | None
    role: str | None
    location_id: uuid.UUID | None
    weightage: Decimal
