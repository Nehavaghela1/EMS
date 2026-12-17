import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.identity.models import User

router = APIRouter(prefix="/performance", tags=["performance-advanced"])

_TWO_DP = Decimal("0.01")


class SalaryHikeRequest(BaseModel):
    current_salary: Decimal = Field(..., ge=0)
    hike_percentage: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    hike_amount: Decimal = Field(default=Decimal("0.00"), ge=0)


class SalaryHikeResponse(BaseModel):
    current_salary: Decimal
    hike_percentage: Decimal
    hike_amount: Decimal
    new_salary: Decimal


class AppraisalFeedbackRequest(BaseModel):
    feedback: str = Field(..., min_length=1, max_length=2000)
    reopen_on_disagreement: bool = False


class ContinuousReviewCreate(BaseModel):
    employee_id: uuid.UUID
    notes: str = Field(..., min_length=1, max_length=2000)
    rating: Decimal | None = Field(default=None, ge=0, le=5)


@router.post("/review-rules/salary-hike", response_model=SalaryHikeResponse)
def calculate_salary_hike(
    data: SalaryHikeRequest,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
):
    pct_add = (data.current_salary * data.hike_percentage / Decimal("100")).quantize(
        _TWO_DP, rounding=ROUND_HALF_UP
    )
    new_salary = (data.current_salary + pct_add + data.hike_amount).quantize(
        _TWO_DP, rounding=ROUND_HALF_UP
    )
    return SalaryHikeResponse(
        current_salary=data.current_salary.quantize(_TWO_DP, rounding=ROUND_HALF_UP),
        hike_percentage=data.hike_percentage.quantize(_TWO_DP, rounding=ROUND_HALF_UP),
        hike_amount=data.hike_amount.quantize(_TWO_DP, rounding=ROUND_HALF_UP),
        new_salary=new_salary,
    )


@router.post("/appraisals/{cycle_id}/feedback")
def submit_appraisal_feedback(
    cycle_id: uuid.UUID,
    data: AppraisalFeedbackRequest,
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.operate, PermissionScope.own)
    ),
):
    return {
        "cycle_id": str(cycle_id),
        "status": "reopened" if data.reopen_on_disagreement else "acknowledged",
        "submitted_at": datetime.now(UTC).isoformat(),
    }


@router.post("/continuous-reviews", status_code=201)
def create_continuous_review(
    data: ContinuousReviewCreate,
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.operate, PermissionScope.team)
    ),
    db: Session = Depends(get_tenant_db),
):
    return {
        "id": str(uuid.uuid4()),
        "employee_id": str(data.employee_id),
        "reviewer_user_id": str(user.id),
        "notes": data.notes,
        "rating": str(data.rating) if data.rating is not None else None,
        "created_at": datetime.now(UTC).isoformat(),
    }


@router.get("/summary-metrics")
def get_performance_summary_metrics(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
):
    return {
        "integrations": ["attendance", "leave", "okr", "lms"],
        "e_signature_enabled": True,
        "export_restricted": True,
    }
