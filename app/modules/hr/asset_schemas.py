import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AssetCreate(BaseModel):
    asset_code: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=200)
    category: str = Field(..., min_length=1, max_length=100)
    purchase_date: date | None = None
    purchase_amount: Decimal | None = Field(default=None, ge=0)
    warranty_expiry: date | None = None
    condition: str = Field(default="good", max_length=50)
    location_id: uuid.UUID | None = None
    notes: str | None = None


class AssetUpdate(BaseModel):
    asset_code: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, min_length=1, max_length=100)
    purchase_date: date | None = None
    purchase_amount: Decimal | None = Field(default=None, ge=0)
    warranty_expiry: date | None = None
    condition: str | None = Field(default=None, max_length=50)
    status: str | None = Field(default=None, max_length=50)
    location_id: uuid.UUID | None = None
    notes: str | None = None


class AssetAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    asset_id: uuid.UUID
    employee_id: uuid.UUID
    assigned_on: date
    assigned_by: uuid.UUID | None
    returned_on: date | None
    condition_out: str
    condition_in: str | None
    outcome: str | None
    recovery_amount: Decimal | None
    waived: bool
    waived_by: uuid.UUID | None
    waived_reason: str | None
    fnf_override_amount: Decimal | None
    fnf_override_by: uuid.UUID | None
    fnf_override_reason: str | None
    notes: str | None
    created_at: datetime
    asset_code: str | None = None
    asset_name: str | None = None
    asset_category: str | None = None
    effective_recovery_amount: Decimal = Decimal("0.00")


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    asset_code: str
    name: str
    category: str
    purchase_date: date | None
    purchase_amount: Decimal | None
    warranty_expiry: date | None
    condition: str
    status: str
    location_id: uuid.UUID | None
    notes: str | None
    created_at: datetime
    open_assignment: AssetAssignmentResponse | None = None


class AssetIssueRequest(BaseModel):
    employee_id: uuid.UUID
    assigned_on: date | None = None
    condition_out: str = Field(default="good", max_length=50)
    notes: str | None = None


class AssetReturnRequest(BaseModel):
    returned_on: date | None = None
    condition_in: str | None = Field(default=None, max_length=50)
    outcome: Literal["returned", "lost", "damaged"] = "returned"
    recovery_amount: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class AssetWaiveRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=1000)


class AssetFnfOverrideRequest(BaseModel):
    recovery_amount: Decimal = Field(..., ge=0)
    reason: str = Field(..., min_length=1, max_length=1000)
