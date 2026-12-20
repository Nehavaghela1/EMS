import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AppraisalTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    includes_self_review: bool = True
    includes_multi_rater: bool = False
    includes_manager_review: bool = True
    includes_normalization: bool = False
    is_active: bool = True
    multi_rater_selected_by: Literal["employee_or_manager", "manager_only"] = "employee_or_manager"
    multi_rater_min: int = Field(default=0, ge=0)
    multi_rater_max: int = Field(default=5, ge=0)
    multi_rater_add_reportees_default: bool = False
    multi_rater_can_view_self_appraisal: bool = False
    weights_enabled: bool = False
    rating_type: str | None = None
    rating_decimal_places: int | None = None
    rating_allow_na: bool = False
    restrict_editing_final_rating: bool = False
    normalization_distribution: dict | None = None
    publish_mode: Literal["manual", "automatic"] = "manual"
    publish_outcomes: dict | None = None
    allow_employee_feedback: bool = False
    round_off_score: bool = False
    hide_score_from_appraisee: bool = False
    hide_score_from_multi_raters: bool = False
    hide_score_from_reviewers: bool = False
    include_empty_modules: bool = True
    show_rating_guideline: bool = False


class AppraisalTemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    includes_self_review: bool | None = None
    includes_multi_rater: bool | None = None
    includes_manager_review: bool | None = None
    includes_normalization: bool | None = None
    is_active: bool | None = None
    multi_rater_selected_by: Literal["employee_or_manager", "manager_only"] | None = None
    multi_rater_min: int | None = Field(default=None, ge=0)
    multi_rater_max: int | None = Field(default=None, ge=0)
    multi_rater_add_reportees_default: bool | None = None
    multi_rater_can_view_self_appraisal: bool | None = None
    weights_enabled: bool | None = None
    rating_type: str | None = None
    rating_decimal_places: int | None = None
    rating_allow_na: bool | None = None
    restrict_editing_final_rating: bool | None = None
    normalization_distribution: dict | None = None
    publish_mode: Literal["manual", "automatic"] | None = None
    publish_outcomes: dict | None = None
    allow_employee_feedback: bool | None = None
    round_off_score: bool | None = None
    hide_score_from_appraisee: bool | None = None
    hide_score_from_multi_raters: bool | None = None
    hide_score_from_reviewers: bool | None = None
    include_empty_modules: bool | None = None
    show_rating_guideline: bool | None = None


class AppraisalTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    description: str | None
    includes_self_review: bool
    includes_multi_rater: bool
    includes_manager_review: bool
    includes_normalization: bool
    is_active: bool
    multi_rater_selected_by: str
    multi_rater_min: int
    multi_rater_max: int
    multi_rater_add_reportees_default: bool
    multi_rater_can_view_self_appraisal: bool
    weights_enabled: bool
    rating_type: str | None = None
    rating_decimal_places: int | None = None
    rating_allow_na: bool = False
    restrict_editing_final_rating: bool = False
    normalization_distribution: dict | None = None
    publish_mode: str = "manual"
    publish_outcomes: dict | None = None
    allow_employee_feedback: bool = False
    round_off_score: bool = False
    hide_score_from_appraisee: bool = False
    hide_score_from_multi_raters: bool = False
    hide_score_from_reviewers: bool = False
    include_empty_modules: bool = True
    show_rating_guideline: bool = False
    created_at: datetime
    # How many cycles use this template; a template in use is locked (structure).
    cycle_count: int = 0


class SectionItemIn(BaseModel):
    review_type: Literal["self", "multi_rater", "manager"]
    method: Literal["kra", "goals", "competency", "review_questions"]
    enabled: bool = True
    has_ratings: bool = True
    has_comments: bool = True
    ratings_mandatory: bool = False
    comments_mandatory: bool = False
    display_order: int = 0
    guideline_document_url: str | None = Field(default=None, max_length=500)

    @field_validator("guideline_document_url")
    @classmethod
    def _guideline_link(cls, v: str | None) -> str | None:
        # A link to a file stored through /files: a relative app path, or https.
        if v is None or not v.strip():
            return None
        v = v.strip()
        bad = any(c.isspace() or ord(c) < 32 for c in v) or "\\" in v
        relative = v.startswith("/") and not v.startswith("//")
        if bad or not (relative or v.startswith("https://")):
            raise ValueError("The guideline document must be a stored file link.")
        return v


class SectionItemOut(SectionItemIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class ReviewerLevelIn(BaseModel):
    level_order: int = Field(..., ge=1)
    source: str = Field(default="reporting_to", max_length=40)
    depth: int = Field(default=1, ge=1)
    requires_approval: bool = False


class ReviewerLevelOut(ReviewerLevelIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class RatingBandIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    min_score: Decimal
    max_score: Decimal
    display_order: int = 0


class RatingBandOut(RatingBandIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class TemplateWeightIn(BaseModel):
    method: Literal["kra", "goals", "competency", "review_questions"]
    weight: Decimal = Field(..., ge=0, le=100)


class TemplateWeightOut(TemplateWeightIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class MultiRaterTypeIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    disable_decline_rating: bool = False
    display_order: int = 0


class MultiRaterTypeOut(MultiRaterTypeIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class ReviewRaterAdd(BaseModel):
    employee_id: uuid.UUID
    rater_id: uuid.UUID
    rater_type_id: uuid.UUID


class ReviewRaterDecline(BaseModel):
    reason: str = Field(..., min_length=1, max_length=1000)


class ReviewRaterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cycle_id: uuid.UUID
    employee_id: uuid.UUID
    rater_id: uuid.UUID
    rater_type_id: uuid.UUID
    status: str
    declined_reason: str | None
    selected_by: str
    #: Filled in when listing, so a picker can show who was chosen.
    rater_name: str | None = None


class MyAppraisalResponse(BaseModel):
    cycle_id: uuid.UUID | None = None
    cycle_name: str | None = None
    self_review_deadline: date | None = None
    manager_review_deadline: date | None = None
    includes_self_review: bool = False
    includes_multi_rater: bool = False
    includes_manager_review: bool = False
    sections: list[SectionItemOut] = []
    multi_raters: list[ReviewRaterOut] | None = None
    # Step 5 "show rating guideline": the bands are sent only when it is on.
    show_rating_guideline: bool = False
    rating_guideline: list[RatingBandOut] | None = None


ScoreAudience = Literal["administrator", "appraisee", "multi_rater", "reviewer"]


class ScoreCalculateRequest(BaseModel):
    scores_by_method: dict[str, Decimal]
    # Who the score is being shown to; each hide_score_from_* switch hides it
    # from its own audience only. The administrator always sees it.
    audience: ScoreAudience = "administrator"


class ScoreCalculateResponse(BaseModel):
    # None when the template hides the score from this audience.
    final_score: Decimal | None
    band_name: str | None = None
    score_hidden: bool = False
