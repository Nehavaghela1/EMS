"""Business rules for running an appraisal cycle (package 10, PERFORMANCE_SPEC 38-57).

No SQL (CycleRunRepository), no HTTP. Raises AppError subclasses only and owns every
commit (Spec 6.6, 6.7).

The rules that matter most here:

* B1: a cycle stores its resolved configuration (``cycle.config``); nothing here ever
  reads the template after the copy is taken.
* B3: reviewer levels resolve to named people at Start and are never re-resolved.
* D6: after Submit only the dates, publish settings, rating lock, roster, guideline
  document, name and description change.
* D3: an anonymous form never shows its author to anyone (the schema drops the field).
* Rule 13: every score, band, count and money figure shown is computed here.
"""

import uuid
from collections import Counter
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.core.timezone import company_timezone, local_date
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.identity.service import SettingsService
from app.modules.payroll.schemas import SalaryAssignRequest
from app.modules.payroll.service import EmployeeSalaryService
from app.modules.performance.cycle_repository import CycleRunRepository
from app.modules.performance.cycle_schemas import (
    CycleCreate,
    CycleListItem,
    CycleOut,
    CycleUpdate,
    FormOut,
    FormReturn,
    FormSave,
    FormSubmit,
    FormView,
    HikeBudgetOut,
    HikeBudgetStatus,
    HikeRow,
    ItemOut,
    MonitorOut,
    NormalizationRow,
    NormalizeIn,
    OverdueRow,
    QueueRow,
    ReviewerRow,
    RosterRow,
    SectionOut,
    StepOut,
    TeamDashboardOut,
    TeamStripRow,
)
from app.modules.performance.models import (
    AppraisalForm,
    AppraisalFormEntry,
    AppraisalTemplate,
    CycleHike,
    CycleMember,
    CycleReviewer,
    CycleStatus,
    MultiRaterType,
    PerformanceCycle,
    ReviewRater,
)
from app.modules.performance.template_service import DEFAULT_RATER_TYPES
from app.modules.platform.service import AuditService

METHODS = ("kra", "goals", "competency", "review_questions")
METHOD_TITLES = {
    "kra": "KRAs",
    "goals": "Goals",
    "competency": "Competencies",
    "review_questions": "Review questions",
}
REVIEW_TYPES = ("self", "multi_rater", "manager")
SUB_PERIODS = (
    "self",
    "multi_rater_selection",
    "multi_rater_feedback",
    "manager",
    "normalization",
    "hike",
    "publish",
)
PERIOD_TITLES = {
    "process": "Process period",
    "self": "Self appraisal period",
    "multi_rater_selection": "Multi-rater selection period",
    "multi_rater_feedback": "Multi-rater feedback period",
    "manager": "Manager review period",
    "normalization": "Normalization period",
    "hike": "Salary hike period",
    "publish": "Publish period",
}
#: D6: the only fields a submitted cycle still accepts.
EDITABLE_AFTER_SUBMIT = frozenset(
    {
        "name",
        "note",
        "start_date",
        "end_date",
        "guideline_document_url",
        "periods",
        "hike_push_at",
        "rating_lock",
        "anonymity_allowed",
    }
)
#: Inside ``config``, only the publish block stays editable after Submit.
CONFIG_EDITABLE_AFTER_SUBMIT = frozenset({"publish"})
CRITERIA_FIELDS = frozenset(
    {"hire_date", "employment_type_id", "designation_id", "location_id", "department_id", "role"}
)
PAISA = Decimal("0.01")
HUNDRED = Decimal("100")
ZERO = Decimal("0")


# --- pure calculations (mutation-tested) --------------------------------------------


def money(value: Decimal) -> Decimal:
    return value.quantize(PAISA, rounding=ROUND_HALF_UP)


def hike_amount(ctc: Decimal, percent: Decimal) -> Decimal:
    """The hike on one salary, half-up to the paisa."""
    return money(ctc * percent / HUNDRED)


