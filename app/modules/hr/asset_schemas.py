import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AssetCreate(BaseModel):
    asset_code: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=200)
    # Package 6: a category record; the free-text string is kept for old callers.
    category_id: uuid.UUID | None = None
    category: str | None = Field(default=None, min_length=1, max_length=100)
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
    category_id: uuid.UUID | None = None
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
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    valuation: "AssetValuation | None" = None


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


# --- Package 6: categories, depreciation, returns, damage ------------------------

DefectLevel = Literal["minor", "moderate", "major", "beyond_repair"]


class AssetCategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    depreciation_rate_percent: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=2)
    useful_life_months: int | None = Field(default=None, ge=1, le=1200)
    is_active: bool = True

    @model_validator(mode="after")
    def _one_depreciation_basis(self) -> "AssetCategoryIn":
        # Package 25 (finding 9): a yearly rate or a useful life, never both.
        if self.depreciation_rate_percent is not None and self.useful_life_months is not None:
            raise ValueError("Give a yearly depreciation rate or a useful life, not both.")
        return self


class AssetCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    depreciation_rate_percent: Decimal | None
    useful_life_months: int | None
    is_active: bool
    asset_count: int = 0


class AssetValuation(BaseModel):
    """The server's figure for what an item is worth today (Rule 13)."""

    purchase_amount: Decimal | None
    current_value: Decimal | None
    depreciation_rate_percent: Decimal | None
    useful_life_months: int | None = None
    rate_set: bool
    months_elapsed: int | None


class AssetHead(BaseModel):
    employee_id: uuid.UUID
    name: str
    department_name: str


class AssetPhotoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    stage: str
    file_url: str
    uploaded_at: datetime


class AssetDamageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    return_id: uuid.UUID
    defect_level: str
    detail: str
    assessed_value: Decimal
    proposed_recovery: Decimal
    final_recovery: Decimal | None
    override_by: uuid.UUID | None
    override_reason: str | None
    recovery_mode: str | None
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    payroll_adjustment_id: uuid.UUID | None


class AssetReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    assignment_id: uuid.UUID
    submitted_by: uuid.UUID
    submitted_by_name: str = ""
    submitted_to_head: uuid.UUID
    submitted_at: datetime
    condition_note: str | None
    status: str
    responded_by: uuid.UUID | None
    responded_at: datetime | None
    response_reason: str | None
    asset_id: uuid.UUID | None = None
    asset_code: str | None = None
    asset_name: str | None = None
    photos: list[AssetPhotoOut] = []
    damage: AssetDamageOut | None = None


class AssetHandler(BaseModel):
    employee_id: uuid.UUID
    name: str
    assigned_on: date
    returned_on: date | None


class AssetDamageCase(BaseModel):
    """What the level above sees before deciding (5.4)."""

    damage: AssetDamageOut
    ret: AssetReturnOut
    asset_id: uuid.UUID
    asset_code: str
    asset_name: str
    employee_id: uuid.UUID
    employee_name: str
    leaving: bool
    valuation: AssetValuation
    handlers: list[AssetHandler]


class AssetDamageCharge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal | None = Field(
        default=None, gt=0, le=Decimal("9999999999.99"), decimal_places=2
    )
    reason: str | None = Field(default=None, max_length=1000)
    recovery_mode: Literal["salary_deduction", "fnf"]


class AssetDamageWaive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)


AssetResponse.model_rebuild()
