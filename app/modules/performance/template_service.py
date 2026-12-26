"""Business rules for appraisal templates (PERFORMANCE_SPEC section 2).

No SQL (TemplateRepository), no HTTP. Raises AppError subclasses only and owns
every commit (Spec 6.6, 6.7).
"""

import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.approval_authority import can_approve_for
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.identity.service import SettingsService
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
from app.modules.performance.template_repository import Child, TemplateRepository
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
    ScoreAudience,
    ScoreCalculateResponse,
    SectionItemIn,
    SectionItemOut,
    TemplateWeightIn,
    TemplateWeightOut,
)
from app.modules.platform.service import AuditService

EVALUATION_METHODS = ("kra", "goals", "competency", "review_questions")

# Fields that shape how a review is run and scored. Once a cycle uses the
# template they are locked: changing them would change a running appraisal.
# Name, description and active stay editable; duplicate the template to change
# the rest.
STRUCTURE_FIELDS = frozenset(
    {
        "includes_self_review",
        "includes_multi_rater",
        "includes_manager_review",
        "includes_normalization",
        "multi_rater_selected_by",
        "multi_rater_min",
        "multi_rater_max",
        "weights_enabled",
        "rating_type",
        "rating_decimal_places",
        "rating_allow_na",
        "normalization_distribution",
        "round_off_score",
        "include_empty_modules",
    }
)

_HIDE_FLAG: dict[str, str] = {
    "appraisee": "hide_score_from_appraisee",
    "multi_rater": "hide_score_from_multi_raters",
    "reviewer": "hide_score_from_reviewers",
}

# Product defaults offered to a company that has none yet; editable afterwards.
DEFAULT_RATER_TYPES = ("Peers", "Manager", "Junior", "Senior")
_DEFAULT_RATER_TYPES = DEFAULT_RATER_TYPES


def _fmt(value: Decimal) -> str:
    """A total as people write it: 95, 105, 99.5 (no trailing zeros)."""
    text = format(value.normalize(), "f")
    return text


def _places(decimal_places: int | None) -> int:
    """Score precision. Unset means one decimal, matching the spec's bands
    (3.1-4.0, 4.1-5.0)."""
    return 1 if decimal_places is None else decimal_places


def _band_step(decimal_places: int | None) -> Decimal:
    """Smallest score step: bands 3.1-4.0 and 4.1-5.0 touch at one decimal."""
    return Decimal(1).scaleb(-_places(decimal_places))


