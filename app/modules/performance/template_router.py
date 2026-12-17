import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.identity.models import User
from app.modules.performance.template_schemas import (
    AppraisalTemplateCreate,
    AppraisalTemplateResponse,
    AppraisalTemplateUpdate,
    MultiRaterTypeIn,
    MultiRaterTypeOut,
    MyAppraisalResponse,
    RatingBandIn,
    RatingBandOut,
    ReviewerLevelIn,
    ReviewerLevelOut,
    ReviewRaterAdd,
    ReviewRaterDecline,
    ReviewRaterOut,
    SectionItemIn,
    SectionItemOut,
    TemplateWeightIn,
    TemplateWeightOut,
)
from app.modules.performance.template_service import TemplateService

router = APIRouter(prefix="/performance", tags=["performance-templates"])


@router.get("/templates", response_model=list[AppraisalTemplateResponse])
def list_templates(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).list_templates(user.company_id)


@router.post("/templates", response_model=AppraisalTemplateResponse, status_code=201)
def create_template(
    data: AppraisalTemplateCreate,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).create_template(user.company_id, data)


@router.get("/templates/{template_id}", response_model=AppraisalTemplateResponse)
def get_template(
    template_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).get_template(user.company_id, template_id)


@router.put("/templates/{template_id}", response_model=AppraisalTemplateResponse)
def update_template(
    template_id: uuid.UUID,
    data: AppraisalTemplateUpdate,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).update_template(user.company_id, template_id, data)


@router.delete("/templates/{template_id}")
def delete_template(
    template_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).delete_template(user.company_id, template_id)


@router.post(
    "/templates/{template_id}/duplicate", response_model=AppraisalTemplateResponse, status_code=201
)
def duplicate_template(
    template_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).duplicate_template(user.company_id, template_id)


@router.get("/templates/{template_id}/sections", response_model=list[SectionItemOut])
def get_sections(
    template_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).get_sections(user.company_id, template_id)


@router.put("/templates/{template_id}/sections", response_model=list[SectionItemOut])
def replace_sections(
    template_id: uuid.UUID,
    items: list[SectionItemIn],
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).replace_sections(user.company_id, template_id, items)


@router.get("/templates/{template_id}/reviewer-levels", response_model=list[ReviewerLevelOut])
def get_reviewer_levels(
    template_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).get_reviewer_levels(user.company_id, template_id)


@router.put("/templates/{template_id}/reviewer-levels", response_model=list[ReviewerLevelOut])
def replace_reviewer_levels(
    template_id: uuid.UUID,
    items: list[ReviewerLevelIn],
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).replace_reviewer_levels(user.company_id, template_id, items)


@router.get("/templates/{template_id}/rating-bands", response_model=list[RatingBandOut])
def get_rating_bands(
    template_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).get_rating_bands(user.company_id, template_id)


@router.put("/templates/{template_id}/rating-bands", response_model=list[RatingBandOut])
def replace_rating_bands(
    template_id: uuid.UUID,
    items: list[RatingBandIn],
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).replace_rating_bands(user.company_id, template_id, items)


@router.get("/templates/{template_id}/weights", response_model=list[TemplateWeightOut])
def get_weights(
    template_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).get_weights(user.company_id, template_id)


@router.put("/templates/{template_id}/weights", response_model=list[TemplateWeightOut])
def replace_weights(
    template_id: uuid.UUID,
    items: list[TemplateWeightIn],
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).replace_weights(user.company_id, template_id, items)


@router.get("/multi-rater-types", response_model=list[MultiRaterTypeOut])
def list_multi_rater_types(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).list_multi_rater_types(user.company_id)


@router.post("/multi-rater-types", response_model=MultiRaterTypeOut, status_code=201)
def create_multi_rater_type(
    data: MultiRaterTypeIn,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).create_multi_rater_type(user.company_id, data)


@router.put("/multi-rater-types/{type_id}", response_model=MultiRaterTypeOut)
def update_multi_rater_type(
    type_id: uuid.UUID,
    data: MultiRaterTypeIn,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).update_multi_rater_type(user.company_id, type_id, data)


@router.delete("/multi-rater-types/{type_id}")
def delete_multi_rater_type(
    type_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).delete_multi_rater_type(user.company_id, type_id)


@router.get("/cycles/{cycle_id}/raters", response_model=list[ReviewRaterOut])
def list_raters(
    cycle_id: uuid.UUID,
    employee_id: uuid.UUID = Query(...),
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).list_raters(user.company_id, cycle_id, employee_id)


@router.post("/cycles/{cycle_id}/raters", response_model=ReviewRaterOut, status_code=201)
def add_rater(
    cycle_id: uuid.UUID,
    data: ReviewRaterAdd,
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).add_rater(user.company_id, cycle_id, data, user)


@router.delete("/raters/{rater_assignment_id}")
def remove_rater(
    rater_assignment_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).remove_rater(user.company_id, rater_assignment_id)


@router.post("/raters/{rater_assignment_id}/decline", response_model=ReviewRaterOut)
def decline_rater(
    rater_assignment_id: uuid.UUID,
    data: ReviewRaterDecline,
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).decline_rater(user.company_id, rater_assignment_id, data)


@router.get("/my-appraisal", response_model=MyAppraisalResponse)
def my_appraisal(
    user: User = Depends(
        require_permission("performance.goals", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).my_appraisal(user.company_id, user)


@router.post("/templates/{template_id}/calculate-score")
def calculate_template_score(
    template_id: uuid.UUID,
    data: dict[str, dict[str, str]],
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    from decimal import Decimal

    scores = {k: Decimal(v) for k, v in data.get("scores_by_method", {}).items()}
    return TemplateService(db).calculate_score(user.company_id, template_id, scores)


@router.post("/cycles/{cycle_id}/publish")
def publish_cycle(
    cycle_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.configure, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).publish_cycle(user.company_id, cycle_id)


@router.post("/templates/{template_id}/calculate-score")
def calculate_template_score(
    template_id: uuid.UUID,
    data: dict[str, dict[str, str]],
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    from decimal import Decimal

    scores = {k: Decimal(v) for k, v in data.get("scores_by_method", {}).items()}
    return TemplateService(db).calculate_score(user.company_id, template_id, scores)


@router.post("/cycles/{cycle_id}/publish")
def publish_cycle(
    cycle_id: uuid.UUID,
    user: User = Depends(
        require_permission(
            "performance.cycles", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    return TemplateService(db).publish_cycle(user.company_id, cycle_id)
