import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy import (
    Numeric as SANumeric,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import TenantBase


class CycleType(str, enum.Enum):
    annual = "annual"
    half_yearly = "half_yearly"
    quarterly = "quarterly"


class CycleStatus(str, enum.Enum):
    draft = "draft"
    active = "active"
    closed = "closed"


class GoalStatus(str, enum.Enum):
    draft = "draft"
    in_progress = "in_progress"
    completed = "completed"


class GoalApproval(str, enum.Enum):
    pending_approval = "pending_approval"
    approved = "approved"
    rejected = "rejected"


class ReviewerRole(str, enum.Enum):
    self = "self"
    manager = "manager"
    # peer is reserved for future 360-degree peer review workflows;
    # not currently implemented in endpoints or UI.
    peer = "peer"


class PerformanceCycle(TenantBase):
    """RLS: Yes (Spec 7.5)."""

    __tablename__ = "performance_cycles"

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    cycle_type: Mapped[CycleType] = mapped_column(
        SAEnum(CycleType, name="cycle_type"), nullable=False, default=CycleType.annual
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[CycleStatus] = mapped_column(
        SAEnum(CycleStatus, name="cycle_status"), nullable=False, default=CycleStatus.draft
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("appraisal_templates.id", ondelete="RESTRICT"), nullable=True
    )
    self_review_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    manager_review_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: Phase 9 (9.4): the employees this cycle is for; None means everyone.
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_groups.id"), nullable=True
    )
    # -- WP26: how this cycle reviews people. Editable only while the cycle is a draft.
    rating_scale: Mapped[str] = mapped_column(
        String(20), nullable=False, default="one_to_five", server_default="one_to_five"
    )
    #: One label per rating point, lowest first.
    rating_labels: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    self_review_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    #: self | manager | both
    reviewers: Mapped[str] = mapped_column(
        String(10), nullable=False, default="both", server_default="both"
    )
    min_service_months: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    #: Section name -> whole-number weight; must total 100 before the cycle opens.
    section_weightages: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: {"Goals": 70, "Competencies": 30},
        server_default=text("""'{"Goals": 100}'::jsonb"""),
    )

    goals: Mapped[list["PerformanceGoal"]] = relationship(
        "PerformanceGoal", cascade="all, delete-orphan", passive_deletes=True
    )


class PerformanceGoal(TenantBase):
    """RLS: Yes (Spec 7.5)."""

    __tablename__ = "performance_goals"

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("performance_cycles.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    weightage: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    target_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[GoalStatus] = mapped_column(
        SAEnum(GoalStatus, name="goal_status"), nullable=False, default=GoalStatus.draft
    )
    approval_status: Mapped[GoalApproval] = mapped_column(
        SAEnum(GoalApproval, name="goal_approval_status"),
        nullable=False,
        default=GoalApproval.approved,
        server_default=text("'approved'"),
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    progress: Mapped[int] = mapped_column(nullable=False, default=0)
    self_rating: Mapped[Decimal | None] = mapped_column(SANumeric(3, 1), nullable=True)
    self_comments: Mapped[str | None] = mapped_column(Text, nullable=True)

    reviews: Mapped[list["PerformanceReview"]] = relationship(
        "PerformanceReview", cascade="all, delete-orphan", passive_deletes=True
    )
    progress_history: Mapped[list["PerformanceGoalProgressHistory"]] = relationship(
        "PerformanceGoalProgressHistory", cascade="all, delete-orphan", passive_deletes=True
    )


class PerformanceGoalProgressHistory(TenantBase):
    """RLS: Yes."""

    __tablename__ = "performance_goal_progress_history"

    goal_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("performance_goals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    updated_by_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    old_progress: Mapped[int] = mapped_column(nullable=False)
    new_progress: Mapped[int] = mapped_column(nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class PerformanceReview(TenantBase):
    """RLS: Yes (Spec 7.5)."""

    __tablename__ = "performance_reviews"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "goal_id",
            "reviewer_role",
            name="uq_performance_reviews_goal_reviewer_role",
        ),
    )

    goal_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("performance_goals.id", ondelete="CASCADE"),
        nullable=False,
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    reviewer_role: Mapped[ReviewerRole] = mapped_column(
        SAEnum(ReviewerRole, name="reviewer_role"), nullable=False
    )
    rating: Mapped[Decimal] = mapped_column(SANumeric(3, 1), nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=SANumeric() if False else None
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="submitted")
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopened_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reopen_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PerformanceSummary(TenantBase):
    """RLS: Yes (Spec 7.5)."""

    __tablename__ = "performance_summaries"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "employee_id", "cycle_id", name="uq_performance_summaries_employee_cycle"
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("performance_cycles.id"), nullable=False
    )
    final_rating: Mapped[Decimal] = mapped_column(SANumeric(3, 1), nullable=False)
    overall_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    salary_revision_recommended: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    recommended_increment_percent: Mapped[Decimal | None] = mapped_column(
        SANumeric(5, 2), nullable=True
    )
    reviewed_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    finalized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PIPStatus(str, enum.Enum):
    draft = "draft"
    active = "active"
    passed = "passed"
    failed = "failed"
    cancelled = "cancelled"
    extended = "extended"


