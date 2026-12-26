"""Package 6: asset categories, depreciation, and the return and damage flow.

Business rules only. Queries live in ``asset_repository``; the service owns every commit.

Flow (prompt section 5):
  employee submits a return to a head they choose (photos, condition note)
  -> that head approves (received) or rejects (reason required); either may record damage
  -> damage goes to whoever holds ``hr.asset_damage_recovery``: charge (the proposal is the
     depreciated value; a different amount needs a reason) or, with ``hr.asset_waive``, waive
  -> a charge is recovered by salary deduction (a pending payroll adjustment in the next open
     month; payroll owns it from there) or, for someone leaving, in the F&F statement.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.permission_catalogue import PermissionScope
from app.core.permissions import effective_permission
from app.core.time import utcnow
from app.core.timezone import company_today
from app.modules.hr.asset_repository import AssetLifecycleRepository
from app.modules.hr.asset_schemas import (
    AssetCategoryIn,
    AssetCategoryOut,
    AssetDamageCase,
    AssetDamageCharge,
    AssetDamageOut,
    AssetDamageWaive,
    AssetHandler,
    AssetHead,
    AssetPhotoOut,
    AssetReturnOut,
    AssetValuation,
    DefectLevel,
)
from app.modules.hr.models import (
    Asset,
    AssetAssignment,
    AssetCategory,
    AssetDamage,
    AssetPhoto,
    AssetReturn,
    Employee,
    ResignationStatus,
)
from app.modules.identity.models import User
from app.modules.platform.service import AuditService

_CENT = Decimal("0.01")
_HUNDRED = Decimal("100")
_MONTHS_A_YEAR = Decimal("12")
PHOTO_TYPES = ("jpg", "jpeg", "png")


def _money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def months_between(start: date, end: date) -> int:
    """Whole calendar months from ``start`` to ``end`` (0 if ``end`` is earlier)."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return max(months, 0)


def valuation(
    purchase_amount: Decimal | None,
    purchase_date: date | None,
    rate_percent: Decimal | None,
    today: date,
    useful_life_months: int | None = None,
) -> AssetValuation:
    """Straight-line, floored at zero, half-up to the cent: by a useful life, purchase x
    (1 - months / life); otherwise by a yearly rate, purchase x (1 - rate x years). A
    category holds one or the other (package 25, finding 9). With neither, or no
    purchase date, the item is worth its purchase amount."""
    months = months_between(purchase_date, today) if purchase_date else None
    if purchase_amount is None:
        current = None
    elif useful_life_months and months is not None:
        factor = Decimal(1) - Decimal(months) / Decimal(useful_life_months)
        current = _money(max(Decimal(purchase_amount) * factor, Decimal(0)))
    elif rate_percent is None or months is None:
        current = _money(Decimal(purchase_amount))
    else:
        years = Decimal(months) / _MONTHS_A_YEAR
        factor = Decimal(1) - (Decimal(rate_percent) / _HUNDRED) * years
        current = _money(max(Decimal(purchase_amount) * factor, Decimal(0)))
    return AssetValuation(
        purchase_amount=_money(Decimal(purchase_amount)) if purchase_amount is not None else None,
        current_value=current,
        depreciation_rate_percent=rate_percent,
        useful_life_months=useful_life_months,
        rate_set=rate_percent is not None or bool(useful_life_months),
        months_elapsed=months,
    )


def proposed_recovery(basis: str, percent: str, value: AssetValuation) -> Decimal:
    """Package 23 (box 14): the recovery proposed for a damaged asset, from the company's
    ``assets.recovery_basis`` and ``assets.recovery_percent``. Half-up to the cent."""
    if basis == "none":
        return Decimal("0.00")
    amount = value.purchase_amount if basis == "purchase_cost" else value.current_value
    return _money(Decimal(amount or 0) * Decimal(percent) / _HUNDRED)


def is_leaving(emp: Employee) -> bool:
    """In a notice period: an approved exit whose settlement is not released."""
    return emp.resignation_status == ResignationStatus.approved and emp.fnf_settled_at is None