class TemplateService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = TemplateRepository(db)
        self.audit = AuditService(db)

    # --- helpers ----------------------------------------------------------------

    def _get_template(self, company_id: uuid.UUID, template_id: uuid.UUID) -> AppraisalTemplate:
        t = self.repo.get_template(company_id, template_id)
        if t is None:
            raise NotFoundError("Appraisal template not found.")
        return t

    def _response(self, t: AppraisalTemplate, cycle_count: int) -> AppraisalTemplateResponse:
        out = AppraisalTemplateResponse.model_validate(t)
        out.cycle_count = cycle_count
        return out

    def _assert_structure_editable(self, company_id: uuid.UUID, t: AppraisalTemplate) -> None:
        used = self.repo.cycle_count(company_id, t.id)
        if used:
            raise ConflictError(
                f"This template is used by {used} cycle(s), so its structure cannot change. "
                "Duplicate it and edit the copy.",
                details={"cycle_count": used},
            )

    @staticmethod
    def _check_rater_range(min_raters: int, max_raters: int) -> None:
        if min_raters > max_raters:
            raise ValidationError(
                f"The minimum number of raters ({min_raters}) cannot be more than "
                f"the maximum ({max_raters}).",
                details={"field": "multi_rater_min"},
            )

    @staticmethod
    def _check_normalization(distribution: dict[str, Any] | None) -> None:
        if not distribution:
            return
        total = Decimal("0")
        for band, pct in distribution.items():
            try:
                value = Decimal(str(pct))
            except InvalidOperation as exc:
                raise ValidationError(
                    f"The normalization percentage for {band} is not a number.",
                    details={"field": "normalization_distribution"},
                ) from exc
            if value < 0 or value > 100:
                raise ValidationError(
                    f"The normalization percentage for {band} must be between 0 and 100.",
                    details={"field": "normalization_distribution"},
                )
            total += value
        if total != Decimal("100"):
            raise ValidationError(
                f"Normalization percentages must total 100; they total {_fmt(total)}.",
                details={"field": "normalization_distribution", "total": _fmt(total)},
            )

    def _audit(self, actor: User, action: str, t: AppraisalTemplate) -> None:
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action=action,
            entity_type="appraisal_template",
            entity_id=t.id,
            details={"name": t.name},
        )

    # --- templates --------------------------------------------------------------

    def list_templates(self, company_id: uuid.UUID) -> list[AppraisalTemplateResponse]:
        counts = self.repo.cycle_counts(company_id)
        return [
            self._response(t, counts.get(t.id, 0)) for t in self.repo.list_templates(company_id)
        ]

    def get_template(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> AppraisalTemplateResponse:
        t = self._get_template(company_id, template_id)
        return self._response(t, self.repo.cycle_count(company_id, t.id))

    def _values(self, company_id: uuid.UUID) -> dict[str, Any]:
        return SettingsService(self.db).values(company_id)

    def _check_normalization_allowed(self, company_id: uuid.UUID, wanted: bool | None) -> None:
        """performance.normalization_on off: no template may switch normalization on."""
        if wanted and not self._values(company_id)["performance.normalization_on"]:
            raise ValidationError(
                "Normalization is switched off for this company (Settings, Performance).",
                details={"field": "includes_normalization"},
            )

    def create_template(
        self, company_id: uuid.UUID, data: AppraisalTemplateCreate, actor: User
    ) -> AppraisalTemplateResponse:
        self._check_rater_range(data.multi_rater_min, data.multi_rater_max)
        self._check_normalization(data.normalization_distribution)
        self._check_normalization_allowed(company_id, data.includes_normalization)
        t = AppraisalTemplate(
            company_id=company_id,
            name=data.name.strip(),
            **data.model_dump(exclude={"name"}),
        )
        self.repo.add(t)
        try:
            self.repo.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A template with this name already exists.") from exc
        self._audit(actor, "performance.template_created", t)
        self.db.commit()
        self.db.refresh(t)
        return self._response(t, 0)

    def update_template(
        self,
        company_id: uuid.UUID,
        template_id: uuid.UUID,
        data: AppraisalTemplateUpdate,
        actor: User,
    ) -> AppraisalTemplateResponse:
        t = self._get_template(company_id, template_id)
        changes = data.model_dump(exclude_unset=True)
        changed_structure = {
            k for k, v in changes.items() if k in STRUCTURE_FIELDS and getattr(t, k) != v
        }
        if changed_structure:
            self._assert_structure_editable(company_id, t)
        self._check_rater_range(
            changes.get("multi_rater_min", t.multi_rater_min),
            changes.get("multi_rater_max", t.multi_rater_max),
        )
        if "normalization_distribution" in changes:
            self._check_normalization(changes["normalization_distribution"])
        if changes.get("includes_normalization"):
            self._check_normalization_allowed(company_id, True)
        for field, val in changes.items():
            setattr(t, field, val.strip() if isinstance(val, str) else val)
        try:
            self.repo.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A template with this name already exists.") from exc
        self._audit(actor, "performance.template_updated", t)
        self.db.commit()
        self.db.refresh(t)
        return self._response(t, self.repo.cycle_count(company_id, t.id))

    def delete_template(
        self, company_id: uuid.UUID, template_id: uuid.UUID, actor: User
    ) -> dict[str, str]:
        t = self._get_template(company_id, template_id)
        if self.repo.cycle_count(company_id, t.id):
            raise ConflictError(
                "This template is used by a performance cycle and cannot be deleted."
            )
        self._audit(actor, "performance.template_deleted", t)
        self.repo.delete(t)
        self.db.commit()
        return {"status": "deleted"}

    def duplicate_template(
        self, company_id: uuid.UUID, template_id: uuid.UUID, actor: User
    ) -> AppraisalTemplateResponse:
        src = self._get_template(company_id, template_id)
        copied = {
            col.key: getattr(src, col.key)
            for col in AppraisalTemplate.__table__.columns
            if col.key not in {"id", "company_id", "name", "created_at", "updated_at", "deleted_at"}
        }
        dup = AppraisalTemplate(company_id=company_id, name=f"{src.name} (Copy)", **copied)
        self.repo.add(dup)
        try:
            self.repo.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A copy with this name already exists; rename it first.") from exc

        self._copy_children(AppraisalTemplateSection, src.id, dup.id)
        self._copy_children(AppraisalTemplateReviewerLevel, src.id, dup.id)
        self._copy_children(RatingBand, src.id, dup.id)
        self._copy_children(AppraisalTemplateWeight, src.id, dup.id)
        self._audit(actor, "performance.template_duplicated", dup)
        self.db.commit()
        self.db.refresh(dup)
        return self._response(dup, 0)

    def _copy_children(self, model: type[Child], src_id: uuid.UUID, dup_id: uuid.UUID) -> None:
        skip = {"id", "template_id", "created_at", "updated_at"}
        for row in self.repo.list_children(model, src_id):
            values = {
                col.key: getattr(row, col.key)
                for col in model.__table__.columns
                if col.key not in skip
            }
            self.repo.add(model(**{**values, "template_id": dup_id}))

    # --- sections (steps 2-4) ---------------------------------------------------

    def get_sections(self, company_id: uuid.UUID, template_id: uuid.UUID) -> list[SectionItemOut]:
        self._get_template(company_id, template_id)
        rows = self.repo.list_children(
            AppraisalTemplateSection, template_id, AppraisalTemplateSection.display_order.asc()
        )
        return [SectionItemOut.model_validate(r) for r in rows]

    def replace_sections(
        self,
        company_id: uuid.UUID,
        template_id: uuid.UUID,
        items: list[SectionItemIn],
        actor: User,
    ) -> list[SectionItemOut]:
        t = self._get_template(company_id, template_id)
        self._assert_structure_editable(company_id, t)
        seen: set[tuple[str, str]] = set()
        for item in items:
            key = (item.review_type, item.method)
            if key in seen:
                raise ValidationError(
                    f"Duplicate section for {item.review_type} / {item.method}.",
                    details={"field": "sections"},
                )
            seen.add(key)
        self.repo.delete_children(AppraisalTemplateSection, template_id)
        created = [
            AppraisalTemplateSection(
                company_id=company_id, template_id=template_id, **item.model_dump()
            )
            for item in items
        ]
        for row in created:
            self.repo.add(row)
        self._audit(actor, "performance.template_sections_changed", t)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [SectionItemOut.model_validate(r) for r in created]

    # --- reviewer levels (step 4) -----------------------------------------------

    def get_reviewer_levels(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> list[ReviewerLevelOut]:
        self._get_template(company_id, template_id)
        rows = self.repo.list_children(
            AppraisalTemplateReviewerLevel,
            template_id,
            AppraisalTemplateReviewerLevel.level_order.asc(),
        )
        return [ReviewerLevelOut.model_validate(r) for r in rows]

    def replace_reviewer_levels(
        self,
        company_id: uuid.UUID,
        template_id: uuid.UUID,
        items: list[ReviewerLevelIn],
        actor: User,
    ) -> list[ReviewerLevelOut]:
        t = self._get_template(company_id, template_id)
        self._assert_structure_editable(company_id, t)
        orders = [i.level_order for i in items]
        if len(orders) != len(set(orders)):
            raise ValidationError(
                "Each reviewer level needs its own order.", details={"field": "reviewer_levels"}
            )
        most = int(self._values(company_id)["performance.reviewer_levels_max"])
        if len(items) > most:
            raise ValidationError(
                f"At most {most} reviewer levels (company setting).",
                details={"field": "reviewer_levels"},
            )
        self.repo.delete_children(AppraisalTemplateReviewerLevel, template_id)
        created = [
            AppraisalTemplateReviewerLevel(
                company_id=company_id, template_id=template_id, **item.model_dump()
            )
            for item in sorted(items, key=lambda x: x.level_order)
        ]
        for row in created:
            self.repo.add(row)
        self._audit(actor, "performance.template_reviewers_changed", t)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [ReviewerLevelOut.model_validate(r) for r in created]

    # --- rating bands (step 5) --------------------------------------------------

    def get_rating_bands(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> list[RatingBandOut]:
        self._get_template(company_id, template_id)
        rows = self.repo.list_children(RatingBand, template_id, RatingBand.display_order.asc())
        return [RatingBandOut.model_validate(r) for r in rows]

    @staticmethod
    def _check_bands(items: list[RatingBandIn], decimal_places: int | None) -> None:
        step = _band_step(decimal_places)
        ordered = sorted(items, key=lambda b: b.min_score)
        names = [b.name.strip().lower() for b in items]
        if len(names) != len(set(names)):
            raise ValidationError(
                "Each rating band needs its own name.", details={"field": "rating_bands"}
            )
        for i, b in enumerate(ordered):
            if b.min_score > b.max_score:
                raise ValidationError(
                    f'Rating band "{b.name}" starts above where it ends.',
                    details={"field": "rating_bands", "band": b.name},
                )
            if i == 0:
                continue
            prev = ordered[i - 1]
            if b.min_score <= prev.max_score:
                raise ValidationError(
                    f'Rating bands "{prev.name}" and "{b.name}" overlap.',
                    details={"field": "rating_bands", "bands": [prev.name, b.name]},
                )
            if b.min_score - prev.max_score > step:
                raise ValidationError(
                    f'Rating bands "{prev.name}" and "{b.name}" leave a gap between '
                    f"{_fmt(prev.max_score)} and {_fmt(b.min_score)}.",
                    details={"field": "rating_bands", "bands": [prev.name, b.name]},
                )

    def replace_rating_bands(
        self,
        company_id: uuid.UUID,
        template_id: uuid.UUID,
        items: list[RatingBandIn],
        actor: User,
    ) -> list[RatingBandOut]:
        t = self._get_template(company_id, template_id)
        self._assert_structure_editable(company_id, t)
        self._check_bands(items, t.rating_decimal_places)
        self.repo.delete_children(RatingBand, template_id)
        created = [
            RatingBand(company_id=company_id, template_id=template_id, **item.model_dump())
            for item in items
        ]
        for row in created:
            self.repo.add(row)
        self._audit(actor, "performance.template_bands_changed", t)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [RatingBandOut.model_validate(r) for r in created]

    # --- module weights (step 5) ------------------------------------------------

    def get_weights(self, company_id: uuid.UUID, template_id: uuid.UUID) -> list[TemplateWeightOut]:
        self._get_template(company_id, template_id)
        rows = self.repo.list_children(AppraisalTemplateWeight, template_id)
        return [TemplateWeightOut.model_validate(r) for r in rows]

    def replace_weights(
        self,
        company_id: uuid.UUID,
        template_id: uuid.UUID,
        items: list[TemplateWeightIn],
        actor: User,
    ) -> list[TemplateWeightOut]:
        t = self._get_template(company_id, template_id)
        self._assert_structure_editable(company_id, t)
        methods = [w.method for w in items]
        if len(methods) != len(set(methods)):
            raise ValidationError(
                "Each module can have only one weight.", details={"field": "weights"}
            )
        # Package 25, phase 2: performance.weights_must_total_100 decides the rule.
        if items and self._values(company_id)["performance.weights_must_total_100"]:
            total = sum((w.weight for w in items), Decimal("0"))
            if total != Decimal("100"):
                raise ValidationError(
                    f"Module weights must total 100; they total {_fmt(total)}.",
                    details={"field": "weights", "total": _fmt(total)},
                )
        self.repo.delete_children(AppraisalTemplateWeight, template_id)
        created = [
            AppraisalTemplateWeight(
                company_id=company_id, template_id=template_id, **item.model_dump()
            )
            for item in items
        ]
        for row in created:
            self.repo.add(row)
        self._audit(actor, "performance.template_weights_changed", t)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return [TemplateWeightOut.model_validate(r) for r in created]

    # --- multi-rater types ------------------------------------------------------

    def list_multi_rater_types(self, company_id: uuid.UUID) -> list[MultiRaterTypeOut]:
        rows = self.repo.list_multi_rater_types(company_id)
        if not rows:
            for idx, name in enumerate(_DEFAULT_RATER_TYPES):
                self.repo.add(
                    MultiRaterType(
                        company_id=company_id,
                        name=name,
                        disable_decline_rating=False,
                        display_order=idx,
                    )
                )
            self.db.commit()
            rows = self.repo.list_multi_rater_types(company_id)
        return [MultiRaterTypeOut.model_validate(r) for r in rows]

    def create_multi_rater_type(
        self, company_id: uuid.UUID, data: MultiRaterTypeIn
    ) -> MultiRaterTypeOut:
        row = MultiRaterType(
            company_id=company_id, **{**data.model_dump(), "name": data.name.strip()}
        )
        self.repo.add(row)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A multi-rater type with this name already exists.") from exc
        self.db.refresh(row)
        return MultiRaterTypeOut.model_validate(row)

    def update_multi_rater_type(
        self, company_id: uuid.UUID, type_id: uuid.UUID, data: MultiRaterTypeIn
    ) -> MultiRaterTypeOut:
        row = self.repo.get_multi_rater_type(company_id, type_id)
        if row is None:
            raise NotFoundError("Multi-rater type not found.")
        row.name = data.name.strip()
        row.disable_decline_rating = data.disable_decline_rating
        row.display_order = data.display_order
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A multi-rater type with this name already exists.") from exc
        self.db.refresh(row)
        return MultiRaterTypeOut.model_validate(row)

    def delete_multi_rater_type(self, company_id: uuid.UUID, type_id: uuid.UUID) -> dict[str, str]:
        row = self.repo.get_multi_rater_type(company_id, type_id)
        if row is None:
            raise NotFoundError("Multi-rater type not found.")
        self.repo.delete(row)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("This multi-rater type is in use and cannot be deleted.") from exc
        return {"status": "deleted"}

    # --- raters -----------------------------------------------------------------

    def _employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee:
        emp = self.repo.get_employee(company_id, employee_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    def _may_manage_raters_for(self, actor: User, employee: Employee) -> bool:
        """The employee themselves, anyone in their reporting chain, or HR level.
        Everyone else gets the same 404 as a missing record (Rule 9)."""
        own = self.repo.employee_for_user(actor.company_id, actor.id)
        if own is not None and own.id == employee.id:
            return True
        try:
            return can_approve_for(self.db, actor, employee)
        except ForbiddenError:
            return False

    def _assert_may_manage(self, actor: User, employee: Employee) -> None:
        if not self._may_manage_raters_for(actor, employee):
            raise NotFoundError("Employee not found.")

    def list_raters(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> list[ReviewRaterOut]:
        self._assert_may_manage(actor, self._employee(company_id, employee_id))
        out = []
        for r in self.repo.list_raters(company_id, cycle_id, employee_id):
            row = ReviewRaterOut.model_validate(r)
            rater = self.repo.get_employee(company_id, r.rater_id)
            if rater is not None:
                row.rater_name = f"{rater.first_name} {rater.last_name or ''}".strip()
            out.append(row)
        return out

    def add_rater(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, data: ReviewRaterAdd, actor: User
    ) -> ReviewRaterOut:
        if data.employee_id == data.rater_id:
            raise ValidationError(
                "An employee cannot be their own multi-rater.", details={"field": "rater_id"}
            )
        cycle = self.repo.get_cycle(company_id, cycle_id)
        if cycle is None:
            raise NotFoundError("Cycle not found.")
        employee = self._employee(company_id, data.employee_id)
        self._assert_may_manage(actor, employee)
        self._employee(company_id, data.rater_id)
        if self.repo.get_multi_rater_type(company_id, data.rater_type_id) is None:
            raise NotFoundError("Multi-rater type not found.")

        own = self.repo.employee_for_user(company_id, actor.id)
        is_self = own is not None and own.id == employee.id
        if is_self:
            selected_by = "employee"
        elif actor.role in (UserRole.hr_admin, UserRole.owner):
            selected_by = "admin"
        else:
            selected_by = "manager"

        if cycle.config is not None:
            # Package 10: a wizard cycle reads its own copy, never the template (B1).
            mr = cycle.config.get("multi_rater", {})
            if mr.get("selected_by") == "manager_only" and is_self:
                raise ForbiddenError(
                    "Only the reporting manager can choose multi-raters for this cycle."
                )
            rater = self._employee(company_id, data.rater_id)
            # D2: reach bounds both modes, in the backend.
            if mr.get("mode") == "peer" and (rater.level is None or rater.level != employee.level):
                raise ValidationError(
                    "Peer to peer: the rater must be at the same level as the employee.",
                    details={"field": "rater_id"},
                )
            if mr.get("reach") == "department" and rater.department_id != employee.department_id:
                raise ValidationError(
                    "Raters must be in the employee's department for this cycle.",
                    details={"field": "rater_id"},
                )
            existing = len(self.repo.list_raters(company_id, cycle_id, data.employee_id))
            if existing >= int(mr.get("max", 0)):
                raise ValidationError(
                    f"No more than {mr.get('max', 0)} multi-rater(s) can be chosen.",
                    details={"field": "rater_id"},
                )
        elif cycle.template_id is not None:
            t = self._get_template(company_id, cycle.template_id)
            if t.multi_rater_selected_by == "manager_only" and is_self:
                raise ForbiddenError(
                    "Only the reporting manager can choose multi-raters for this template."
                )
            existing = len(self.repo.list_raters(company_id, cycle_id, data.employee_id))
            if existing >= t.multi_rater_max:
                raise ValidationError(
                    f"No more than {t.multi_rater_max} multi-rater(s) can be chosen.",
                    details={"field": "rater_id"},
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
        self.repo.add(row)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("This rater is already chosen for this employee.") from exc
        self.db.refresh(row)
        return ReviewRaterOut.model_validate(row)

    def remove_rater(
        self, company_id: uuid.UUID, rater_assignment_id: uuid.UUID, actor: User
    ) -> dict[str, str]:
        row = self.repo.get_rater(company_id, rater_assignment_id)
        if row is None:
            raise NotFoundError("Rater assignment not found.")
        employee = self.repo.get_employee(company_id, row.employee_id)
        if employee is None or not self._may_manage_raters_for(actor, employee):
            raise NotFoundError("Rater assignment not found.")
        self.repo.delete(row)
        self.db.commit()
        return {"status": "deleted"}

    def decline_rater(
        self,
        company_id: uuid.UUID,
        rater_assignment_id: uuid.UUID,
        data: ReviewRaterDecline,
        actor: User,
    ) -> ReviewRaterOut:
        row = self.repo.get_rater(company_id, rater_assignment_id)
        own = self.repo.employee_for_user(company_id, actor.id)
        # Only the chosen rater can decline their own assignment.
        if row is None or own is None or row.rater_id != own.id:
            raise NotFoundError("Rater assignment not found.")
        rtype = self.repo.get_multi_rater_type(company_id, row.rater_type_id)
        if rtype is not None and rtype.disable_decline_rating:
            raise ValidationError(
                "Declining is turned off for this rater type.", details={"field": "reason"}
            )
        row.status = "declined"
        row.declined_reason = data.reason.strip()
        self.db.commit()
        self.db.refresh(row)
        return ReviewRaterOut.model_validate(row)

    # --- my appraisal -----------------------------------------------------------

    def my_appraisal(self, company_id: uuid.UUID, user: User) -> MyAppraisalResponse:
        emp = self.repo.employee_for_user(company_id, user.id)
        if emp is None:
            return MyAppraisalResponse()
        cycle = self.repo.latest_cycle(company_id)
        if cycle is None:
            return MyAppraisalResponse()

        if cycle.template_id is None:
            # A cycle without a template behaves exactly as before templates existed.
            return MyAppraisalResponse(
                cycle_id=cycle.id,
                cycle_name=cycle.name,
                self_review_deadline=cycle.self_review_deadline,
                manager_review_deadline=cycle.manager_review_deadline,
                includes_self_review=True,
                includes_multi_rater=False,
                includes_manager_review=True,
            )

        t = self._get_template(company_id, cycle.template_id)
        sections = [
            s for s in self.get_sections(company_id, t.id) if s.review_type == "self" and s.enabled
        ]
        raters = (
            self.list_raters(company_id, cycle.id, emp.id, user)
            if t.multi_rater_can_view_self_appraisal
            else None
        )
        return MyAppraisalResponse(
            cycle_id=cycle.id,
            cycle_name=cycle.name,
            self_review_deadline=cycle.self_review_deadline,
            manager_review_deadline=cycle.manager_review_deadline,
            includes_self_review=t.includes_self_review,
            includes_multi_rater=t.includes_multi_rater,
            includes_manager_review=t.includes_manager_review,
            sections=sections,
            multi_raters=raters,
            show_rating_guideline=t.show_rating_guideline,
            rating_guideline=(
                self.get_rating_bands(company_id, t.id) if t.show_rating_guideline else None
            ),
        )

    # --- scoring (step 5) -------------------------------------------------------

    def calculate_score(
        self,
        company_id: uuid.UUID,
        template_id: uuid.UUID,
        scores_by_method: dict[str, Decimal],
        audience: ScoreAudience = "administrator",
    ) -> ScoreCalculateResponse:
        t = self._get_template(company_id, template_id)
        unknown = sorted(set(scores_by_method) - set(EVALUATION_METHODS))
        if unknown:
            raise ValidationError(
                f"Unknown evaluation method: {', '.join(unknown)}.",
                details={"field": "scores_by_method"},
            )
        scores = {m: Decimal(v) for m, v in scores_by_method.items()}

        if t.weights_enabled:
            weights = {w.method: w.weight for w in self.get_weights(company_id, template_id)}
            if t.include_empty_modules:
                # A module with no data counts as zero at its full weight.
                raw = sum(
                    (scores.get(m, Decimal("0")) * w / Decimal("100") for m, w in weights.items()),
                    Decimal("0"),
                )
            else:
                # Modules with no data drop out; the rest share the weight.
                present = {m: w for m, w in weights.items() if m in scores}
                total_w = sum(present.values(), Decimal("0"))
                raw = (
                    sum((scores[m] * w for m, w in present.items()), Decimal("0")) / total_w
                    if total_w
                    else Decimal("0")
                )
        else:
            methods = set(scores)
            if t.include_empty_modules:
                methods |= {
                    s.method for s in self.get_sections(company_id, template_id) if s.enabled
                }
            raw = (
                sum((scores.get(m, Decimal("0")) for m in methods), Decimal("0"))
                / Decimal(len(methods))
                if methods
                else Decimal("0")
            )

        places = 0 if t.round_off_score else _places(t.rating_decimal_places)
        final_score = raw.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)

        flag = _HIDE_FLAG.get(audience)
        if flag is not None and getattr(t, flag):
            return ScoreCalculateResponse(final_score=None, band_name=None, score_hidden=True)

        bands = self.get_rating_bands(company_id, template_id)
        band_name = next(
            (b.name for b in bands if b.min_score <= final_score <= b.max_score),
            None,
        )
        return ScoreCalculateResponse(final_score=final_score, band_name=band_name)

    # --- publish (step 7) -------------------------------------------------------

    def publish_cycle(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> dict[str, str]:
        cycle: PerformanceCycle | None = self.repo.get_cycle(company_id, cycle_id)
        if cycle is None:
            raise NotFoundError("Cycle not found.")
        mode = "manual"
        if cycle.template_id is not None:
            mode = self._get_template(company_id, cycle.template_id).publish_mode
        return {"cycle_id": str(cycle.id), "status": "published", "publish_mode": mode}
