import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.performance.models import (
    AppraisalTemplate,
    AppraisalTemplateReviewerLevel,
    AppraisalTemplateSection,
    AppraisalTemplateWeight,
    MultiRaterType,
    PerformanceCycle,
    RatingBand,
    ReviewRater,
)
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


class TemplateService:
    def __init__(self, db: Session):
        self.db = db

    def _get_template(self, company_id: uuid.UUID, template_id: uuid.UUID) -> AppraisalTemplate:
        t = self.db.scalar(
            select(AppraisalTemplate).where(
                AppraisalTemplate.id == template_id,
                AppraisalTemplate.company_id == company_id,
                AppraisalTemplate.deleted_at.is_(None),
            )
        )
        if t is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Appraisal template not found"
            )
        return t

    def list_templates(self, company_id: uuid.UUID) -> list[AppraisalTemplateResponse]:
        rows = self.db.scalars(
            select(AppraisalTemplate)
            .where(
                AppraisalTemplate.company_id == company_id,
                AppraisalTemplate.deleted_at.is_(None),
            )
            .order_by(AppraisalTemplate.created_at.desc())
        ).all()
        return [AppraisalTemplateResponse.model_validate(r) for r in rows]

    def get_template(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> AppraisalTemplateResponse:
        return AppraisalTemplateResponse.model_validate(self._get_template(company_id, template_id))

    def create_template(
        self, company_id: uuid.UUID, data: AppraisalTemplateCreate
    ) -> AppraisalTemplateResponse:
        t = AppraisalTemplate(
            company_id=company_id,
            name=data.name.strip(),
            **data.model_dump(exclude={"name"}),
        )
        self.db.add(t)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Template name already exists in this company",
            ) from exc
        self.db.refresh(t)
        return AppraisalTemplateResponse.model_validate(t)

    def update_template(
        self, company_id: uuid.UUID, template_id: uuid.UUID, data: AppraisalTemplateUpdate
    ) -> AppraisalTemplateResponse:
        t = self._get_template(company_id, template_id)
        for field, val in data.model_dump(exclude_unset=True).items():
            setattr(t, field, val.strip() if isinstance(val, str) else val)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Template name already exists in this company",
            ) from exc
        self.db.refresh(t)
        return AppraisalTemplateResponse.model_validate(t)

    def delete_template(self, company_id: uuid.UUID, template_id: uuid.UUID) -> dict[str, str]:
        t = self._get_template(company_id, template_id)
        in_use = self.db.scalar(
            select(PerformanceCycle.id).where(
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.template_id == template_id,
                PerformanceCycle.deleted_at.is_(None),
            )
        )
        if in_use is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot delete template that is in use by a performance cycle",
            )
        self.db.delete(t)
        self.db.commit()
        return {"status": "deleted"}

    def duplicate_template(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> AppraisalTemplateResponse:
        src = self._get_template(company_id, template_id)
        copy_name = f"{src.name} (Copy)"
        dup = AppraisalTemplate(
            company_id=company_id,
            name=copy_name,
            description=src.description,
            includes_self_review=src.includes_self_review,
            includes_multi_rater=src.includes_multi_rater,
            includes_manager_review=src.includes_manager_review,
            includes_normalization=src.includes_normalization,
            is_active=src.is_active,
            multi_rater_selected_by=src.multi_rater_selected_by,
            multi_rater_min=src.multi_rater_min,
            multi_rater_max=src.multi_rater_max,
            multi_rater_add_reportees_default=src.multi_rater_add_reportees_default,
            multi_rater_can_view_self_appraisal=src.multi_rater_can_view_self_appraisal,
            weights_enabled=src.weights_enabled,
        )
        self.db.add(dup)
        self.db.flush()

        for s in self.db.scalars(
            select(AppraisalTemplateSection).where(AppraisalTemplateSection.template_id == src.id)
        ).all():
            self.db.add(
                AppraisalTemplateSection(
                    company_id=company_id,
                    template_id=dup.id,
                    review_type=s.review_type,
                    method=s.method,
                    enabled=s.enabled,
                    has_ratings=s.has_ratings,
                    has_comments=s.has_comments,
                    ratings_mandatory=s.ratings_mandatory,
                    comments_mandatory=s.comments_mandatory,
                    display_order=s.display_order,
                )
            )
        for lvl in self.db.scalars(
            select(AppraisalTemplateReviewerLevel).where(
                AppraisalTemplateReviewerLevel.template_id == src.id
            )
        ).all():
            self.db.add(
                AppraisalTemplateReviewerLevel(
                    company_id=company_id,
                    template_id=dup.id,
                    level_order=lvl.level_order,
                    source=lvl.source,
                    depth=lvl.depth,
                    requires_approval=lvl.requires_approval,
                )
            )
        for b in self.db.scalars(select(RatingBand).where(RatingBand.template_id == src.id)).all():
            self.db.add(
                RatingBand(
                    company_id=company_id,
                    template_id=dup.id,
                    name=b.name,
                    min_score=b.min_score,
                    max_score=b.max_score,
                    display_order=b.display_order,
                )
            )
        for w in self.db.scalars(
            select(AppraisalTemplateWeight).where(AppraisalTemplateWeight.template_id == src.id)
        ).all():
            self.db.add(
                AppraisalTemplateWeight(
                    company_id=company_id,
                    template_id=dup.id,
                    method=w.method,
                    weight=w.weight,
                )
            )
        self.db.commit()
        self.db.refresh(dup)
        return AppraisalTemplateResponse.model_validate(dup)

    def get_sections(self, company_id: uuid.UUID, template_id: uuid.UUID) -> list[SectionItemOut]:
        self._get_template(company_id, template_id)
        rows = self.db.scalars(
            select(AppraisalTemplateSection)
            .where(AppraisalTemplateSection.template_id == template_id)
            .order_by(AppraisalTemplateSection.display_order.asc())
        ).all()
        return [SectionItemOut.model_validate(r) for r in rows]

    def replace_sections(
        self, company_id: uuid.UUID, template_id: uuid.UUID, items: list[SectionItemIn]
    ) -> list[SectionItemOut]:
        self._get_template(company_id, template_id)
        seen: set[tuple[str, str]] = set()
        for item in items:
            key = (item.review_type, item.method)
            if key in seen:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Duplicate section for {item.review_type} / {item.method}",
                )
            seen.add(key)
        for old in self.db.scalars(
            select(AppraisalTemplateSection).where(
                AppraisalTemplateSection.template_id == template_id
            )
        ).all():
            self.db.delete(old)
        self.db.flush()
        created: list[AppraisalTemplateSection] = []
        for item in items:
            row = AppraisalTemplateSection(
                company_id=company_id, template_id=template_id, **item.model_dump()
            )
            self.db.add(row)
            created.append(row)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [SectionItemOut.model_validate(r) for r in created]

    def get_reviewer_levels(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> list[ReviewerLevelOut]:
        self._get_template(company_id, template_id)
        rows = self.db.scalars(
            select(AppraisalTemplateReviewerLevel)
            .where(AppraisalTemplateReviewerLevel.template_id == template_id)
            .order_by(AppraisalTemplateReviewerLevel.level_order.asc())
        ).all()
        return [ReviewerLevelOut.model_validate(r) for r in rows]

    def replace_reviewer_levels(
        self, company_id: uuid.UUID, template_id: uuid.UUID, items: list[ReviewerLevelIn]
    ) -> list[ReviewerLevelOut]:
        self._get_template(company_id, template_id)
        for old in self.db.scalars(
            select(AppraisalTemplateReviewerLevel).where(
                AppraisalTemplateReviewerLevel.template_id == template_id
            )
        ).all():
            self.db.delete(old)
        self.db.flush()
        created: list[AppraisalTemplateReviewerLevel] = []
        for item in sorted(items, key=lambda x: x.level_order):
            row = AppraisalTemplateReviewerLevel(
                company_id=company_id, template_id=template_id, **item.model_dump()
            )
            self.db.add(row)
            created.append(row)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [ReviewerLevelOut.model_validate(r) for r in created]

    def get_rating_bands(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> list[RatingBandOut]:
        self._get_template(company_id, template_id)
        rows = self.db.scalars(
            select(RatingBand)
            .where(RatingBand.template_id == template_id)
            .order_by(RatingBand.display_order.asc())
        ).all()
        return [RatingBandOut.model_validate(r) for r in rows]

    def replace_rating_bands(
        self, company_id: uuid.UUID, template_id: uuid.UUID, items: list[RatingBandIn]
    ) -> list[RatingBandOut]:
        self._get_template(company_id, template_id)
        sorted_bands = sorted(items, key=lambda b: b.min_score)
        for i, b in enumerate(sorted_bands):
            if b.min_score > b.max_score:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Rating band min_score cannot exceed max_score",
                )
            if i > 0 and b.min_score <= sorted_bands[i - 1].max_score:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Rating bands must not overlap",
                )
        for old in self.db.scalars(
            select(RatingBand).where(RatingBand.template_id == template_id)
        ).all():
            self.db.delete(old)
        self.db.flush()
        created: list[RatingBand] = []
        for item in items:
            row = RatingBand(company_id=company_id, template_id=template_id, **item.model_dump())
            self.db.add(row)
            created.append(row)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [RatingBandOut.model_validate(r) for r in created]

    def get_weights(self, company_id: uuid.UUID, template_id: uuid.UUID) -> list[TemplateWeightOut]:
        self._get_template(company_id, template_id)
        rows = self.db.scalars(
            select(AppraisalTemplateWeight).where(
                AppraisalTemplateWeight.template_id == template_id
            )
        ).all()
        return [TemplateWeightOut.model_validate(r) for r in rows]

    def replace_weights(
        self, company_id: uuid.UUID, template_id: uuid.UUID, items: list[TemplateWeightIn]
    ) -> list[TemplateWeightOut]:
        t = self._get_template(company_id, template_id)
        if t.weights_enabled:
            total = sum((w.weight for w in items), Decimal("0.00"))
            if total != Decimal("100") and total != Decimal("100.00"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Template weights must total 100 when weights are enabled",
                )
        for old in self.db.scalars(
            select(AppraisalTemplateWeight).where(
                AppraisalTemplateWeight.template_id == template_id
            )
        ).all():
            self.db.delete(old)
        self.db.flush()
        created: list[AppraisalTemplateWeight] = []
        for item in items:
            row = AppraisalTemplateWeight(
                company_id=company_id, template_id=template_id, **item.model_dump()
            )
            self.db.add(row)
            created.append(row)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [TemplateWeightOut.model_validate(r) for r in created]

    def list_multi_rater_types(self, company_id: uuid.UUID) -> list[MultiRaterTypeOut]:
        rows = self.db.scalars(
            select(MultiRaterType)
            .where(MultiRaterType.company_id == company_id, MultiRaterType.deleted_at.is_(None))
            .order_by(MultiRaterType.display_order.asc())
        ).all()
        if not rows:
            for idx, name in enumerate(["Peers", "Manager", "Junior", "Senior"]):
                self.db.add(
                    MultiRaterType(
                        company_id=company_id,
                        name=name,
                        disable_decline_rating=False,
                        display_order=idx,
                    )
                )
            self.db.commit()
            rows = self.db.scalars(
                select(MultiRaterType)
                .where(
                    MultiRaterType.company_id == company_id,
                    MultiRaterType.deleted_at.is_(None),
                )
                .order_by(MultiRaterType.display_order.asc())
            ).all()
        return [MultiRaterTypeOut.model_validate(r) for r in rows]

    def create_multi_rater_type(
        self, company_id: uuid.UUID, data: MultiRaterTypeIn
    ) -> MultiRaterTypeOut:
        row = MultiRaterType(company_id=company_id, **data.model_dump())
        self.db.add(row)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Multi-rater type already exists",
            ) from exc
        self.db.refresh(row)
        return MultiRaterTypeOut.model_validate(row)

    def update_multi_rater_type(
        self, company_id: uuid.UUID, type_id: uuid.UUID, data: MultiRaterTypeIn
    ) -> MultiRaterTypeOut:
        row = self.db.scalar(
            select(MultiRaterType).where(
                MultiRaterType.id == type_id,
                MultiRaterType.company_id == company_id,
                MultiRaterType.deleted_at.is_(None),
            )
        )
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Multi-rater type not found"
            )
        row.name = data.name.strip()
        row.disable_decline_rating = data.disable_decline_rating
        row.display_order = data.display_order
        self.db.commit()
        self.db.refresh(row)
        return MultiRaterTypeOut.model_validate(row)

    def delete_multi_rater_type(self, company_id: uuid.UUID, type_id: uuid.UUID) -> dict[str, str]:
        row = self.db.scalar(
            select(MultiRaterType).where(
                MultiRaterType.id == type_id,
                MultiRaterType.company_id == company_id,
                MultiRaterType.deleted_at.is_(None),
            )
        )
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Multi-rater type not found"
            )
        self.db.delete(row)
        self.db.commit()
        return {"status": "deleted"}

    def list_raters(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[ReviewRaterOut]:
        rows = self.db.scalars(
            select(ReviewRater).where(
                ReviewRater.company_id == company_id,
                ReviewRater.cycle_id == cycle_id,
                ReviewRater.employee_id == employee_id,
                ReviewRater.deleted_at.is_(None),
            )
        ).all()
        return [ReviewRaterOut.model_validate(r) for r in rows]

    def add_rater(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, data: ReviewRaterAdd, actor: User
    ) -> ReviewRaterOut:
        if data.employee_id == data.rater_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An employee cannot be their own multi-rater",
            )
        cycle = self.db.scalar(
            select(PerformanceCycle).where(
                PerformanceCycle.id == cycle_id,
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
            )
        )
        if cycle is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cycle not found")

        selected_by = "admin"
        if actor.role == UserRole.employee:
            selected_by = "employee"
        elif actor.role == UserRole.manager:
            selected_by = "manager"

        if cycle.template_id is not None:
            t = self._get_template(company_id, cycle.template_id)
            if t.multi_rater_selected_by == "manager_only" and actor.role == UserRole.employee:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only managers or admins can select multi-raters for this template",
                )
            existing_count = len(
                self.db.scalars(
                    select(ReviewRater.id).where(
                        ReviewRater.company_id == company_id,
                        ReviewRater.cycle_id == cycle_id,
                        ReviewRater.employee_id == data.employee_id,
                        ReviewRater.deleted_at.is_(None),
                    )
                ).all()
            )
            if existing_count >= t.multi_rater_max:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot exceed multi_rater_max ({t.multi_rater_max})",
                )

        row = ReviewRater(
            company_id=company_id,
            cycle_id=cycle_id,
            employee_id=data.employee_id,
            rater_id=data.rater_id,
            rater_type_id=data.rater_type_id,
            status="pending",
            selected_by=selected_by,
        )
        self.db.add(row)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rater already assigned to this employee in this cycle",
            ) from exc
        self.db.refresh(row)
        return ReviewRaterOut.model_validate(row)

    def remove_rater(self, company_id: uuid.UUID, rater_assignment_id: uuid.UUID) -> dict[str, str]:
        row = self.db.scalar(
            select(ReviewRater).where(
                ReviewRater.id == rater_assignment_id,
                ReviewRater.company_id == company_id,
                ReviewRater.deleted_at.is_(None),
            )
        )
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Rater assignment not found"
            )
        self.db.delete(row)
        self.db.commit()
        return {"status": "deleted"}

    def decline_rater(
        self, company_id: uuid.UUID, rater_assignment_id: uuid.UUID, data: ReviewRaterDecline
    ) -> ReviewRaterOut:
        row = self.db.scalar(
            select(ReviewRater).where(
                ReviewRater.id == rater_assignment_id,
                ReviewRater.company_id == company_id,
                ReviewRater.deleted_at.is_(None),
            )
        )
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Rater assignment not found"
            )
        rtype = self.db.scalar(
            select(MultiRaterType).where(
                MultiRaterType.id == row.rater_type_id,
                MultiRaterType.company_id == company_id,
            )
        )
        if rtype is not None and rtype.disable_decline_rating:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Declining is disabled for this rater type",
            )
        row.status = "declined"
        row.declined_reason = data.reason.strip()
        self.db.commit()
        self.db.refresh(row)
        return ReviewRaterOut.model_validate(row)

    def my_appraisal(self, company_id: uuid.UUID, user: User) -> MyAppraisalResponse:
        emp = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.user_id == user.id,
                Employee.deleted_at.is_(None),
            )
        )
        if emp is None:
            return MyAppraisalResponse()
        cycle = self.db.scalar(
            select(PerformanceCycle)
            .where(
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
            )
            .order_by(PerformanceCycle.created_at.desc())
            .limit(1)
        )
        if cycle is None:
            return MyAppraisalResponse()

        sections: list[SectionItemOut] = []
        inc_self = True
        inc_mr = False
        inc_mgr = True
        raters: list[ReviewRaterOut] | None = None

        if cycle.template_id is not None:
            t = self._get_template(company_id, cycle.template_id)
            inc_self = t.includes_self_review
            inc_mr = t.includes_multi_rater
            inc_mgr = t.includes_manager_review
            sections = [
                s
                for s in self.get_sections(company_id, t.id)
                if s.review_type == "self" and s.enabled
            ]
            if t.multi_rater_can_view_self_appraisal:
                raters = self.list_raters(company_id, cycle.id, emp.id)

        return MyAppraisalResponse(
            cycle_id=cycle.id,
            cycle_name=cycle.name,
            self_review_deadline=cycle.self_review_deadline,
            manager_review_deadline=cycle.manager_review_deadline,
            includes_self_review=inc_self,
            includes_multi_rater=inc_mr,
            includes_manager_review=inc_mgr,
            sections=sections,
            multi_raters=raters,
        )

    def calculate_score(
        self, company_id: uuid.UUID, template_id: uuid.UUID, scores_by_method: dict[str, Decimal]
    ):
        from decimal import ROUND_HALF_UP

        from app.modules.performance.template_schemas import ScoreCalculateResponse

        t = self._get_template(company_id, template_id)
        dp = t.rating_decimal_places if t.rating_decimal_places is not None else 2
        q = Decimal(10) ** (-dp)

        if t.weights_enabled:
            weights = {w.method: w.weight for w in self.get_weights(company_id, template_id)}
            raw = sum(
                (
                    Decimal(scores_by_method.get(m, Decimal("0"))) * w / Decimal("100")
                    for m, w in weights.items()
                ),
                Decimal("0.00"),
            )
        else:
            vals = [Decimal(v) for v in scores_by_method.values()]
            raw = sum(vals, Decimal("0.00")) / Decimal(len(vals)) if vals else Decimal("0.00")

        final_score = raw.quantize(q, rounding=ROUND_HALF_UP)
        bands = self.get_rating_bands(company_id, template_id)
        band_name = next(
            (b.name for b in bands if b.min_score <= final_score <= b.max_score),
            None,
        )
        return ScoreCalculateResponse(final_score=final_score, band_name=band_name)

    def publish_cycle(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> dict[str, str]:
        cycle = self.db.scalar(
            select(PerformanceCycle).where(
                PerformanceCycle.id == cycle_id,
                PerformanceCycle.company_id == company_id,
                PerformanceCycle.deleted_at.is_(None),
            )
        )
        if cycle is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cycle not found")
        mode = "manual"
        if cycle.template_id is not None:
            t = self._get_template(company_id, cycle.template_id)
            mode = t.publish_mode
        return {"cycle_id": str(cycle.id), "status": "published", "publish_mode": mode}