@dataclass
class Photo:
    name: str
    data: bytes


class AssetLifecycleService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = AssetLifecycleRepository(db)
        self.audit = AuditService(db)

    # ---- categories -------------------------------------------------------------

    def list_categories(self, company_id: uuid.UUID) -> list[AssetCategoryOut]:
        counts = self.repo.category_counts(company_id)
        out = []
        for c in self.repo.categories(company_id):
            item = AssetCategoryOut.model_validate(c)
            item.asset_count = counts.get(c.id, 0)
            out.append(item)
        return out

    def save_category(
        self, actor: User, data: AssetCategoryIn, category_id: uuid.UUID | None = None
    ) -> AssetCategoryOut:
        if category_id is None:
            row = AssetCategory(company_id=actor.company_id)
        else:
            found = self.repo.category(actor.company_id, category_id)
            if found is None:
                raise NotFoundError("Asset category not found.")
            row = found
        same_name = self.repo.category_by_name(actor.company_id, data.name)
        if same_name is not None and same_name.id != row.id:
            raise ConflictError(f'A category named "{data.name.strip()}" already exists.')
        row.name = data.name.strip()
        row.code = data.code.strip().upper()
        row.depreciation_rate_percent = data.depreciation_rate_percent
        row.useful_life_months = data.useful_life_months
        row.is_active = data.is_active
        if category_id is None:
            self.repo.add(row)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="asset_category.saved",
            entity_type="asset_category",
            entity_id=row.id,
            details={"code": row.code, "rate": str(row.depreciation_rate_percent)},
        )
        try:
            self.db.commit()
        except Exception as exc:  # unique code
            self.db.rollback()
            raise ConflictError(f'A category with code "{row.code}" already exists.') from exc
        return AssetCategoryOut.model_validate(row)

    def resolve_category(
        self, company_id: uuid.UUID, category_id: uuid.UUID | None, name: str | None
    ) -> AssetCategory:
        """The category a create or update names: by id, or by its name (old callers)."""
        if category_id is not None:
            found = self.repo.category(company_id, category_id)
            if found is None:
                raise NotFoundError("Asset category not found.")
            return found
        if name:
            found = self.repo.category_by_name(company_id, name)
            if found is not None:
                return found
            # An old caller still sending free text gets a category record, as the
            # migration backfill does for existing rows (one per distinct string).
            return self._category_from_name(company_id, name.strip())
        raise ValidationError("Choose a category.", details={"field": "category_id"})

    def _category_from_name(self, company_id: uuid.UUID, name: str) -> AssetCategory:
        base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:24].upper() or "CATEGORY"
        taken = {c.code for c in self.repo.categories(company_id)}
        code, k = base, 1
        while code in taken:
            k += 1
            code = f"{base}_{k}"
        return self.repo.add(AssetCategory(company_id=company_id, name=name, code=code))

    def _settings(self, company_id: uuid.UUID) -> dict[str, Any]:
        from app.modules.identity.service import SettingsService

        return SettingsService(self.db).values(company_id)

    def value_of(self, company_id: uuid.UUID, asset: Asset) -> AssetValuation:
        cat = self.repo.category(company_id, asset.category_id) if asset.category_id else None
        return valuation(
            asset.purchase_amount,
            asset.purchase_date,
            cat.depreciation_rate_percent if cat else None,
            company_today(self.db, company_id),
            cat.useful_life_months if cat else None,
        )

    def values_of(
        self, company_id: uuid.UUID, assets: list[Asset]
    ) -> dict[uuid.UUID, tuple[str | None, AssetValuation]]:
        cats = self.repo.categories_by_id(
            company_id, {a.category_id for a in assets if a.category_id is not None}
        )
        today = company_today(self.db, company_id)
        out: dict[uuid.UUID, tuple[str | None, AssetValuation]] = {}
        for a in assets:
            cat = cats.get(a.category_id) if a.category_id else None
            out[a.id] = (
                cat.name if cat else None,
                valuation(
                    a.purchase_amount,
                    a.purchase_date,
                    cat.depreciation_rate_percent if cat else None,
                    today,
                    cat.useful_life_months if cat else None,
                ),
            )
        return out

    # ---- who may assign -----------------------------------------------------------

    def check_assign_reach(self, actor: User, employee: Employee) -> None:
        """hr.asset_assign at company scope reaches everyone; at team scope only the
        actor's reporting line. Anyone outside the reach gets 404 (missing and not allowed
        look the same)."""
        from app.core.approval_authority import can_approve_for

        grant = effective_permission(
            self.db, company_id=actor.company_id, role=actor.role, key="hr.asset_assign"
        )
        if grant.scope == PermissionScope.company:
            return
        try:
            can_approve_for(self.db, actor, employee)
        except ForbiddenError as exc:
            raise NotFoundError("Employee not found.") from exc

    # ---- returns ----------------------------------------------------------------

    def heads(self, company_id: uuid.UUID) -> list[AssetHead]:
        name = _name_formatter(self.db, company_id)
        return [
            AssetHead(employee_id=e.id, name=name(e), department_name=dept)
            for e, dept in self.repo.heads(company_id)
        ]

    def _me(self, actor: User) -> Employee:
        me = self.repo.employee_for_user(actor.company_id, actor.id)
        if me is None:
            raise NotFoundError("Your employee record was not found.")
        return me

    def submit_return(
        self,
        actor: User,
        assignment_id: uuid.UUID,
        head_id: uuid.UUID,
        condition_note: str | None,
        photos: list[Photo],
    ) -> AssetReturnOut:
        me = self._me(actor)
        assignment = self.repo.assignment(actor.company_id, assignment_id)
        if assignment is None or assignment.employee_id != me.id:
            raise NotFoundError("Asset assignment not found.")
        if assignment.returned_on is not None:
            raise ConflictError("This item is already returned.")
        if self.repo.open_return(actor.company_id, assignment.id) is not None:
            raise ConflictError("This item is already submitted and waiting for the head.")
        if head_id not in {h.employee_id for h in self.heads(actor.company_id)}:
            raise ValidationError(
                "Choose a department head to hand the item to.", details={"field": "head_id"}
            )
        if head_id == me.id:
            raise ValidationError(
                "Hand the item to another head, not to yourself.", details={"field": "head_id"}
            )
        _check_photos(photos)
        if not photos and self._settings(actor.company_id)["assets.return_photos"] == "required":
            raise ValidationError(
                "Attach at least one photo of the item.", details={"field": "photos"}
            )
        ret = self.repo.add(
            AssetReturn(
                company_id=actor.company_id,
                assignment_id=assignment.id,
                submitted_by=me.id,
                submitted_to_head=head_id,
                submitted_at=utcnow(),
                condition_note=(condition_note or "").strip() or None,
                status="submitted",
            )
        )
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="asset_return.submitted",
            entity_type="asset_return",
            entity_id=ret.id,
            details={"assignment_id": str(assignment.id), "head_id": str(head_id)},
        )
        self.db.commit()
        self._store_photos(actor, ret, "submission", photos)
        return self.return_out(actor.company_id, ret)

    def respond(
        self,
        actor: User,
        return_id: uuid.UUID,
        approve: bool,
        reason: str | None,
        photos: list[Photo],
        defect_level: DefectLevel | None,
        damage_detail: str | None,
        damage_photos: list[Photo],
    ) -> AssetReturnOut:
        me = self._me(actor)
        ret = self.repo.get_return(actor.company_id, return_id)
        if ret is None or ret.submitted_to_head != me.id:
            raise NotFoundError("Asset return not found.")
        if ret.status != "submitted":
            raise ConflictError("This return is already answered.")
        reason = (reason or "").strip() or None
        if not approve and reason is None:
            raise ValidationError(
                "A reason is required to reject a return.", details={"field": "reason"}
            )
        damaged = defect_level is not None
        detail = (damage_detail or "").strip()
        if damaged and not detail:
            raise ValidationError("Describe the damage.", details={"field": "damage_detail"})
        if not damaged and (detail or damage_photos):
            raise ValidationError(
                "Choose the defect level for the damage.", details={"field": "defect_level"}
            )
        _check_photos(photos)
        _check_photos(damage_photos)

        assignment = self.repo.assignment(actor.company_id, ret.assignment_id)
        asset = self.repo.asset(actor.company_id, assignment.asset_id) if assignment else None
        if assignment is None or asset is None:
            raise NotFoundError("Asset return not found.")

        ret.status = "approved" if approve else "rejected"
        ret.responded_by = actor.id
        ret.responded_at = utcnow()
        ret.response_reason = reason
        if approve:
            assignment.returned_on = company_today(self.db, actor.company_id)
            assignment.outcome = "damaged" if damaged else "returned"
            assignment.condition_in = defect_level or "good"
            asset.status = "damaged" if damaged else "available"
        if defect_level is not None:
            valued = self.value_of(actor.company_id, asset)
            value = valued.current_value or Decimal("0.00")
            settings = self._settings(actor.company_id)
            self.repo.add(
                AssetDamage(
                    company_id=actor.company_id,
                    return_id=ret.id,
                    defect_level=defect_level,
                    detail=detail,
                    assessed_value=value,
                    proposed_recovery=proposed_recovery(
                        settings["assets.recovery_basis"],
                        settings["assets.recovery_percent"],
                        valued,
                    ),
                )
            )
            asset.condition = defect_level
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="asset_return.approved" if approve else "asset_return.rejected",
            entity_type="asset_return",
            entity_id=ret.id,
            details={"damaged": damaged, "reason": reason},
        )
        self.db.commit()
        self._store_photos(actor, ret, "approval" if approve else "rejection", photos)
        self._store_photos(actor, ret, "damage", damage_photos)
        return self.return_out(actor.company_id, ret)

    def returns_to_me(self, actor: User, status: str | None) -> list[AssetReturnOut]:
        me = self._me(actor)
        return [
            self.return_out(actor.company_id, r)
            for r in self.repo.returns_to_head(actor.company_id, me.id, status)
        ]

    def my_returns(self, actor: User, assignment_ids: list[uuid.UUID]) -> list[AssetReturnOut]:
        return [
            self.return_out(actor.company_id, r)
            for r in self.repo.returns_for_assignments(actor.company_id, assignment_ids)
        ]

    def return_out(self, company_id: uuid.UUID, ret: AssetReturn) -> AssetReturnOut:
        out = AssetReturnOut.model_validate(ret)
        submitter = self.repo.employee(company_id, ret.submitted_by)
        if submitter is not None:
            out.submitted_by_name = _name_formatter(self.db, company_id)(submitter)
        assignment = self.repo.assignment(company_id, ret.assignment_id)
        asset = self.repo.asset(company_id, assignment.asset_id) if assignment else None
        if asset is not None:
            out.asset_id, out.asset_code, out.asset_name = asset.id, asset.asset_code, asset.name
        out.photos = [
            AssetPhotoOut.model_validate(p) for p in self.repo.photos(company_id, [ret.id])
        ]
        damage = self.repo.damage_for_returns(company_id, [ret.id]).get(ret.id)
        out.damage = AssetDamageOut.model_validate(damage) if damage else None
        return out

    # ---- the value decision (5.4) -------------------------------------------------------

    def damage_cases(self, company_id: uuid.UUID, open_only: bool) -> list[AssetDamageCase]:
        return [self._case(company_id, d) for d in self.repo.damages(company_id, open_only)]

    def damage_case(self, company_id: uuid.UUID, damage_id: uuid.UUID) -> AssetDamageCase:
        damage = self.repo.get_damage(company_id, damage_id)
        if damage is None:
            raise NotFoundError("Damage record not found.")
        return self._case(company_id, damage)

    def _parts(
        self, company_id: uuid.UUID, damage: AssetDamage
    ) -> tuple[AssetReturn, AssetAssignment, Asset, Employee]:
        ret = self.repo.get_return(company_id, damage.return_id)
        assignment = self.repo.assignment(company_id, ret.assignment_id) if ret else None
        asset = self.repo.asset(company_id, assignment.asset_id) if assignment else None
        emp = self.repo.employee(company_id, assignment.employee_id) if assignment else None
        if ret is None or assignment is None or asset is None or emp is None:
            raise NotFoundError("Damage record not found.")
        return ret, assignment, asset, emp

    def _case(self, company_id: uuid.UUID, damage: AssetDamage) -> AssetDamageCase:
        ret, _, asset, emp = self._parts(company_id, damage)
        name = _name_formatter(self.db, company_id)
        return AssetDamageCase(
            damage=AssetDamageOut.model_validate(damage),
            ret=self.return_out(company_id, ret),
            asset_id=asset.id,
            asset_code=asset.asset_code,
            asset_name=asset.name,
            employee_id=emp.id,
            employee_name=name(emp),
            leaving=is_leaving(emp),
            valuation=self.value_of(company_id, asset),
            handlers=[
                AssetHandler(
                    employee_id=e.id,
                    name=name(e),
                    assigned_on=a.assigned_on,
                    returned_on=a.returned_on,
                )
                for a, e in self.repo.handlers(company_id, asset.id)
            ],
        )

    def _undecided(self, actor: User, damage_id: uuid.UUID) -> AssetDamage:
        damage = self.repo.get_damage(actor.company_id, damage_id)
        if damage is None:
            raise NotFoundError("Damage record not found.")
        if damage.decided_at is not None:
            raise ConflictError("This damage is already decided.")
        return damage

    @staticmethod
    def _close(assignment: AssetAssignment, today: date) -> None:
        if assignment.returned_on is None:
            assignment.returned_on = today
        assignment.outcome = "damaged"

    def charge(self, actor: User, damage_id: uuid.UUID, data: AssetDamageCharge) -> AssetDamageCase:
        damage = self._undecided(actor, damage_id)
        _, assignment, asset, emp = self._parts(actor.company_id, damage)
        proposed = Decimal(damage.proposed_recovery)
        final = _money(data.amount) if data.amount is not None else proposed
        reason = (data.reason or "").strip() or None
        if final <= 0:
            raise ValidationError(
                "Nothing to recover: waive it instead.", details={"field": "amount"}
            )
        if final != proposed and reason is None:
            raise ValidationError(
                f"Give a reason for recovering {final} instead of the proposed {proposed}.",
                details={"field": "reason"},
            )
        leaving = is_leaving(emp)
        if leaving and data.recovery_mode == "salary_deduction":
            raise ValidationError(
                "This person is leaving: recover it in the full and final settlement.",
                details={"field": "recovery_mode"},
            )
        if not leaving and data.recovery_mode == "fnf":
            raise ValidationError(
                "This person is not leaving: recover it as a salary deduction.",
                details={"field": "recovery_mode"},
            )
        today = company_today(self.db, actor.company_id)
        if final != proposed:
            damage.override_by = actor.id
            damage.override_reason = reason
        damage.final_recovery = final
        damage.recovery_mode = data.recovery_mode
        damage.decided_by = actor.id
        damage.decided_at = utcnow()
        self._close(assignment, today)
        if data.recovery_mode == "fnf":
            # The F&F statement sums every assignment's recovery (effective_recovery_amount).
            assignment.recovery_amount = final
        else:
            damage.payroll_adjustment_id = self._salary_deduction(
                actor, emp, asset, final, today, damage.id
            )
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="asset_damage.charged",
            entity_type="asset_damage",
            entity_id=damage.id,
            details={
                "proposed": str(proposed),
                "final": str(final),
                "reason": reason,
                "mode": data.recovery_mode,
            },
        )
        self.db.commit()
        return self._case(actor.company_id, damage)

    def waive(self, actor: User, damage_id: uuid.UUID, data: AssetDamageWaive) -> AssetDamageCase:
        damage = self._undecided(actor, damage_id)
        _, assignment, asset, _ = self._parts(actor.company_id, damage)
        reason = data.reason.strip()
        if not reason:
            raise ValidationError("A reason is required to waive.", details={"field": "reason"})
        damage.final_recovery = Decimal("0.00")
        damage.recovery_mode = "waived"
        damage.decided_by = actor.id
        damage.decided_at = utcnow()
        assignment.waived = True
        assignment.waived_by = actor.id
        assignment.waived_reason = reason
        assignment.recovery_amount = Decimal("0.00")
        self._close(assignment, company_today(self.db, actor.company_id))
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="asset_damage.waived",
            entity_type="asset_damage",
            entity_id=damage.id,
            details={"asset_id": str(asset.id), "reason": reason},
        )
        self.db.commit()
        return self._case(actor.company_id, damage)

    def _salary_deduction(
        self,
        actor: User,
        emp: Employee,
        asset: Asset,
        amount: Decimal,
        today: date,
        damage_id: uuid.UUID,
    ) -> uuid.UUID | None:
        """Writes the recovery into the next pay run as a pending deduction; payroll owns
        it from here (carry forward, part payment and override are payroll's).

        Package 23 (box 14): with ``assets.salary_recovery_instalments`` above one, the
        amount becomes one of payroll's recovery plans (package 8) instead, taken month
        by month and never below the take-home floor. Returns the adjustment's id, or
        None for a plan (the plan's origin is this damage case)."""
        from app.modules.payroll.models import PayrollAdjustment, PayrollRunStatus
        from app.modules.payroll.payrun_steps_service import PayrunStepsService
        from app.modules.payroll.repository import PayrollRunRepository

        instalments = int(self._settings(actor.company_id)["assets.salary_recovery_instalments"])
        if instalments > 1:
            PayrunStepsService(self.db).build_recovery(
                actor.company_id,
                emp.id,
                "asset_damage",
                str(damage_id),
                amount,
                instalments,
                comment=f"Asset recovery: {asset.asset_code} {asset.name}"[:200],
                actor_id=actor.id,
            )
            return None

        runs = PayrollRunRepository(self.db)
        year, month = today.year, today.month
        while True:
            run = runs.get_regular_run(actor.company_id, month, year)
            if run is None or run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
                break
            month, year = (1, year + 1) if month == 12 else (month + 1, year)
        label = f"Asset recovery: {asset.asset_code} {asset.name}"[:100]
        row = PayrollAdjustment(
            company_id=actor.company_id,
            employee_id=emp.id,
            month=date(year, month, 1),
            kind="deduction",
            category="recovery",
            label=label,
            amount=amount,
            taxable=False,
            status="pending",
            created_by=actor.id,
        )
        self.db.add(row)
        self.db.flush()
        return row.id

    # ---- photos -----------------------------------------------------------------

    def _store_photos(self, actor: User, ret: AssetReturn, stage: str, photos: list[Photo]) -> None:
        if not photos:
            return
        from app.modules.platform.service import FileService

        files = FileService(self.db)
        for p in photos:
            stored = files.upload_file(
                actor.company_id, actor.id, p.name, "image", p.data, actor=actor
            )
            self.db.add(
                AssetPhoto(
                    company_id=actor.company_id,
                    return_id=ret.id,
                    stage=stage,
                    file_url=f"/files/{stored.id}/url",
                    uploaded_by=actor.id,
                    uploaded_at=utcnow(),
                )
            )
        self.db.commit()


def _check_photos(photos: list[Photo]) -> None:
    from app.core.upload_validation import validate_document_upload

    for p in photos:
        _, ext, _ = validate_document_upload(p.name, p.data)
        if ext not in PHOTO_TYPES:
            raise ValidationError(
                f'"{p.name}" is not a photograph. Use JPG or PNG.', details={"field": "photos"}
            )


def _name_formatter(db: Session, company_id: uuid.UUID):  # type: ignore[no-untyped-def]
    from app.core.locale import company_name_formatter

    return company_name_formatter(db, company_id)