class PerformancePIP(TenantBase):
    """Performance Improvement Plan (PIP)."""

    __tablename__ = "performance_pips"

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    mentor_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    milestones_kpis: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    previous_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    extension_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    outcome_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evaluated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class PerformancePIPCheckIn(TenantBase):
    """Performance Improvement Plan Check-in Notes. RLS: Yes (Spec 7.5)."""

    __tablename__ = "performance_pip_checkins"

    pip_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("performance_pips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    note: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


class SeparationDecision(TenantBase):
    """HR Decision on Failed PIP. RLS: Yes."""

    __tablename__ = "separation_decisions"

    pip_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("performance_pips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    decision: Mapped[str] = mapped_column(String(50), nullable=False)
    decided_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_working_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notice_choice: Mapped[str | None] = mapped_column(String(50), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)


_COMPANY_CASCADE = "companies.id"


class PerformanceQuestion(TenantBase):
    """RLS: Yes. One version of one question in a company's bank (WP26).

    A question keeps every version it ever had: ``root_id`` ties them together and
    ``is_current`` marks the one the bank shows. A version a non-draft cycle uses is
    never changed; editing it writes a new version instead, so a past review still
    reads as it was answered."""

    __tablename__ = "performance_questions"
    __table_args__ = (Index("ix_performance_questions_company_root", "company_id", "root_id"),)
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(_COMPANY_CASCADE, ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    root_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    competency: Mapped[str] = mapped_column(String(100), nullable=False)
    #: rating | yes_no | text
    answer_type: Mapped[str] = mapped_column(String(10), nullable=False)
    #: self | manager | both
    applies_to: Mapped[str] = mapped_column(String(10), nullable=False, default="both")
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PerformanceCycleQuestion(TenantBase):
    """RLS: Yes. A question version a cycle asks, in the cycle's order (WP26)."""

    __tablename__ = "performance_cycle_questions"
    __table_args__ = (
        UniqueConstraint("cycle_id", "question_id", name="uq_performance_cycle_questions"),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(_COMPANY_CASCADE, ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("performance_cycles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("performance_questions.id"), nullable=False
    )
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    question: Mapped["PerformanceQuestion"] = relationship(lazy="joined")


class PerformanceAnswer(TenantBase):
    """RLS: Yes. One reviewer's answer to one question version for one employee (WP26)."""

    __tablename__ = "performance_answers"
    __table_args__ = (
        UniqueConstraint(
            "cycle_id",
            "employee_id",
            "reviewer_role",
            "question_id",
            name="uq_performance_answers_one_per_question",
        ),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(_COMPANY_CASCADE, ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("performance_cycles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    #: self | manager
    reviewer_role: Mapped[str] = mapped_column(String(10), nullable=False)
    question_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("performance_questions.id"), nullable=False
    )
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    yes_no: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    text_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    question: Mapped["PerformanceQuestion"] = relationship(lazy="joined")


class PerformanceKRA(TenantBase):
    __tablename__ = "performance_kras"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    weightage: Mapped[Decimal] = mapped_column(
        SANumeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PerformanceSkill(TenantBase):
    __tablename__ = "performance_skills"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    skill_level: Mapped[str] = mapped_column(String(50), nullable=False, default="intermediate")
    weightage: Mapped[Decimal] = mapped_column(
        SANumeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PerformanceCompetency(TenantBase):
    __tablename__ = "performance_competencies"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="core")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PotentialBand(TenantBase):
    __tablename__ = "potential_bands"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    min_score: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    max_score: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AppraisalTemplate(TenantBase):
    __tablename__ = "appraisal_templates"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_appraisal_templates_company_name"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    includes_self_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    includes_multi_rater: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    includes_manager_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    includes_normalization: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Multi-rater settings
    multi_rater_selected_by: Mapped[str] = mapped_column(
        String(30), nullable=False, default="employee_or_manager"
    )
    multi_rater_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    multi_rater_max: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    multi_rater_add_reportees_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    multi_rater_can_view_self_appraisal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    # Package 59 fields (created now, populated in 59)
    rating_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    rating_decimal_places: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rating_allow_na: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    restrict_editing_final_rating: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    weights_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    normalization_distribution: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    publish_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    publish_outcomes: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    allow_employee_feedback: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Step 5 "advanced" (PERFORMANCE_SPEC 2, step 5). The three hide_score_from_*
    # switches are independent: each hides the score from one audience only.
    round_off_score: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    hide_score_from_appraisee: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    hide_score_from_multi_raters: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    hide_score_from_reviewers: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    include_empty_modules: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    show_rating_guideline: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class AppraisalTemplateSection(TenantBase):
    __tablename__ = "appraisal_template_sections"
    __table_args__ = (
        UniqueConstraint(
            "template_id", "review_type", "method", name="uq_template_section_type_method"
        ),
    )

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("appraisal_templates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    review_type: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # self | multi_rater | manager
    method: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # kra | goals | competency | review_questions
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    has_ratings: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    has_comments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ratings_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    comments_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Guideline document an admin uploads for the employee (step 2): a link to a
    # file already stored through /files.
    guideline_document_url: Mapped[str | None] = mapped_column(String(500), nullable=True)


class AppraisalTemplateReviewerLevel(TenantBase):
    __tablename__ = "appraisal_template_reviewer_levels"
    __table_args__ = (
        UniqueConstraint("template_id", "level_order", name="uq_template_reviewer_level_order"),
    )

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("appraisal_templates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    level_order: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="reporting_to")
    depth: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MultiRaterType(TenantBase):
    __tablename__ = "multi_rater_types"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_multi_rater_types_company_name"),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    disable_decline_rating: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ReviewRater(TenantBase):
    __tablename__ = "review_raters"
    __table_args__ = (
        UniqueConstraint(
            "cycle_id", "employee_id", "rater_id", name="uq_review_raters_cycle_emp_rater"
        ),
    )

    cycle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("performance_cycles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rater_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rater_type_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("multi_rater_types.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    declined_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    selected_by: Mapped[str] = mapped_column(String(20), nullable=False, default="employee")


class RatingBand(TenantBase):
    __tablename__ = "rating_bands"

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("appraisal_templates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    min_score: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    max_score: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AppraisalTemplateWeight(TenantBase):
    __tablename__ = "appraisal_template_weights"
    __table_args__ = (UniqueConstraint("template_id", "method", name="uq_template_weight_method"),)

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("appraisal_templates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    method: Mapped[str] = mapped_column(String(30), nullable=False)
    weight: Mapped[Decimal] = mapped_column(SANumeric(5, 2), nullable=False)