def hike_budget(ctcs: Iterable[Decimal], percent: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """Total salary, total hike and total after, each rounded per person then summed,
    so the budget equals the sum of the hikes people will actually get."""
    total = ZERO
    hike = ZERO
    for ctc in ctcs:
        total += money(ctc)
        hike += hike_amount(ctc, percent)
    return money(total), money(hike), money(total + hike)


def hike_overspend(
    rows: Iterable[tuple[Decimal, Decimal]], percent: Decimal | None
) -> tuple[Decimal | None, Decimal, Decimal]:
    """Package 25 (finding 12): budget, allocated and amount over the budget for hike rows
    given as (current salary, new salary). The budget is the cycle's default percentage on
    each current salary, rounded per person like ``hike_budget``. With no default set
    there is no budget and nothing is over it."""
    budget = ZERO
    allocated = ZERO
    for current, new in rows:
        allocated += money(new) - money(current)
        if percent is not None:
            budget += hike_amount(current, percent)
    allocated = money(allocated)
    if percent is None:
        return None, allocated, money(ZERO)
    budget = money(budget)
    return budget, allocated, money(max(allocated - budget, ZERO))


def method_average(ratings: Iterable[Decimal | None]) -> Decimal | None:
    """The mean of the given ratings; None and N/A (passed as None) are left out.
    None when nothing was rated, so the module counts as having no data."""
    values = [r for r in ratings if r is not None]
    if not values:
        return None
    return sum(values, ZERO) / Decimal(len(values))


def final_score(
    scores: dict[str, Decimal],
    weights: dict[str, Decimal] | None,
    enabled_methods: Iterable[str],
    include_empty: bool,
    places: int,
) -> Decimal:
    """The weighted (or plain) mean of module scores (PERFORMANCE_SPEC step 5).

    ``include_empty``: a module with no data counts as zero at its full weight; off, it
    drops out and the remaining modules share the weight."""
    if weights is not None:
        if include_empty:
            # Over the weights' own total: the same as / 100 when they total 100, and still
            # a mean when a company lets them total something else (package 25, phase 2).
            total = sum(weights.values(), ZERO)
            raw = (
                sum((scores.get(m, ZERO) * w for m, w in weights.items()), ZERO) / total
                if total
                else ZERO
            )
        else:
            present = {m: w for m, w in weights.items() if m in scores}
            total_w = sum(present.values(), ZERO)
            raw = (
                sum((scores[m] * w for m, w in present.items()), ZERO) / total_w
                if total_w
                else ZERO
            )
    else:
        methods = set(scores)
        if include_empty:
            methods |= set(enabled_methods)
        raw = (
            sum((scores.get(m, ZERO) for m in methods), ZERO) / Decimal(len(methods))
            if methods
            else ZERO
        )
    return raw.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def band_for(score: Decimal | None, bands: list[dict[str, Any]]) -> str | None:
    if score is None:
        return None
    for b in bands:
        if Decimal(str(b["min"])) <= score <= Decimal(str(b["max"])):
            return str(b["name"])
    return None


def normalization_targets(distribution: dict[str, Decimal], population: int) -> dict[str, int]:
    """Ideal head count per band: floor of each share, then the people left over go to
    the bands with the largest remainders (ties: the order given). Sums to population."""
    raw = {band: Decimal(population) * pct / HUNDRED for band, pct in distribution.items()}
    counts = {band: int(v) for band, v in raw.items()}
    left = population - sum(counts.values())
    order = sorted(raw, key=lambda b: (-(raw[b] - counts[b]), list(raw).index(b)))
    for band in order[: max(left, 0)]:
        counts[band] += 1
    return counts


def period_problems(periods: dict[str, Any]) -> list[str]:
    """Step 10's three rules, as plain sentences naming the period at fault."""
    problems: list[str] = []
    process = periods.get("process")
    if not process:
        return ["The process period is required."]
    p_start, p_end = _as_date(process["start"]), _as_date(process["end"])
    if p_start > p_end:
        problems.append("The process period ends before it starts.")
    for key in SUB_PERIODS:
        sub = periods.get(key)
        if not sub:
            continue
        s, e = _as_date(sub["start"]), _as_date(sub["end"])
        if s > e:
            problems.append(f"The {PERIOD_TITLES[key].lower()} ends before it starts.")
        elif s < p_start or e > p_end:
            problems.append(
                f"The {PERIOD_TITLES[key].lower()} ({s.isoformat()} to {e.isoformat()}) "
                f"is outside the process period ({p_start.isoformat()} to {p_end.isoformat()})."
            )
    return problems


def _as_date(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _name(emp: Employee | None) -> str:
    if emp is None:
        return "Unknown"
    return f"{emp.first_name} {emp.last_name or ''}".strip()


# --- the configuration snapshot (B1) -------------------------------------------------


def snapshot_from_template(
    t: AppraisalTemplate,
    sections: list[Any],
    levels: list[Any],
    weights: list[Any],
    bands: list[Any],
) -> dict[str, Any]:
    """Every setting the cycle needs, copied out of the template. Plain JSON: dates,
    Decimals and ids are written as strings so the copy never points back."""
    band_rows = [{"name": b.name, "min": str(b.min_score), "max": str(b.max_score)} for b in bands]
    scale_max = max((Decimal(b["max"]) for b in band_rows), default=Decimal("5"))
    return {
        "template_name": t.name,
        "modules": {
            "self": bool(t.includes_self_review),
            "multi_rater": bool(t.includes_multi_rater),
            "manager": bool(t.includes_manager_review),
            "normalization": bool(t.includes_normalization),
            "hike": False,
        },
        "sections": [
            {
                "review_type": s.review_type,
                "method": s.method,
                "enabled": bool(s.enabled),
                "has_ratings": bool(s.has_ratings),
                "has_comments": bool(s.has_comments),
                "ratings_mandatory": bool(s.ratings_mandatory),
                "comments_mandatory": bool(s.comments_mandatory),
                "display_order": int(s.display_order),
            }
            for s in sections
        ],
        "weights_enabled": bool(t.weights_enabled),
        "weights": {w.method: str(w.weight) for w in weights},
        "rating": {
            "type": t.rating_type or "stars",
            "decimal_places": int(t.rating_decimal_places or 0),
            "allow_na": bool(t.rating_allow_na),
            "round_off": bool(t.round_off_score),
            "scale_max": str(scale_max),
            "bands": band_rows,
        },
        "include_empty_modules": bool(t.include_empty_modules),
        "reviewer_levels": [
            {
                "level_order": int(lv.level_order),
                "source": lv.source,
                "depth": int(lv.depth),
                "requires_approval": bool(lv.requires_approval),
            }
            for lv in levels
        ]
        or [{"level_order": 1, "source": "reporting_to", "depth": 1, "requires_approval": False}],
        "multi_rater": {
            "selected_by": t.multi_rater_selected_by,
            "min": int(t.multi_rater_min),
            "max": int(t.multi_rater_max),
            "can_view_self_appraisal": bool(t.multi_rater_can_view_self_appraisal),
            "mode": "360",
            "reach": "organization",
            "add_reportees": bool(t.multi_rater_add_reportees_default),
        },
        "normalization_distribution": dict(t.normalization_distribution or {}),
        "publish": {"mode": t.publish_mode, "outcomes": dict(t.publish_outcomes or {})},
        "hide_score": {
            "appraisee": bool(t.hide_score_from_appraisee),
            "multi_rater": bool(t.hide_score_from_multi_raters),
            "reviewer": bool(t.hide_score_from_reviewers),
        },
        "min_comment_length": 0,
        "hide_self_until_published": False,
    }


def scratch_config() -> dict[str, Any]:
    """A cycle built from scratch starts from the same shape with product defaults."""
    sections = [
        {
            "review_type": rt,
            "method": m,
            "enabled": m != "kra",
            "has_ratings": m != "review_questions",
            "has_comments": True,
            "ratings_mandatory": False,
            "comments_mandatory": False,
            "display_order": i,
        }
        for rt in REVIEW_TYPES
        for i, m in enumerate(METHODS)
    ]
    return {
        "template_name": None,
        "modules": {
            "self": True,
            "multi_rater": False,
            "manager": True,
            "normalization": False,
            "hike": False,
        },
        "sections": sections,
        "weights_enabled": False,
        "weights": {},
        "rating": {
            "type": "stars",
            "decimal_places": 0,
            "allow_na": False,
            "round_off": False,
            "scale_max": "5",
            "bands": [],
        },
        "include_empty_modules": True,
        "reviewer_levels": [
            {"level_order": 1, "source": "reporting_to", "depth": 1, "requires_approval": False}
        ],
        "multi_rater": {
            "selected_by": "employee_or_manager",
            "min": 0,
            "max": 5,
            "can_view_self_appraisal": False,
            "mode": "360",
            "reach": "organization",
        },
        "normalization_distribution": {},
        "publish": {"mode": "manual", "outcomes": {}},
        "hide_score": {"appraisee": False, "multi_rater": False, "reviewer": False},
        "min_comment_length": 0,
        "hide_self_until_published": False,
    }


def hike_only_config() -> dict[str, Any]:
    cfg = scratch_config()
    cfg["modules"] = {
        "self": False,
        "multi_rater": False,
        "manager": False,
        "normalization": False,
        "hike": True,
    }
    return cfg


class CycleRunService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = CycleRunRepository(db)
        self.audit = AuditService(db)

    # --- helpers ---------------------------------------------------------------------

    def _cycle(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> PerformanceCycle:
        cycle = self.repo.get_cycle(company_id, cycle_id)
        if cycle is None:
            raise NotFoundError("Appraisal cycle not found.")
        return cycle

    def _cycle_for_update(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> PerformanceCycle:
        cycle = self.repo.get_cycle_for_update(company_id, cycle_id)
        if cycle is None:
            raise NotFoundError("Appraisal cycle not found.")
        return cycle

    @staticmethod
    def _state(cycle: PerformanceCycle) -> str:
        if cycle.status == CycleStatus.closed:
            return "closed"
        if cycle.published_at is not None:
            return "published"
        if cycle.started_at is not None:
            return "running"
        if cycle.submitted_at is not None:
            return "submitted"
        return "draft"

    def _audit(
        self, actor: User | None, action: str, cycle: PerformanceCycle, **details: Any
    ) -> None:
        self.audit.record(
            company_id=cycle.company_id,
            actor=actor,
            action=action,
            entity_type="performance_cycle",
            entity_id=cycle.id,
            details={"cycle_name": cycle.name, **details},
        )

    @staticmethod
    def _period(cycle: PerformanceCycle, key: str) -> tuple[date, date] | None:
        """A sub-period, or the process period when it is blank (step 10, rule 2)."""
        p = (cycle.periods or {}).get(key) or (cycle.periods or {}).get("process")
        if not p:
            return None
        return _as_date(p["start"]), _as_date(p["end"])

    def _deadline(self, cycle: PerformanceCycle, key: str) -> date | None:
        p = self._period(cycle, key)
        return p[1] if p else None

    def _locked_reason(self, cycle: PerformanceCycle, key: str) -> str | None:
        """Step 10, rule 3: outside its period an activity is locked."""
        p = self._period(cycle, key)
        if p is None:
            return None
        today = utcnow().date()
        if today < p[0]:
            return f"The {PERIOD_TITLES[key].lower()} opens on {p[0].isoformat()}."
        if today > p[1]:
            return (
                f"The {PERIOD_TITLES[key].lower()} ended on {p[1].isoformat()}. "
                "Request an extension to continue."
            )
        return None

    # --- steps (A1) --------------------------------------------------------------------

    def _steps(self, cycle: PerformanceCycle) -> list[StepOut]:
        cfg = cycle.config or {}
        modules = cfg.get("modules", {})
        steps: list[StepOut] = []

        def add(key: str, title: str, problem: str | None) -> None:
            steps.append(
                StepOut(
                    key=key,
                    number=len(steps) + 1,
                    title=title,
                    completed=problem is None,
                    reason=problem,
                )
            )

        add(
            "basic",
            "Basic details",
            None
            if cycle.name and cycle.start_date <= cycle.end_date
            else "Give the cycle a name and a period that ends after it starts.",
        )
        add(
            "applicability",
            "Applicability",
            "Choose the salary currency: salary hike is on."
            if modules.get("hike") and not cycle.salary_currency
            else None,
        )
        if cycle.kind == "appraisal":
            # Package 25, phase 2: the company's performance settings bound every cycle.
            values = SettingsService(self.db).values(cycle.company_id)
            add("self", "Self appraisal", self._section_problem(cfg, "self"))
            add("multi_rater", "Multi-rater review", self._multi_rater_problem(cfg))
            add(
                "manager",
                "Manager's review",
                self._manager_problem(cfg, int(values["performance.reviewer_levels_max"])),
            )
            add(
                "ratings",
                "Ratings",
                self._ratings_problem(cfg, bool(values["performance.weights_must_total_100"])),
            )
            if modules.get("normalization"):
                add(
                    "normalization",
                    "Normalization",
                    "Normalization is switched off for this company (Settings, Performance)."
                    if not values["performance.normalization_on"]
                    else self._normalization_problem(cfg),
                )
        if modules.get("hike"):
            add(
                "hike",
                "Salary hike",
                None
                if cycle.default_hike_percent is not None and cycle.salary_currency
                else "Enter the default hike percentage and the salary currency.",
            )
        if cycle.kind == "appraisal":
            add(
                "publish",
                "Publish settings",
                None
                if cfg.get("publish")
                and not (
                    cfg["publish"].get("mode") == "automatic"
                    and not (cycle.periods or {}).get("publish")
                )
                else (
                    "Automatic publishing needs a publish period."
                    if cfg.get("publish")
                    else "Choose how to publish."
                ),
            )
        problems = period_problems(cycle.periods or {})
        if not problems and modules.get("hike") and cycle.hike_push_at is None:
            problems = ["Choose the hike push date and time."]
        add("periods", "Period configuration", problems[0] if problems else None)
        return steps

    @staticmethod
    def _section_problem(cfg: dict[str, Any], review_type: str) -> str | None:
        if not cfg.get("modules", {}).get(review_type):
            return None
        enabled = [
            s for s in cfg.get("sections", []) if s["review_type"] == review_type and s["enabled"]
        ]
        if not enabled:
            return "Enable at least one module for this review."
        return None

    def _multi_rater_problem(self, cfg: dict[str, Any]) -> str | None:
        if not cfg.get("modules", {}).get("multi_rater"):
            return None
        mr = cfg.get("multi_rater", {})
        if int(mr.get("min", 0)) > int(mr.get("max", 0)):
            return "The minimum number of raters is above the maximum."
        return self._section_problem(cfg, "multi_rater")

    def _manager_problem(self, cfg: dict[str, Any], most_levels: int) -> str | None:
        if not cfg.get("modules", {}).get("manager"):
            return None
        if not cfg.get("reviewer_levels"):
            return "Add at least one reviewer level."
        if len(cfg["reviewer_levels"]) > most_levels:
            return f"At most {most_levels} reviewer levels (company setting)."
        return self._section_problem(cfg, "manager")

    @staticmethod
    def _ratings_problem(cfg: dict[str, Any], must_total_100: bool = True) -> str | None:
        rating = cfg.get("rating", {})
        bands = rating.get("bands", [])
        if not bands:
            return "Add at least one rating band."
        if cfg.get("weights_enabled") and must_total_100:
            total = sum((Decimal(str(v)) for v in cfg.get("weights", {}).values()), ZERO)
            if total != HUNDRED:
                return f"Module weightages total {total}; they must total 100."
        return None

    @staticmethod
    def _normalization_problem(cfg: dict[str, Any]) -> str | None:
        dist = cfg.get("normalization_distribution") or {}
        total = sum((Decimal(str(v)) for v in dist.values()), ZERO)
        if not dist or total != HUNDRED:
            return "The normalization distribution must total 100%."
        band_names = {b["name"] for b in cfg.get("rating", {}).get("bands", [])}
        unknown = sorted(set(dist) - band_names)
        if unknown:
            return f"Unknown band in the distribution: {', '.join(unknown)}."
        return None

    def _progress(self, cycle: PerformanceCycle) -> tuple[int, dict[str, int]]:
        members = [m for m in self.repo.members(cycle.company_id, cycle.id) if not m.excluded]
        ids = {m.employee_id for m in members}
        forms = [f for f in self.repo.forms(cycle.company_id, cycle.id) if f.employee_id in ids]
        done = ("submitted", "pending_approval", "approved")
        self_done = sum(1 for f in forms if f.form_type == "self" and f.status in done)
        mr_done = sum(1 for f in forms if f.form_type == "multi_rater" and f.status in done)
        mgr_done = len(
            {f.employee_id for f in forms if f.form_type == "manager" and f.status == "approved"}
            | {m.employee_id for m in members if m.final_score is not None}
        )
        return len(members), {
            "self_submitted": self_done,
            "multi_rater_submitted": mr_done,
            "reviews_complete": mgr_done,
            "published": len(members) if cycle.published_at else 0,
        }

    def _out(self, cycle: PerformanceCycle) -> CycleOut:
        steps = self._steps(cycle)
        blocked = next((s for s in steps if not s.completed), None)
        if cycle.submitted_at is None:
            population = len(self._matching_employees(cycle))
            progress = {
                "self_submitted": 0,
                "multi_rater_submitted": 0,
                "reviews_complete": 0,
                "published": 0,
            }
        else:
            population, progress = self._progress(cycle)
        return CycleOut(
            id=cycle.id,
            name=cycle.name,
            kind=cycle.kind,
            source=cycle.source,
            template_id=cycle.template_id,
            start_date=cycle.start_date,
            end_date=cycle.end_date,
            note=cycle.note,
            guideline_document_url=cycle.guideline_document_url,
            applicability=list(cycle.applicability or []),
            salary_currency=cycle.salary_currency,
            default_hike_percent=cycle.default_hike_percent,
            periods=dict(cycle.periods or {}),
            hike_push_at=cycle.hike_push_at,
            hike_pushed_at=cycle.hike_pushed_at,
            anonymity_allowed=cycle.anonymity_allowed,
            rating_lock=cycle.rating_lock,
            config=dict(cycle.config or {}),
            state=self._state(cycle),  # type: ignore[arg-type]
            submitted_at=cycle.submitted_at,
            started_at=cycle.started_at,
            published_at=cycle.published_at,
            steps=steps,
            can_submit=blocked is None and cycle.submitted_at is None,
            submit_blocked_reason=(
                f"Step {blocked.number}, {blocked.title}: {blocked.reason}" if blocked else None
            ),
            population=population,
            progress=progress,
        )

    # --- cycles (A0-A2, A10) -----------------------------------------------------------

    def list_cycles(self, company_id: uuid.UUID) -> list[CycleListItem]:
        out = []
        for c in self.repo.list_cycles(company_id):
            o = self._out(c)
            out.append(
                CycleListItem(
                    id=c.id,
                    name=c.name,
                    kind=c.kind,
                    state=o.state,
                    start_date=c.start_date,
                    end_date=c.end_date,
                    population=o.population,
                    progress=o.progress,
                )
            )
        return out

    def get_cycle(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> CycleOut:
        return self._out(self._cycle(company_id, cycle_id))

    def create_cycle(self, company_id: uuid.UUID, data: CycleCreate, actor: User) -> CycleOut:
        if data.start_date > data.end_date:
            raise ValidationError(
                "The appraisal period ends before it starts.", details={"field": "end_date"}
            )
        if data.kind == "hike":
            if data.template_id is not None:
                raise ValidationError(
                    "A salary hike cycle does not use an appraisal template.",
                    details={"field": "template_id"},
                )
            config, source = hike_only_config(), "scratch"
            rating_lock = True
        elif data.template_id is not None:
            t = self.repo.get_template(company_id, data.template_id)
            if t is None:
                raise NotFoundError("Appraisal template not found.")
            config = snapshot_from_template(
                t,
                self.repo.template_sections(company_id, t.id),
                self.repo.template_levels(company_id, t.id),
                self.repo.template_weights(company_id, t.id),
                self.repo.template_bands(company_id, t.id),
            )
            source = "template"
            rating_lock = bool(t.restrict_editing_final_rating)
        else:
            config, source = scratch_config(), "scratch"
            rating_lock = True
        # Package 25 (finding 21): a template's "restrict editing the calculated final
        # rating" becomes the cycle's rating lock; a scratch cycle starts locked (D7).
        cycle = PerformanceCycle(
            company_id=company_id,
            name=data.name.strip(),
            start_date=data.start_date,
            end_date=data.end_date,
            status=CycleStatus.draft,
            template_id=data.template_id,
            kind=data.kind,
            source=source,
            note=data.note,
            config=config,
            periods={},
            applicability=[],
            rating_lock=rating_lock,
        )
        self.repo.add(cycle)
        self.repo.flush()
        self._audit(actor, "APPRAISAL_CYCLE_CREATED", cycle, kind=data.kind, source=source)
        self.db.commit()
        self.db.refresh(cycle)
        return self._out(cycle)

    def update_cycle(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, data: CycleUpdate, actor: User
    ) -> CycleOut:
        cycle = self._cycle_for_update(company_id, cycle_id)
        if cycle.status == CycleStatus.closed:
            raise ConflictError("This cycle is closed.")
        fields = data.model_dump(exclude_unset=True)
        if cycle.submitted_at is not None:
            frozen = sorted(set(fields) - EDITABLE_AFTER_SUBMIT - {"config"})
            cfg_frozen = sorted(set(fields.get("config") or {}) - CONFIG_EDITABLE_AFTER_SUBMIT)
            if frozen or cfg_frozen:
                names = ", ".join(frozen + cfg_frozen)
                raise ConflictError(
                    f"The cycle has been submitted; {names} can no longer be changed. "
                    "Only the dates, publish settings, rating lock, roster, guideline "
                    "document, name and description can."
                )
        if "name" in fields and fields["name"] is not None:
            cycle.name = fields["name"].strip()
        for key in ("note", "guideline_document_url", "salary_currency"):
            if key in fields:
                setattr(
                    cycle,
                    key,
                    fields[key].upper()
                    if key == "salary_currency" and fields[key]
                    else fields[key],
                )
        for key in ("start_date", "end_date"):
            if fields.get(key) is not None:
                setattr(cycle, key, fields[key])
        if cycle.start_date > cycle.end_date:
            raise ValidationError(
                "The appraisal period ends before it starts.", details={"field": "end_date"}
            )
        if "applicability" in fields:
            self._check_criteria(company_id, fields["applicability"] or [])
            cycle.applicability = fields["applicability"] or []
        if "default_hike_percent" in fields:
            cycle.default_hike_percent = fields["default_hike_percent"]
        if fields.get("anonymity_allowed") and not self._company_anonymity(company_id):
            raise ValidationError(
                "Anonymous feedback is turned off for this company.",
                details={"field": "anonymity_allowed"},
            )
        for key in ("anonymity_allowed", "rating_lock"):
            if fields.get(key) is not None:
                setattr(cycle, key, fields[key])
        if "periods" in fields:
            periods = {
                k: {"start": v["start"].isoformat(), "end": v["end"].isoformat()}
                for k, v in (fields["periods"] or {}).items()
                if v is not None
            }
            problems = period_problems(periods)
            if problems:
                raise ValidationError(problems[0], details={"field": "periods", "all": problems})
            cycle.periods = periods
        if "hike_push_at" in fields:
            cycle.hike_push_at = fields["hike_push_at"]
        if cycle.hike_push_at is not None and (cycle.periods or {}).get("process"):
            p = cycle.periods["process"]
            push_day = cycle.hike_push_at.date()
            if push_day < _as_date(p["start"]) or push_day > _as_date(p["end"]):
                raise ValidationError(
                    "The hike push date is outside the process period.",
                    details={"field": "hike_push_at"},
                )
        if fields.get("config"):
            cycle.config = self._merge_config(dict(cycle.config or {}), fields["config"])
        self._audit(actor, "APPRAISAL_CYCLE_UPDATED", cycle, fields=sorted(fields))
        self.db.commit()
        self.db.refresh(cycle)
        return self._out(cycle)

    def _merge_config(self, current: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
        allowed = set(scratch_config()) - {"template_name"}
        unknown = sorted(set(patch) - allowed)
        if unknown:
            raise ValidationError(
                f"Unknown setting: {', '.join(unknown)}.", details={"field": "config"}
            )
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(current.get(key), dict):
                merged = dict(current[key])
                merged.update(value)
                current[key] = merged
            else:
                current[key] = value
        mr = current.get("multi_rater", {})
        if mr.get("mode") not in ("peer", "360") or mr.get("reach") not in (
            "department",
            "organization",
        ):
            raise ValidationError(
                "Multi-rater mode must be peer or 360, and reach department or organization.",
                details={"field": "config.multi_rater"},
            )
        for b in current.get("rating", {}).get("bands", []):
            if Decimal(str(b["min"])) > Decimal(str(b["max"])):
                raise ValidationError(
                    f"Band {b['name']} has its minimum above its maximum.",
                    details={"field": "config.rating.bands"},
                )
        return current

    def _check_criteria(self, company_id: uuid.UUID, criteria: list[dict[str, Any]]) -> None:
        custom = {f"custom:{f.key}" for f in self.repo.custom_date_fields(company_id)}
        for c in criteria:
            if c["field"] not in CRITERIA_FIELDS and c["field"] not in custom:
                raise ValidationError(
                    f"Unknown applicability field: {c['field']}.",
                    details={"field": "applicability"},
                )
            dated = c["field"] == "hire_date" or c["field"].startswith("custom:")
            if dated != (c["op"] != "in") or not c["values"]:
                raise ValidationError(
                    f"Criterion on {c['field']} needs "
                    + ("a date with on or before / on or after." if dated else "a list of values."),
                    details={"field": "applicability"},
                )
            if dated:
                try:
                    _as_date(c["values"][0])
                except ValueError as exc:
                    raise ValidationError(
                        f"Criterion on {c['field']} needs a date.",
                        details={"field": "applicability"},
                    ) from exc

    def criteria_fields(self, company_id: uuid.UUID) -> list[dict[str, str]]:
        """The fields step 2 offers, read from the employee form, not a fixed list."""
        base = [
            {"field": "hire_date", "label": "Date of joining", "kind": "date"},
            {"field": "employment_type_id", "label": "Employee type", "kind": "list"},
            {"field": "designation_id", "label": "Designation", "kind": "list"},
            {"field": "location_id", "label": "Location", "kind": "list"},
            {"field": "department_id", "label": "Department", "kind": "list"},
            {"field": "role", "label": "Role", "kind": "list"},
        ]
        return base + [
            {"field": f"custom:{f.key}", "label": f.label, "kind": "date"}
            for f in self.repo.custom_date_fields(company_id)
        ]

    # --- applicability and the roster (A3, A9) ---------------------------------------

    def _matching_employees(self, cycle: PerformanceCycle) -> list[Employee]:
        employees = self.repo.active_employees(cycle.company_id)
        roles = self.repo.user_roles(cycle.company_id, (e.user_id for e in employees if e.user_id))
        return [e for e in employees if self._matches(e, cycle.applicability or [], roles)]

    @staticmethod
    def _matches(
        emp: Employee, criteria: list[dict[str, Any]], roles: dict[uuid.UUID, str]
    ) -> bool:
        for c in criteria:
            f, op, values = c["field"], c["op"], c["values"]
            if f == "role":
                actual: Any = roles.get(emp.user_id) if emp.user_id else None
            elif f.startswith("custom:"):
                key = f.split(":", 1)[1]
                actual = next(
                    (v.value_date for v in emp.custom_values if v.field and v.field.key == key),
                    None,
                )
            else:
                actual = getattr(emp, f, None)
            if op == "in":
                if actual is None or str(actual) not in values:
                    return False
            else:
                if actual is None:
                    return False
                bound = _as_date(values[0])
                if op == "on_or_before" and actual > bound:
                    return False
                if op == "on_or_after" and actual < bound:
                    return False
        return True

    def roster(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[RosterRow]:
        cycle = self._cycle(company_id, cycle_id)
        if cycle.submitted_at is None:
            return [
                RosterRow(
                    employee_id=e.id,
                    employee_code=e.employee_code,
                    name=_name(e),
                    source="criteria",
                    excluded=False,
                )
                for e in self._matching_employees(cycle)
            ]
        members = self.repo.members(company_id, cycle_id)
        emps = self.repo.employees_by_ids(company_id, (m.employee_id for m in members))
        rows = [
            RosterRow(
                employee_id=m.employee_id,
                employee_code=emps[m.employee_id].employee_code if m.employee_id in emps else "",
                name=_name(emps.get(m.employee_id)),
                source=m.source,
                excluded=m.excluded,
            )
            for m in members
        ]
        return sorted(rows, key=lambda r: (r.excluded, r.name))

    def _assert_roster_editable(self, cycle: PerformanceCycle) -> None:
        if cycle.submitted_at is None:
            raise ConflictError("Submit the cycle first; the roster is built at Submit.")
        if cycle.published_at is not None or cycle.status == CycleStatus.closed:
            raise ConflictError("The roster cannot change after results are published.")
        p = self._period(cycle, "self")
        if cycle.started_at is not None and p is not None and utcnow().date() > p[1]:
            raise ConflictError(
                "The self-appraisal period has ended; the roster can no longer change."
            )

    def add_member(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> list[RosterRow]:
        cycle = self._cycle_for_update(company_id, cycle_id)
        self._assert_roster_editable(cycle)
        emp = self.repo.get_employee(company_id, employee_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        member = self.repo.member(company_id, cycle_id, employee_id)
        if member is not None and not member.excluded:
            raise ConflictError("This employee is already in the cycle.")
        if member is None:
            member = CycleMember(
                company_id=company_id, cycle_id=cycle_id, employee_id=employee_id, source="manual"
            )
            self.repo.add(member)
        member.excluded = False
        member.source = "manual"  # the admin put them here, whatever the criteria say
        self.repo.flush()
        if cycle.started_at is not None:
            self._resolve_reviewers(cycle, [member])
            self._create_hikes(cycle, [member], actor)
        self._audit(actor, "APPRAISAL_CYCLE_MEMBER_ADDED", cycle, employee_code=emp.employee_code)
        self.db.commit()
        return self.roster(company_id, cycle_id)

    def remove_member(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> list[RosterRow]:
        cycle = self._cycle_for_update(company_id, cycle_id)
        self._assert_roster_editable(cycle)
        member = self.repo.member(company_id, cycle_id, employee_id)
        if member is None or member.excluded:
            raise NotFoundError("This employee is not in the cycle.")
        member.excluded = True
        self._audit(actor, "APPRAISAL_CYCLE_MEMBER_REMOVED", cycle, employee_id=str(employee_id))
        self.db.commit()
        return self.roster(company_id, cycle_id)

    # --- submit and start (A8, A9, B3) -------------------------------------------------

    def submit(self, company_id: uuid.UUID, cycle_id: uuid.UUID, actor: User) -> CycleOut:
        cycle = self._cycle_for_update(company_id, cycle_id)
        if cycle.submitted_at is not None:
            raise ConflictError("This cycle has already been submitted.")
        out = self._out(cycle)
        if not out.can_submit:
            raise ConflictError(f"The cycle cannot be submitted yet. {out.submit_blocked_reason}")
        for emp in self._matching_employees(cycle):
            self.repo.add(
                CycleMember(
                    company_id=company_id, cycle_id=cycle.id, employee_id=emp.id, source="criteria"
                )
            )
        cycle.submitted_at = utcnow()
        self.repo.flush()
        self._audit(actor, "APPRAISAL_CYCLE_SUBMITTED", cycle, population=out.population)
        self.db.commit()
        self.db.refresh(cycle)
        return self._out(cycle)

    def start(self, company_id: uuid.UUID, cycle_id: uuid.UUID, actor: User) -> CycleOut:
        cycle = self._cycle_for_update(company_id, cycle_id)
        if cycle.submitted_at is None:
            raise ConflictError("Submit the cycle before starting it.")
        if cycle.started_at is not None:
            raise ConflictError("This cycle has already started.")
        members = [m for m in self.repo.members(company_id, cycle.id) if not m.excluded]
        if not members:
            raise ConflictError("The roster is empty; add people in Manage User first.")
        missing = self._resolve_reviewers(cycle, members)
        if missing:
            self.db.rollback()
            raise ConflictError(
                "These people have no reviewer for a reviewer level: "
                + ", ".join(sorted(missing))
                + ". Set their reporting manager or department head, or remove them."
            )
        self._add_reportee_raters(cycle, members)
        self._create_hikes(cycle, members, actor)
        cycle.started_at = utcnow()
        cycle.status = CycleStatus.active
        self._audit(actor, "APPRAISAL_CYCLE_STARTED", cycle, population=len(members))
        self.db.commit()
        self.db.refresh(cycle)
        return self._out(cycle)

    def _add_reportee_raters(self, cycle: PerformanceCycle, members: list[CycleMember]) -> None:
        """Package 25 (finding 21): "add reportees as raters by default". At start, each
        person's direct reports become their multi-raters, within the cycle's reach,
        peer rule and maximum. Someone already chosen is not added twice."""
        cfg = cycle.config or {}
        mr = cfg.get("multi_rater", {})
        if not (cfg.get("modules", {}).get("multi_rater") and mr.get("add_reportees")):
            return
        types = self.repo.multi_rater_types(cycle.company_id)
        if not types:
            # The same default types the multi-rater types screen creates on first use.
            for idx, name in enumerate(DEFAULT_RATER_TYPES):
                self.repo.add(
                    MultiRaterType(company_id=cycle.company_id, name=name, display_order=idx)
                )
            self.repo.flush()
            types = self.repo.multi_rater_types(cycle.company_id)
        # A reportee rates their manager as a "Junior" (or a type the company named for it).
        rtype = next(
            (t for t in types if "report" in t.name.lower()),
            next((t for t in types if t.name.lower() == "junior"), types[0]),
        )
        emps = self.repo.active_employees(cycle.company_id)
        existing: dict[uuid.UUID, set[uuid.UUID]] = {}
        for r in self.repo.raters(cycle.company_id, cycle.id):
            existing.setdefault(r.employee_id, set()).add(r.rater_id)
        by_id = {e.id: e for e in emps}
        most = int(mr.get("max", 0))
        for m in members:
            emp = by_id.get(m.employee_id)
            if emp is None:
                continue
            chosen = existing.setdefault(emp.id, set())
            for rep in sorted(
                (e for e in emps if e.reporting_manager_id == emp.id), key=lambda e: _name(e)
            ):
                if len(chosen) >= most:
                    break
                if rep.id in chosen:
                    continue
                if mr.get("mode") == "peer" and (rep.level is None or rep.level != emp.level):
                    continue
                if mr.get("reach") == "department" and rep.department_id != emp.department_id:
                    continue
                self.repo.add(
                    ReviewRater(
                        company_id=cycle.company_id,
                        cycle_id=cycle.id,
                        employee_id=emp.id,
                        rater_id=rep.id,
                        rater_type_id=rtype.id,
                        status="pending",
                        selected_by="rule",
                    )
                )
                chosen.add(rep.id)
        self.repo.flush()

    def _resolve_reviewers(self, cycle: PerformanceCycle, members: list[CycleMember]) -> set[str]:
        """B3: each level becomes a named reviewer per employee, stored on the cycle."""
        if cycle.kind != "appraisal" or not (cycle.config or {}).get("modules", {}).get("manager"):
            return set()
        levels = (cycle.config or {}).get("reviewer_levels", [])
        all_emps = {e.id: e for e in self.repo.active_employees(cycle.company_id)}
        existing = {
            (r.employee_id, r.level_order) for r in self.repo.reviewers(cycle.company_id, cycle.id)
        }
        missing: set[str] = set()
        for m in members:
            emp = all_emps.get(m.employee_id)
            if emp is None:
                continue
            for lv in levels:
                if (emp.id, lv["level_order"]) in existing:
                    continue
                reviewer = self._resolve_level(emp, lv, all_emps)
                if reviewer is None:
                    missing.add(_name(emp))
                    continue
                self.repo.add(
                    CycleReviewer(
                        company_id=cycle.company_id,
                        cycle_id=cycle.id,
                        employee_id=emp.id,
                        level_order=lv["level_order"],
                        reviewer_employee_id=reviewer,
                        requires_approval=bool(lv.get("requires_approval")),
                        assigned_by="rule",
                    )
                )
        self.repo.flush()
        return missing

    def _resolve_level(
        self, emp: Employee, level: dict[str, Any], all_emps: dict[uuid.UUID, Employee]
    ) -> uuid.UUID | None:
        source = level.get("source", "reporting_to")
        if source == "department_head":
            if emp.department_id is None:
                return None
            head = self.repo.department_head(emp.company_id, emp.department_id)
            return head if head is not None and head != emp.id and head in all_emps else None
        if source == "second_reporting_manager":
            second = emp.second_reporting_manager_id
            return second if second in all_emps else None
        current: Employee | None = emp
        for _ in range(max(int(level.get("depth", 1)), 1)):
            if current is None or current.reporting_manager_id is None:
                return None
            current = all_emps.get(current.reporting_manager_id)
        if current is None or current.id == emp.id:
            return None
        return current.id

    def list_reviewers(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[ReviewerRow]:
        self._cycle(company_id, cycle_id)
        rows = self.repo.reviewers(company_id, cycle_id)
        emps = self.repo.employees_by_ids(company_id, (r.reviewer_employee_id for r in rows))
        return [
            ReviewerRow(
                employee_id=r.employee_id,
                level_order=r.level_order,
                reviewer_employee_id=r.reviewer_employee_id,
                reviewer_name=_name(emps.get(r.reviewer_employee_id)),
                assigned_by=r.assigned_by,
            )
            for r in rows
        ]

    def reassign_reviewer(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        employee_id: uuid.UUID,
        level_order: int,
        reviewer_employee_id: uuid.UUID,
        actor: User,
    ) -> list[ReviewerRow]:
        """The only way a resolved reviewer changes: an admin, deliberately."""
        cycle = self._cycle_for_update(company_id, cycle_id)
        if cycle.published_at is not None:
            raise ConflictError("Results are published; reviewers can no longer change.")
        row = next(
            (
                r
                for r in self.repo.reviewers(company_id, cycle_id)
                if r.employee_id == employee_id and r.level_order == level_order
            ),
            None,
        )
        if row is None:
            raise NotFoundError("Reviewer assignment not found.")
        if reviewer_employee_id == employee_id:
            raise ValidationError(
                "An employee cannot review themselves.",
                details={"field": "reviewer_employee_id"},
            )
        if self.repo.get_employee(company_id, reviewer_employee_id) is None:
            raise NotFoundError("Employee not found.")
        old = row.reviewer_employee_id
        row.reviewer_employee_id = reviewer_employee_id
        row.assigned_by = "admin"
        self._audit(
            actor,
            "APPRAISAL_REVIEWER_REASSIGNED",
            cycle,
            employee_id=str(employee_id),
            level_order=level_order,
            before=str(old),
            after=str(reviewer_employee_id),
        )
        self.db.commit()
        return self.list_reviewers(company_id, cycle_id)

    # --- hikes (A5, A7, A10) -----------------------------------------------------------

    def hike_budget(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, percent: Decimal
    ) -> HikeBudgetOut:
        cycle = self._cycle(company_id, cycle_id)
        if cycle.submitted_at is None:
            ids = [e.id for e in self._matching_employees(cycle)]
        else:
            ids = [m.employee_id for m in self.repo.members(company_id, cycle_id) if not m.excluded]
        salaries = self.repo.current_salaries(company_id, ids, utcnow().date())
        total, hike, after = hike_budget((s.ctc for s in salaries.values()), percent)
        return HikeBudgetOut(
            population=len(ids),
            without_salary=len(ids) - len(salaries),
            total_salary=total,
            total_hike=hike,
            total_after=after,
            currency=cycle.salary_currency,
        )

    def _create_hikes(
        self, cycle: PerformanceCycle, members: list[CycleMember], actor: User | None
    ) -> None:
        if not (cycle.config or {}).get("modules", {}).get("hike"):
            return
        pct = cycle.default_hike_percent or ZERO
        existing = {h.employee_id for h in self.repo.hikes(cycle.company_id, cycle.id)}
        salaries = self.repo.current_salaries(
            cycle.company_id, (m.employee_id for m in members), utcnow().date()
        )
        for m in members:
            sal = salaries.get(m.employee_id)
            if m.employee_id in existing or sal is None:
                continue
            self.repo.add(
                CycleHike(
                    company_id=cycle.company_id,
                    cycle_id=cycle.id,
                    employee_id=m.employee_id,
                    current_ctc=money(sal.ctc),
                    hike_percent=pct,
                    new_ctc=money(sal.ctc) + hike_amount(sal.ctc, pct),
                    status="proposed",
                    proposed_by=actor.id if actor else None,
                )
            )
        self.repo.flush()

    def list_hikes(self, company_id: uuid.UUID, cycle_id: uuid.UUID, actor: User) -> list[HikeRow]:
        self._cycle(company_id, cycle_id)
        hikes = self.repo.hikes(company_id, cycle_id)
        if actor.role not in (UserRole.owner, UserRole.hr_admin):
            mine = self._level_one_reviewees(company_id, cycle_id, actor)
            hikes = [h for h in hikes if h.employee_id in mine]
        emps = self.repo.employees_by_ids(company_id, (h.employee_id for h in hikes))
        return sorted(
            (
                HikeRow(
                    employee_id=h.employee_id,
                    name=_name(emps.get(h.employee_id)),
                    current_ctc=h.current_ctc,
                    hike_percent=h.hike_percent,
                    new_ctc=h.new_ctc,
                    status=h.status,
                    push_error=h.push_error,
                )
                for h in hikes
            ),
            key=lambda r: r.name,
        )

    def _level_one_reviewees(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, actor: User
    ) -> set[uuid.UUID]:
        me = self.repo.employee_for_user(company_id, actor.id)
        if me is None:
            return set()
        return {
            r.employee_id
            for r in self.repo.reviewer_rows_for(company_id, me.id)
            if r.cycle_id == cycle_id and r.level_order == 1
        }

    def propose_hike(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        employee_id: uuid.UUID,
        percent: Decimal,
        actor: User,
    ) -> list[HikeRow]:
        cycle = self._cycle(company_id, cycle_id)
        is_admin = actor.role in (UserRole.owner, UserRole.hr_admin)
        if not is_admin and employee_id not in self._level_one_reviewees(
            company_id, cycle_id, actor
        ):
            raise NotFoundError("Hike not found.")
        if not is_admin:
            reason = self._locked_reason(cycle, "hike")
            if reason:
                raise ConflictError(reason)
        hike = self.repo.hike_for_update(company_id, cycle_id, employee_id)
        if hike is None:
            raise NotFoundError("Hike not found.")
        if hike.status in ("pushed",):
            raise ConflictError("This hike has already been written to the salary record.")
        old = hike.hike_percent
        hike.hike_percent = percent
        hike.new_ctc = hike.current_ctc + hike_amount(hike.current_ctc, percent)
        hike.status = "proposed"
        hike.approved_by = None
        hike.proposed_by = actor.id
        self._audit(
            actor,
            "APPRAISAL_HIKE_PROPOSED",
            cycle,
            employee_id=str(employee_id),
            before=str(old),
            after=str(percent),
        )
        self.db.commit()
        return self.list_hikes(company_id, cycle_id, actor)

    def hike_budget_status(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> HikeBudgetStatus:
        cycle = self._cycle(company_id, cycle_id)
        return self._budget_status(cycle, self.repo.hikes(company_id, cycle_id))

    @staticmethod
    def _budget_status(cycle: PerformanceCycle, hikes: list[CycleHike]) -> HikeBudgetStatus:
        budget, allocated, over = hike_overspend(
            ((h.current_ctc, h.new_ctc) for h in hikes), cycle.default_hike_percent
        )
        return HikeBudgetStatus(
            budget_set=budget is not None,
            budget=budget,
            allocated=allocated,
            over_by=over,
            currency=cycle.salary_currency,
        )

    def approve_hikes(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        actor: User,
        over_budget_reason: str | None = None,
    ) -> list[HikeRow]:
        cycle = self._cycle(company_id, cycle_id)
        if cycle.started_at is None:
            raise ConflictError("Start the cycle before approving hikes.")
        hikes = self.repo.hikes(company_id, cycle_id)
        # Package 25 (finding 12): every hike row counts, approved or not, so approving in
        # several batches cannot step past the budget one batch at a time.
        status = self._budget_status(cycle, hikes)
        reason = (over_budget_reason or "").strip()
        if status.over_by > ZERO and not reason:
            raise ConflictError(
                f"These hikes give {status.allocated} against a budget of {status.budget}"
                f" ({status.over_by} over). Lower some hikes, or give a reason to approve"
                " over the budget."
            )
        count = 0
        for h in hikes:
            if h.status == "proposed":
                h.status = "approved"
                h.approved_by = actor.id
                count += 1
        extra: dict[str, Any] = {}
        if status.budget_set:
            extra = {"budget": str(status.budget), "allocated": str(status.allocated)}
        if status.over_by > ZERO:
            extra.update(over_by=str(status.over_by), over_budget_reason=reason)
        self._audit(actor, "APPRAISAL_HIKES_APPROVED", cycle, count=count, **extra)
        self.db.commit()
        return self.list_hikes(company_id, cycle_id, actor)

    def push_due_hikes(self) -> int:
        """A7: run by the scheduler. Writes each approved hike as a salary revision once;
        a retried run finds ``salary_id`` set and skips the row."""
        pushed = 0
        now = utcnow()
        for cycle in self.repo.cycles_due_for_hike_push(now):
            assert cycle.hike_push_at is not None
            # The push day in the company's own time zone, whatever zone the database
            # session hands the timestamp back in.
            effective = local_date(cycle.hike_push_at, company_timezone(self.db, cycle.company_id))
            salary_service = EmployeeSalaryService(self.db)
            all_done = True
            for h in self.repo.hikes(cycle.company_id, cycle.id):
                if h.salary_id is not None or h.status not in ("approved", "failed"):
                    all_done = all_done and h.status != "proposed"
                    continue
                approver = (
                    self.repo.get_user(cycle.company_id, h.approved_by) if h.approved_by else None
                )
                current = self.repo.current_salaries(
                    cycle.company_id, [h.employee_id], effective
                ).get(h.employee_id)
                if approver is None or current is None:
                    h.status, h.push_error = "failed", "No approver or no salary on the push date."
                    all_done = False
                    continue
                if current.effective_from == effective and money(current.ctc) == h.new_ctc:
                    # A run that wrote the revision but stopped before marking the hike:
                    # link the row it wrote instead of writing a second one.
                    h.salary_id, h.status, h.pushed_at, h.push_error = (
                        current.id,
                        "pushed",
                        now,
                        None,
                    )
                    pushed += 1
                    self.db.commit()
                    continue
                try:
                    salary, *_ = salary_service.assign_salary(
                        cycle.company_id,
                        h.employee_id,
                        SalaryAssignRequest(
                            structure_id=current.structure_id,
                            ctc=h.new_ctc,
                            effective_from=effective,
                            revision_reason=f"Appraisal hike: {cycle.name}"[:255],
                        ),
                        approver,
                    )
                except (ConflictError, ValidationError, NotFoundError) as exc:
                    self.db.rollback()
                    h = self.repo.hike_for_update(cycle.company_id, cycle.id, h.employee_id) or h
                    h.status, h.push_error = "failed", str(exc.message)[:300]
                    all_done = False
                    self.db.commit()
                    continue
                h.salary_id = salary.id
                h.status = "pushed"
                h.pushed_at = now
                h.push_error = None
                pushed += 1
                self.db.commit()
            if all_done:
                cycle.hike_pushed_at = now
                self._audit(None, "APPRAISAL_HIKES_PUSHED", cycle, pushed=pushed)
                self.db.commit()
        return pushed

    # --- forms (C1-C4) -----------------------------------------------------------------

    def _form_sections(
        self, cycle: PerformanceCycle, employee_id: uuid.UUID, review_type: str
    ) -> list[SectionOut]:
        cfg = cycle.config or {}
        allow_na = bool(cfg.get("rating", {}).get("allow_na"))
        out: list[SectionOut] = []
        for s in sorted(cfg.get("sections", []), key=lambda s: s["display_order"]):
            if s["review_type"] != review_type or not s["enabled"]:
                continue
            out.append(
                SectionOut(
                    method=s["method"],
                    title=METHOD_TITLES.get(s["method"], s["method"]),
                    has_ratings=bool(s["has_ratings"]),
                    has_comments=bool(s["has_comments"]),
                    ratings_mandatory=bool(s["ratings_mandatory"]) and bool(s["has_ratings"]),
                    comments_mandatory=bool(s["comments_mandatory"]) and bool(s["has_comments"]),
                    allow_na=allow_na,
                    items=self._items(cycle, employee_id, s["method"], review_type),
                )
            )
        return out

    def _items(
        self, cycle: PerformanceCycle, employee_id: uuid.UUID, method: str, review_type: str
    ) -> list[ItemOut]:
        cid = cycle.company_id
        if method == "kra":
            return [ItemOut(item_key=str(k.id), label=k.title) for k in self.repo.active_kras(cid)]
        if method == "competency":
            return [
                ItemOut(item_key=str(c.id), label=c.name)
                for c in self.repo.active_competencies(cid)
            ]
        if method == "goals":
            return [
                ItemOut(item_key=str(g.id), label=g.title)
                for g in self.repo.employee_goals(cid, cycle.id, employee_id)
            ]
        role = "self" if review_type == "self" else "manager"
        return [
            ItemOut(item_key=str(q.question_id), label=q.question.text)
            for q in self.repo.cycle_questions(cid, cycle.id)
            if q.question.applies_to in (role, "both")
        ]

    @staticmethod
    def _fill(sections: list[SectionOut], form: AppraisalForm | None) -> list[SectionOut]:
        if form is None:
            return sections
        by_key = {(e.method, e.item_key): e for e in form.entries}
        for s in sections:
            for item in s.items:
                e = by_key.get((s.method, item.item_key))
                if e is not None:
                    item.rating, item.is_na, item.comment = e.rating, e.is_na, e.comment
        return sections

    def _access(
        self,
        cycle: PerformanceCycle,
        me: Employee,
        employee_id: uuid.UUID,
        form_type: str,
        level_order: int,
    ) -> tuple[Any, bool, bool]:
        """Who may write this form. Anyone else gets the same 404 as a missing form.

        Returns (rater row or None, is final level, approval required)."""
        cid = cycle.company_id
        member = self.repo.member(cid, cycle.id, employee_id)
        if cycle.started_at is None or member is None or member.excluded:
            raise NotFoundError("Form not found.")
        modules = (cycle.config or {}).get("modules", {})
        if form_type == "self":
            if me.id != employee_id or level_order != 0 or not modules.get("self"):
                raise NotFoundError("Form not found.")
            return None, False, False
        if form_type == "multi_rater":
            row = next(
                (
                    r
                    for r in self.repo.raters(cid, cycle.id)
                    if r.employee_id == employee_id
                    and r.rater_id == me.id
                    and r.status != "declined"
                ),
                None,
            )
            if row is None or level_order != 0 or not modules.get("multi_rater"):
                raise NotFoundError("Form not found.")
            return row, False, False
        reviewers = [r for r in self.repo.reviewers(cid, cycle.id) if r.employee_id == employee_id]
        mine = next(
            (
                r
                for r in reviewers
                if r.level_order == level_order and r.reviewer_employee_id == me.id
            ),
            None,
        )
        if mine is None or not modules.get("manager"):
            raise NotFoundError("Form not found.")
        final = level_order == max(r.level_order for r in reviewers)
        return None, final, bool(mine.requires_approval) and final

    def _period_key(self, form_type: str) -> str:
        return {"self": "self", "multi_rater": "multi_rater_feedback", "manager": "manager"}[
            form_type
        ]

    def _hidden(self, cycle: PerformanceCycle, audience: str) -> bool:
        return bool((cycle.config or {}).get("hide_score", {}).get(audience))

    def _view(
        self,
        cycle: PerformanceCycle,
        form: AppraisalForm,
        audience: str,
        emps: dict[uuid.UUID, Employee],
    ) -> FormView:
        hidden = self._hidden(cycle, audience)
        sections = self._fill(self._form_sections(cycle, form.employee_id, form.form_type), form)
        return FormView(
            id=form.id,
            form_type=form.form_type,
            level_order=form.level_order,
            status=form.status,
            is_anonymous=form.is_anonymous,
            author_employee_id=None if form.is_anonymous else form.author_employee_id,
            author_name=None if form.is_anonymous else _name(emps.get(form.author_employee_id)),
            submitted_at=form.submitted_at,
            overall_comment=form.overall_comment,
            score=None if hidden else form.score,
            score_hidden=hidden,
            sections=sections,
        )

    def open_form(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        employee_id: uuid.UUID,
        form_type: str,
        level_order: int,
        actor: User,
    ) -> FormOut:
        cycle = self._cycle(company_id, cycle_id)
        me = self.repo.employee_for_user(company_id, actor.id)
        if me is None:
            raise NotFoundError("Form not found.")
        _, final, approval = self._access(cycle, me, employee_id, form_type, level_order)
        form = self.repo.form_by_author(
            company_id, cycle_id, employee_id, form_type, me.id, level_order
        )
        return self._form_out(cycle, me, employee_id, form_type, level_order, form, final, approval)

    def _company_anonymity(self, company_id: uuid.UUID) -> bool:
        return bool(SettingsService(self.db).value(company_id, "performance.anonymity_allowed"))

    def _anonymity(self, cycle: PerformanceCycle) -> bool:
        """Package 25, phase 2 (finding 16): a cycle may allow anonymous
        multi-rater forms only while the company setting allows anonymity."""
        return bool(cycle.anonymity_allowed) and self._company_anonymity(cycle.company_id)

    def _form_out(
        self,
        cycle: PerformanceCycle,
        me: Employee,
        employee_id: uuid.UUID,
        form_type: str,
        level_order: int,
        form: AppraisalForm | None,
        final: bool,
        approval: bool,
    ) -> FormOut:
        cfg = cycle.config or {}
        rating = cfg.get("rating", {})
        places = int(rating.get("decimal_places", 0))
        others = [
            f
            for f in self.repo.forms_for_employee(cycle.company_id, cycle.id, employee_id)
            if f.status in ("submitted", "pending_approval", "approved", "returned")
            and (form is None or f.id != form.id)
        ]
        emps = self.repo.employees_by_ids(
            cycle.company_id, [employee_id, *(f.author_employee_id for f in others)]
        )
        audience = {"self": "appraisee", "multi_rater": "multi_rater", "manager": "reviewer"}[
            form_type
        ]
        self_view: FormView | None = None
        self_hidden_reason: str | None = None
        mr_views: list[FormView] = []
        earlier: list[FormView] = []
        summary: dict[str, Any] | None = None
        self_form = next((f for f in others if f.form_type == "self"), None)
        if form_type == "manager":
            if cfg.get("hide_self_until_published") and cycle.published_at is None:
                self_hidden_reason = "The self-appraisal is hidden until results are published."
            elif self_form is not None:
                self_view = self._view(cycle, self_form, "reviewer", emps)
            mr_views = [
                self._view(cycle, f, "reviewer", emps)
                for f in others
                if f.form_type == "multi_rater"
            ]
            earlier = [
                self._view(cycle, f, "reviewer", emps)
                for f in sorted(others, key=lambda f: f.level_order)
                if f.form_type == "manager" and f.level_order < level_order
            ]
            summary = self._summary(cycle, employee_id, others, form)
            if self._hidden(cycle, "reviewer"):
                summary = {"score_hidden": True, "modules": []}
        elif form_type == "multi_rater":
            if cfg.get("multi_rater", {}).get("can_view_self_appraisal") and self_form is not None:
                self_view = self._view(cycle, self_form, "multi_rater", emps)
        locked = None
        if form is None or form.status in ("draft", "returned"):
            locked = self._locked_reason(cycle, self._period_key(form_type))
            if form_type == "manager" and locked is None and level_order > 1:
                prev = [
                    f
                    for f in others
                    if f.form_type == "manager" and f.level_order == level_order - 1
                ]
                if not prev:
                    locked = f"Level {level_order - 1} has not submitted their review yet."
            if (
                form_type == "manager"
                and locked is None
                and level_order == 1
                and cfg.get("modules", {}).get("self")
                and SettingsService(self.db).value(
                    cycle.company_id, "performance.self_review_mandatory"
                )
                and not (
                    self_form is not None
                    and self_form.status in ("submitted", "pending_approval", "approved")
                )
            ):
                # Package 25, phase 2 (finding 16): the company setting holds the
                # first reviewer until the employee has submitted their self-appraisal.
                locked = "The employee has not submitted their self-appraisal yet."
        hidden = self._hidden(cycle, audience)
        may_override = form_type == "manager" and final and not cycle.rating_lock
        return FormOut(
            id=form.id if form else uuid.UUID(int=0),
            cycle_id=cycle.id,
            cycle_name=cycle.name,
            employee_id=employee_id,
            employee_name=_name(emps.get(employee_id) or (me if me.id == employee_id else None)),
            form_type=form_type,
            level_order=level_order,
            status=form.status if form else "not_started",
            is_final_level=final,
            approval_required=approval,
            deadline=self._deadline(cycle, self._period_key(form_type)),
            locked=locked is not None,
            locked_reason=locked,
            anonymity_allowed=form_type == "multi_rater" and self._anonymity(cycle),
            may_override_band=may_override,
            band_names=[b["name"] for b in rating.get("bands", [])] if may_override else [],
            final_band=form.final_band if form and may_override else None,
            is_anonymous=bool(form.is_anonymous) if form else False,
            guideline_document_url=cycle.guideline_document_url,
            document_url=form.document_url if form else None,
            overall_comment=form.overall_comment if form else None,
            return_reason=form.return_reason if form else None,
            rating_max=Decimal(str(rating.get("scale_max", "5"))),
            rating_step=Decimal(1).scaleb(-places),
            min_comment_length=int(cfg.get("min_comment_length", 0)),
            score=None if hidden or form is None else form.score,
            score_hidden=hidden,
            sections=self._fill(self._form_sections(cycle, employee_id, form_type), form),
            self_appraisal=self_view,
            self_appraisal_hidden_reason=self_hidden_reason,
            multi_rater_inputs=mr_views,
            earlier_levels=earlier,
            summary=summary,
        )

    def _summary(
        self,
        cycle: PerformanceCycle,
        employee_id: uuid.UUID,
        others: list[AppraisalForm],
        mine: AppraisalForm | None,
    ) -> dict[str, Any]:
        """The running Summary: each submitted form's score, and the score of the form
        being written, all computed here."""
        rows = [
            {"form_type": f.form_type, "level_order": f.level_order, "score": f.score}
            for f in sorted(others, key=lambda f: (f.form_type, f.level_order))
        ]
        cfg = cycle.config or {}
        return {
            "score_hidden": False,
            "modules": rows,
            "current_score": mine.score if mine else None,
            "current_band": band_for(
                mine.score if mine else None, cfg.get("rating", {}).get("bands", [])
            ),
        }

    def _validate_entries(
        self, cycle: PerformanceCycle, sections: list[SectionOut], data: FormSave, strict: bool
    ) -> None:
        cfg = cycle.config or {}
        scale = Decimal(str(cfg.get("rating", {}).get("scale_max", "5")))
        places = int(cfg.get("rating", {}).get("decimal_places", 0))
        by_section = {s.method: s for s in sections}
        keys = {(s.method, i.item_key) for s in sections for i in s.items}
        min_len = int(cfg.get("min_comment_length", 0))
        given: dict[tuple[str, str], Any] = {(e.method, e.item_key): e for e in data.entries}
        for e in data.entries:
            sec = by_section.get(e.method)
            if sec is None or (e.method, e.item_key) not in keys:
                raise ValidationError(
                    "An answer was given for an item that is not on this form.",
                    details={"field": "entries"},
                )
            if e.rating is not None:
                if not sec.has_ratings:
                    raise ValidationError(
                        f"{sec.title} take comments only, not ratings.",
                        details={"field": "entries"},
                    )
                if e.rating < 0 or e.rating > scale:
                    raise ValidationError(
                        f"Ratings run from 0 to {scale}.", details={"field": "entries"}
                    )
                if e.rating != e.rating.quantize(Decimal(1).scaleb(-places)):
                    raise ValidationError(
                        f"Ratings take {places} decimal place(s).", details={"field": "entries"}
                    )
            if e.is_na and not sec.allow_na:
                raise ValidationError(
                    "N/A is not allowed in this cycle.", details={"field": "entries"}
                )
            if e.is_na and e.rating is not None:
                raise ValidationError(
                    "An item marked N/A cannot also have a rating.", details={"field": "entries"}
                )
        if not strict:
            return
        for s in sections:
            for i in s.items:
                got = given.get((s.method, i.item_key))
                if s.ratings_mandatory and (got is None or (got.rating is None and not got.is_na)):
                    raise ValidationError(
                        f"Rate every item in {s.title}: {i.label} has no rating.",
                        details={"field": "entries", "item_key": i.item_key},
                    )
                comment = (got.comment or "").strip() if got else ""
                if s.comments_mandatory and not comment:
                    raise ValidationError(
                        f"Comment on every item in {s.title}: {i.label} has no comment.",
                        details={"field": "entries", "item_key": i.item_key},
                    )
                if comment and len(comment) < min_len:
                    raise ValidationError(
                        f"Comments must be at least {min_len} characters: {i.label}.",
                        details={"field": "entries", "item_key": i.item_key},
                    )

    def _score(
        self, cycle: PerformanceCycle, sections: list[SectionOut], data: FormSave
    ) -> Decimal | None:
        cfg = cycle.config or {}
        rating = cfg.get("rating", {})
        rated = [s for s in sections if s.has_ratings]
        if not rated:
            return None
        scores: dict[str, Decimal] = {}
        by: dict[tuple[str, str], Any] = {(e.method, e.item_key): e for e in data.entries}
        for s in rated:
            avg = method_average(
                (
                    by[(s.method, i.item_key)].rating
                    if (s.method, i.item_key) in by and not by[(s.method, i.item_key)].is_na
                    else None
                )
                for i in s.items
            )
            if avg is not None:
                scores[s.method] = avg
        weights = (
            {
                m: Decimal(str(w))
                for m, w in cfg.get("weights", {}).items()
                if m in {s.method for s in rated}
            }
            if cfg.get("weights_enabled")
            else None
        )
        places = 0 if rating.get("round_off") else int(rating.get("decimal_places", 0))
        return final_score(
            scores,
            weights,
            (s.method for s in rated),
            bool(cfg.get("include_empty_modules", True)),
            places,
        )

    def save_form(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        employee_id: uuid.UUID,
        form_type: str,
        level_order: int,
        data: FormSave | FormSubmit,
        actor: User,
        submit: bool,
    ) -> FormOut:
        cycle = self._cycle(company_id, cycle_id)
        me = self.repo.employee_for_user(company_id, actor.id)
        if me is None:
            raise NotFoundError("Form not found.")
        rater_row, final, approval = self._access(cycle, me, employee_id, form_type, level_order)
        form = self.repo.form_by_author(
            company_id, cycle_id, employee_id, form_type, me.id, level_order
        )
        if form is not None and form.status not in ("draft", "returned"):
            raise ConflictError("This form has been submitted and can no longer change.")
        current = self._form_out(
            cycle, me, employee_id, form_type, level_order, form, final, approval
        )
        if current.locked:
            raise ConflictError(current.locked_reason or "This form is locked.")
        sections = self._form_sections(cycle, employee_id, form_type)
        self._validate_entries(cycle, sections, data, strict=submit)
        if data.final_band is not None:
            # Package 25 (finding 21): the last reviewer may override the calculated
            # final rating unless the cycle's rating lock is on.
            if not current.may_override_band:
                raise ValidationError(
                    "The calculated final rating is locked for this review."
                    if form_type == "manager" and final
                    else "Only the final reviewer may choose the final rating.",
                    details={"field": "final_band"},
                )
            if data.final_band not in current.band_names:
                raise ValidationError("Unknown band.", details={"field": "final_band"})
        if form is None:
            form = AppraisalForm(
                company_id=company_id,
                cycle_id=cycle_id,
                employee_id=employee_id,
                form_type=form_type,
                author_employee_id=me.id,
                level_order=level_order,
                rater_assignment_id=rater_row.id if rater_row is not None else None,
                status="draft",
            )
            self.repo.add(form)
            self.repo.flush()
        labels = {(s.method, i.item_key): i.label for s in sections for i in s.items}
        existing = {(e.method, e.item_key): e for e in form.entries}
        order = 0
        for e in data.entries:
            row = existing.get((e.method, e.item_key))
            if row is None:
                row = AppraisalFormEntry(
                    company_id=company_id,
                    form_id=form.id,
                    method=e.method,
                    item_key=e.item_key,
                    item_label=labels[(e.method, e.item_key)][:500],
                )
                form.entries.append(row)
            row.rating, row.is_na, row.comment = e.rating, e.is_na, e.comment
            row.display_order = order
            order += 1
        form.overall_comment = data.overall_comment
        form.document_url = data.document_url
        form.final_band = data.final_band
        form.score = self._score(cycle, sections, data)
        if submit:
            anonymous = bool(getattr(data, "is_anonymous", False))
            if anonymous and not (form_type == "multi_rater" and self._anonymity(cycle)):
                raise ValidationError(
                    "Anonymous feedback is not allowed here.", details={"field": "is_anonymous"}
                )
            form.is_anonymous = anonymous
            form.submitted_at = utcnow()
            form.return_reason = None
            form.status = "pending_approval" if approval else "submitted"
            if form_type == "multi_rater" and rater_row is not None and not anonymous:
                rater_row.status = "submitted"
            if form_type == "manager" and final and not approval:
                self._set_final(cycle, employee_id, form)
            # An anonymous form's audit names no author (section 56).
            self.audit.record(
                company_id=company_id,
                actor=None if anonymous else actor,
                action="APPRAISAL_FORM_SUBMITTED",
                entity_type="appraisal_form",
                entity_id=form.id,
                details={"form_type": form_type, "level_order": level_order},
            )
        self.db.commit()
        form = self.repo.get_form(company_id, form.id)
        return self._form_out(cycle, me, employee_id, form_type, level_order, form, final, approval)

    def _set_final(
        self, cycle: PerformanceCycle, employee_id: uuid.UUID, form: AppraisalForm
    ) -> None:
        member = self.repo.member(cycle.company_id, cycle.id, employee_id)
        if member is None:
            return
        member.final_score = form.score
        member.band_name = (
            form.final_band
            if form.final_band and not cycle.rating_lock
            else band_for(form.score, (cycle.config or {}).get("rating", {}).get("bands", []))
        )

    def approval_queue(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[FormView]:
        cycle = self._cycle(company_id, cycle_id)
        forms = [f for f in self.repo.forms(company_id, cycle_id) if f.status == "pending_approval"]
        emps = self.repo.employees_by_ids(company_id, (f.author_employee_id for f in forms))
        return [self._view(cycle, f, "administrator", emps) for f in forms]

    def decide_form(
        self,
        company_id: uuid.UUID,
        form_id: uuid.UUID,
        approve: bool,
        data: FormReturn | None,
        actor: User,
    ) -> dict[str, str]:
        """C3: approve the final review, or return it to its reviewer to redo."""
        form = self.repo.get_form(company_id, form_id)
        if form is None:
            raise NotFoundError("Form not found.")
        cycle = self._cycle(company_id, form.cycle_id)
        if form.status != "pending_approval":
            raise ConflictError("Only a review waiting for approval can be approved or returned.")
        if approve:
            form.status = "approved"
            self._set_final(cycle, form.employee_id, form)
        else:
            assert data is not None
            form.status = "returned"
            form.return_reason = data.reason.strip()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="APPRAISAL_REVIEW_APPROVED" if approve else "APPRAISAL_REVIEW_RETURNED",
            entity_type="appraisal_form",
            entity_id=form.id,
            details={"level_order": form.level_order},
        )
        self.db.commit()
        return {"status": form.status}

    def request_extension(
        self, company_id: uuid.UUID, cycle_id: uuid.UUID, actor: User
    ) -> dict[str, str]:
        cycle = self._cycle(company_id, cycle_id)
        me = self.repo.employee_for_user(company_id, actor.id)
        member = self.repo.member(company_id, cycle_id, me.id) if me else None
        if member is None or member.excluded:
            raise NotFoundError("Appraisal cycle not found.")
        if member.extension_requested_at is None:
            member.extension_requested_at = utcnow()
            self._audit(actor, "APPRAISAL_EXTENSION_REQUESTED", cycle)
            self.db.commit()
        return {"status": "requested"}

    # --- queues and dashboards (D1, E) -------------------------------------------------

    def my_queue(self, company_id: uuid.UUID, actor: User) -> list[QueueRow]:
        """Exactly the reviews this person owes: their own self-appraisal, each employee
        they were picked to rate, and each employee they review."""
        me = self.repo.employee_for_user(company_id, actor.id)
        if me is None:
            return []
        cycles = {
            c.id: c
            for c in self.repo.list_cycles(company_id)
            if c.started_at is not None and c.published_at is None and c.kind == "appraisal"
        }
        wanted: list[tuple[PerformanceCycle, uuid.UUID, str, int]] = []
        for c in cycles.values():
            m = self.repo.member(company_id, c.id, me.id)
            if m is not None and not m.excluded and (c.config or {}).get("modules", {}).get("self"):
                wanted.append((c, me.id, "self", 0))
        for rr in self.repo.rater_rows_for(company_id, me.id):
            if rr.cycle_id in cycles and (cycles[rr.cycle_id].config or {}).get("modules", {}).get(
                "multi_rater"
            ):
                wanted.append((cycles[rr.cycle_id], rr.employee_id, "multi_rater", 0))
        for r in self.repo.reviewer_rows_for(company_id, me.id):
            if r.cycle_id in cycles:
                wanted.append((cycles[r.cycle_id], r.employee_id, "manager", r.level_order))
        emps = self.repo.employees_by_ids(company_id, (w[1] for w in wanted))
        rows = []
        for c, emp_id, ftype, level in wanted:
            member = self.repo.member(company_id, c.id, emp_id)
            if member is None or member.excluded:
                continue
            form = self.repo.form_by_author(company_id, c.id, emp_id, ftype, me.id, level)
            status = form.status if form else "not_started"
            key = self._period_key(ftype)
            rows.append(
                QueueRow(
                    cycle_id=c.id,
                    cycle_name=c.name,
                    employee_id=emp_id,
                    employee_name=_name(emps.get(emp_id)),
                    form_type=ftype,
                    level_order=level,
                    deadline=self._deadline(c, key),
                    status=status,
                    locked=status in ("not_started", "draft", "returned")
                    and self._locked_reason(c, key) is not None,
                    can_choose_raters=ftype == "self"
                    and bool((c.config or {}).get("modules", {}).get("multi_rater"))
                    and (c.config or {}).get("multi_rater", {}).get("selected_by")
                    != "manager_only",
                )
            )
        return sorted(rows, key=lambda r: (r.deadline or date.max, r.employee_name))

    def team_dashboard(
        self, company_id: uuid.UUID, actor: User, cycle_id: uuid.UUID | None
    ) -> TeamDashboardOut:
        """E: one dashboard, scoped to the people this person reviews in the cycle. A
        department head and a second-level reviewer get the same screen over their own span."""
        me = self.repo.employee_for_user(company_id, actor.id)
        running = [
            c
            for c in self.repo.list_cycles(company_id)
            if c.started_at is not None and c.kind == "appraisal"
        ]
        my_rows = self.repo.reviewer_rows_for(company_id, me.id) if me else []
        mine_cycles = [c for c in running if any(r.cycle_id == c.id for r in my_rows)]
        cycles_meta = [
            {"id": str(c.id), "name": c.name, "state": self._state(c)} for c in mine_cycles
        ]
        empty = TeamDashboardOut(
            cycle_id=None,
            cycle_name=None,
            cycles=cycles_meta,
            team_size=0,
            progress={"self_submitted": 0, "multi_rater_in": 0, "reviews_i_owe": 0, "published": 0},
            waiting_on_me={"reviews": 0, "multi_rater_selections": 0, "hikes": 0, "approvals": 0},
            overdue=[],
            spread=[],
            strip=[],
        )
        if me is None or not mine_cycles:
            return empty
        cycle = (
            next((c for c in mine_cycles if c.id == cycle_id), None) if cycle_id else mine_cycles[0]
        )
        if cycle is None:
            raise NotFoundError("Appraisal cycle not found.")
        cfg = cycle.config or {}
        span = {r.employee_id: r.level_order for r in my_rows if r.cycle_id == cycle.id}
        members = {
            m.employee_id: m
            for m in self.repo.members(company_id, cycle.id)
            if not m.excluded and m.employee_id in span
        }
        forms = [f for f in self.repo.forms(company_id, cycle.id) if f.employee_id in members]
        raters = [r for r in self.repo.raters(company_id, cycle.id) if r.employee_id in members]
        emps = self.repo.employees_by_ids(company_id, members)
        done = ("submitted", "pending_approval", "approved")
        today = utcnow().date()
        strip: list[TeamStripRow] = []
        owe = 0
        overdue: list[OverdueRow] = []
        my_scores: list[Decimal] = []
        self_end = self._deadline(cycle, "self")
        mgr_end = self._deadline(cycle, "manager")
        for emp_id, m in members.items():
            ef = [f for f in forms if f.employee_id == emp_id]
            self_form = next((f for f in ef if f.form_type == "self"), None)
            self_status = self_form.status if self_form else "not_started"
            mr_in = sum(1 for f in ef if f.form_type == "multi_rater" and f.status in done)
            mr_total = sum(1 for r in raters if r.employee_id == emp_id and r.status != "declined")
            mine = next(
                (
                    f
                    for f in ef
                    if f.form_type == "manager"
                    and f.author_employee_id == me.id
                    and f.level_order == span[emp_id]
                ),
                None,
            )
            my_status = mine.status if mine else "not_started"
            if my_status in ("not_started", "draft", "returned"):
                owe += 1
                if mgr_end is not None and today > mgr_end:
                    overdue.append(
                        OverdueRow(
                            employee_id=emp_id,
                            name=_name(emps.get(emp_id)),
                            activity="My review",
                            deadline=mgr_end,
                            extension_requested=False,
                        )
                    )
            elif mine is not None and mine.score is not None:
                my_scores.append(mine.score)
            if (
                cfg.get("modules", {}).get("self")
                and self_status not in done
                and self_end is not None
                and today > self_end
            ):
                overdue.append(
                    OverdueRow(
                        employee_id=emp_id,
                        name=_name(emps.get(emp_id)),
                        activity="Self appraisal",
                        deadline=self_end,
                        extension_requested=m.extension_requested_at is not None,
                    )
                )
            published = cycle.published_at is not None
            strip.append(
                TeamStripRow(
                    employee_id=emp_id,
                    name=_name(emps.get(emp_id)),
                    self_status=self_status,
                    multi_rater_in=mr_in,
                    multi_rater_total=mr_total,
                    my_review_status=my_status,
                    final_score=m.final_score if published else None,
                    band_name=m.band_name if published else None,
                    my_level=span[emp_id],
                )
            )
        bands = cfg.get("rating", {}).get("bands", [])
        counted = Counter(band_for(s, bands) for s in my_scores)
        spread = [{"band": b["name"], "count": counted.get(b["name"], 0)} for b in bands]
        if counted.get(None):
            spread.append({"band": "Outside every band", "count": counted[None]})
        level_one = [e for e, lv in span.items() if lv == 1 and e in members]
        hikes_waiting = sum(
            1
            for h in self.repo.hikes(company_id, cycle.id)
            if h.employee_id in level_one and h.status == "proposed" and h.proposed_by != actor.id
        )
        selections_waiting = 0
        if cfg.get("modules", {}).get("multi_rater"):
            mr_min = int(cfg.get("multi_rater", {}).get("min", 0))
            selections_waiting = sum(
                1
                for e in level_one
                if sum(1 for r in raters if r.employee_id == e and r.status != "declined") < mr_min
            )
        approvals = 0
        if actor.role in (UserRole.owner, UserRole.hr_admin):
            approvals = sum(
                1 for f in self.repo.forms(company_id, cycle.id) if f.status == "pending_approval"
            )
        return TeamDashboardOut(
            cycle_id=cycle.id,
            cycle_name=cycle.name,
            cycles=cycles_meta,
            team_size=len(members),
            progress={
                "self_submitted": sum(1 for s in strip if s.self_status in done),
                "multi_rater_in": sum(s.multi_rater_in for s in strip),
                "reviews_i_owe": owe,
                "published": len(members) if cycle.published_at else 0,
            },
            waiting_on_me={
                "reviews": owe,
                "multi_rater_selections": selections_waiting,
                "hikes": hikes_waiting,
                "approvals": approvals,
            },
            overdue=sorted(overdue, key=lambda o: (o.deadline, o.name)),
            spread=spread,
            strip=sorted(strip, key=lambda s: s.name),
        )

    def monitor(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> MonitorOut:
        """Screen 20: the whole cycle's progress, its bottleneck and who is late."""
        cycle = self._cycle(company_id, cycle_id)
        population, progress = self._progress(cycle)
        members = [m for m in self.repo.members(company_id, cycle_id) if not m.excluded]
        forms = self.repo.forms(company_id, cycle_id)
        emps = self.repo.employees_by_ids(company_id, (m.employee_id for m in members))
        done = ("submitted", "pending_approval", "approved")
        today = utcnow().date()
        overdue: list[OverdueRow] = []
        self_end = self._deadline(cycle, "self")
        mgr_end = self._deadline(cycle, "manager")
        modules = (cycle.config or {}).get("modules", {})
        for m in members:
            ef = [f for f in forms if f.employee_id == m.employee_id]
            if (
                modules.get("self")
                and self_end
                and today > self_end
                and not any(f.form_type == "self" and f.status in done for f in ef)
            ):
                overdue.append(
                    OverdueRow(
                        employee_id=m.employee_id,
                        name=_name(emps.get(m.employee_id)),
                        activity="Self appraisal",
                        deadline=self_end,
                        extension_requested=m.extension_requested_at is not None,
                    )
                )
            if modules.get("manager") and mgr_end and today > mgr_end and m.final_score is None:
                overdue.append(
                    OverdueRow(
                        employee_id=m.employee_id,
                        name=_name(emps.get(m.employee_id)),
                        activity="Manager review",
                        deadline=mgr_end,
                        extension_requested=False,
                    )
                )
        stages = [
            {
                "key": "self_submitted",
                "label": "Self appraisals submitted",
                "done": progress["self_submitted"],
                "of": population,
            },
            {
                "key": "reviews_complete",
                "label": "Reviews complete",
                "done": progress["reviews_complete"],
                "of": population,
            },
            {
                "key": "published",
                "label": "Published",
                "done": progress["published"],
                "of": population,
            },
        ]
        if modules.get("multi_rater"):
            total_raters = sum(
                1 for r in self.repo.raters(company_id, cycle_id) if r.status != "declined"
            )
            stages.insert(
                1,
                {
                    "key": "multi_rater_submitted",
                    "label": "Multi-rater reviews in",
                    "done": progress["multi_rater_submitted"],
                    "of": total_raters,
                },
            )
        return MonitorOut(cycle_id=cycle.id, population=population, stages=stages, overdue=overdue)

    # --- normalization and publish -----------------------------------------------------

    def normalization(self, company_id: uuid.UUID, cycle_id: uuid.UUID) -> list[NormalizationRow]:
        cycle = self._cycle(company_id, cycle_id)
        dist = {
            k: Decimal(str(v))
            for k, v in ((cycle.config or {}).get("normalization_distribution") or {}).items()
        }
        rated = [
            m for m in self.repo.members(company_id, cycle_id) if not m.excluded and m.band_name
        ]
        targets = normalization_targets(dist, len(rated))
        actual = Counter(m.band_name for m in rated)
        return [
            NormalizationRow(
                band_name=b,
                target_percent=p,
                target_count=targets[b],
                actual_count=actual.get(b, 0),
            )
            for b, p in dist.items()
        ]

    def normalize(
        self,
        company_id: uuid.UUID,
        cycle_id: uuid.UUID,
        employee_id: uuid.UUID,
        data: NormalizeIn,
        actor: User,
    ) -> list[NormalizationRow]:
        cycle = self._cycle(company_id, cycle_id)
        if not (cycle.config or {}).get("modules", {}).get("normalization"):
            raise ConflictError("Normalization is not part of this cycle.")
        if not SettingsService(self.db).value(company_id, "performance.normalization_on"):
            raise ConflictError("Normalization is turned off for this company.")
        if cycle.published_at is not None:
            raise ConflictError("Results are published and can no longer change (D5).")
        member = self.repo.member(company_id, cycle_id, employee_id)
        if member is None or member.excluded or member.band_name is None:
            raise NotFoundError("This employee has no final rating to move.")
        bands = {b["name"] for b in (cycle.config or {}).get("rating", {}).get("bands", [])}
        if data.band_name not in bands:
            raise ValidationError("Unknown band.", details={"field": "band_name"})
        before = member.band_name
        member.band_name = data.band_name
        self._audit(
            actor,
            "APPRAISAL_NORMALIZED",
            cycle,
            employee_id=str(employee_id),
            before=before,
            after=data.band_name,
            reason=data.reason.strip(),
        )
        self.db.commit()
        return self.normalization(company_id, cycle_id)

    def publish_due_cycles(self) -> int:
        """Package 25 (finding 21): run by the scheduler. A started cycle whose publish
        mode is automatic is published once its publish period has begun (company
        time). Without a publish period it waits (Submit refuses that case)."""
        published = 0
        now = utcnow()
        for cycle in self.repo.cycles_unpublished_started():
            cfg = cycle.config or {}
            if cfg.get("publish", {}).get("mode") != "automatic":
                continue
            p = (cycle.periods or {}).get("publish")
            if not p:
                continue
            today = local_date(now, company_timezone(self.db, cycle.company_id))
            if date.fromisoformat(p["start"]) > today:
                continue
            locked = self.repo.get_cycle_for_update(cycle.company_id, cycle.id)
            if locked is None or locked.published_at is not None:
                continue
            locked.published_at = now
            self._audit(None, "APPRAISAL_CYCLE_PUBLISHED", locked, automatic=True)
            self.db.commit()
            published += 1
        return published

    def publish(self, company_id: uuid.UUID, cycle_id: uuid.UUID, actor: User) -> CycleOut:
        cycle = self._cycle_for_update(company_id, cycle_id)
        if cycle.started_at is None:
            raise ConflictError("Start the cycle before publishing.")
        if cycle.published_at is not None:
            raise ConflictError("This cycle is already published.")
        cycle.published_at = utcnow()
        self._audit(actor, "APPRAISAL_CYCLE_PUBLISHED", cycle)
        self.db.commit()
        self.db.refresh(cycle)
        return self._out(cycle)
