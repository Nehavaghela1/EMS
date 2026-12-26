import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.hr.asset_schemas import (
    AssetAssignmentResponse,
    AssetCreate,
    AssetFnfOverrideRequest,
    AssetIssueRequest,
    AssetResponse,
    AssetReturnRequest,
    AssetUpdate,
    AssetWaiveRequest,
)
from app.modules.hr.models import Asset, AssetAssignment, Employee
from app.modules.identity.models import User
from app.modules.platform.service import AuditService

# The statuses HR may set by hand. "assigned" is set only by Issue (package 25 phase 3).
MANUAL_ASSET_STATUSES = ("available", "damaged", "lost", "retired")
_EDITABLE_ASSET_FIELDS = (
    "asset_code",
    "name",
    "category_id",
    "purchase_date",
    "purchase_amount",
    "warranty_expiry",
    "condition",
    "status",
    "location_id",
    "notes",
)

_TWO_DP = Decimal("0.01")


def _q2(val: Decimal | None) -> Decimal | None:
    if val is None:
        return None
    return Decimal(val).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def effective_recovery_amount(a: AssetAssignment) -> Decimal:
    if a.waived:
        return Decimal("0.00")
    if a.fnf_override_amount is not None:
        return Decimal(a.fnf_override_amount).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    if a.recovery_amount is not None:
        return Decimal(a.recovery_amount).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    return Decimal("0.00")


class AssetService:
    def __init__(self, db: Session):
        self.db = db

    def _to_assignment_resp(
        self, a: AssetAssignment, asset: Asset | None = None
    ) -> AssetAssignmentResponse:
        resp = AssetAssignmentResponse.model_validate(a)
        if asset is not None:
            resp.asset_code = asset.asset_code
            resp.asset_name = asset.name
            resp.asset_category = asset.category
        resp.effective_recovery_amount = effective_recovery_amount(a)
        return resp

    def _asset_resp(self, company_id: uuid.UUID, asset: Asset) -> AssetResponse:
        from app.modules.hr.asset_lifecycle import AssetLifecycleService

        item = AssetResponse.model_validate(asset)
        item.category_name, item.valuation = AssetLifecycleService(self.db).values_of(
            company_id, [asset]
        )[asset.id]
        return item

    def list_assets(
        self,
        company_id: uuid.UUID,
        q: str | None = None,
        category: str | None = None,
        status_filter: str | None = None,
        location_id: uuid.UUID | None = None,
    ) -> list[AssetResponse]:
        stmt = select(Asset).where(
            Asset.company_id == company_id,
            Asset.deleted_at.is_(None),
        )
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(Asset.asset_code.ilike(like), Asset.name.ilike(like)))
        if category:
            stmt = stmt.where(Asset.category == category)
        if status_filter:
            stmt = stmt.where(Asset.status == status_filter)
        if location_id:
            stmt = stmt.where(Asset.location_id == location_id)
        stmt = stmt.order_by(Asset.created_at.desc())
        assets = list(self.db.scalars(stmt).all())

        open_map: dict[uuid.UUID, AssetAssignment] = {}
        if assets:
            asset_ids = [a.id for a in assets]
            open_rows = self.db.scalars(
                select(AssetAssignment).where(
                    AssetAssignment.company_id == company_id,
                    AssetAssignment.asset_id.in_(asset_ids),
                    AssetAssignment.returned_on.is_(None),
                    AssetAssignment.deleted_at.is_(None),
                )
            ).all()
            for row in open_rows:
                open_map[row.asset_id] = row

        from app.modules.hr.asset_lifecycle import AssetLifecycleService

        values = AssetLifecycleService(self.db).values_of(company_id, assets)
        result: list[AssetResponse] = []
        for asset in assets:
            item = AssetResponse.model_validate(asset)
            item.category_name, item.valuation = values[asset.id]
            open_row = open_map.get(asset.id)
            if open_row is not None:
                item.open_assignment = self._to_assignment_resp(open_row, asset)
            result.append(item)
        return result

    def get_asset(self, company_id: uuid.UUID, asset_id: uuid.UUID) -> Asset:
        asset = self.db.scalar(
            select(Asset).where(
                Asset.id == asset_id,
                Asset.company_id == company_id,
                Asset.deleted_at.is_(None),
            )
        )
        if asset is None:
            raise NotFoundError("Asset not found.")
        return asset

    def create_asset(self, company_id: uuid.UUID, data: AssetCreate) -> AssetResponse:
        from app.modules.hr.asset_lifecycle import AssetLifecycleService

        cat = AssetLifecycleService(self.db).resolve_category(
            company_id, data.category_id, data.category
        )
        asset = Asset(
            company_id=company_id,
            asset_code=data.asset_code.strip(),
            name=data.name.strip(),
            category=cat.name,
            category_id=cat.id,
            purchase_date=data.purchase_date,
            purchase_amount=_q2(data.purchase_amount),
            warranty_expiry=data.warranty_expiry,
            condition=data.condition,
            status="available",
            location_id=data.location_id,
            notes=data.notes,
        )
        self.db.add(asset)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("Asset code already exists in this company.") from exc
        self.db.refresh(asset)
        return self._asset_resp(company_id, asset)

    def update_asset(
        self,
        company_id: uuid.UUID,
        asset_id: uuid.UUID,
        data: AssetUpdate,
        actor: User | None = None,
    ) -> AssetResponse:
        """HR corrects an asset (package 25 phase 3). The status may be set by hand only to
        one of MANUAL_ASSET_STATUSES, and never while someone holds the asset: "assigned"
        comes from Issue, and a held asset goes back through Return. Audited by field name."""
        asset = self.get_asset(company_id, asset_id)
        if data.status is not None and data.status.strip() != asset.status:
            wanted = data.status.strip()
            if wanted not in MANUAL_ASSET_STATUSES:
                raise ValidationError(
                    "Status must be one of: " + ", ".join(MANUAL_ASSET_STATUSES) + "."
                )
            if asset.status == "assigned":
                raise ConflictError(
                    "This asset is with an employee. Take it back with Return first."
                )
        before = {f: getattr(asset, f) for f in _EDITABLE_ASSET_FIELDS}
        if data.category_id is not None or data.category is not None:
            from app.modules.hr.asset_lifecycle import AssetLifecycleService

            cat = AssetLifecycleService(self.db).resolve_category(
                company_id, data.category_id, data.category
            )
            asset.category, asset.category_id = cat.name, cat.id
        for field in (
            "asset_code",
            "name",
            "purchase_date",
            "warranty_expiry",
            "condition",
            "status",
            "location_id",
            "notes",
        ):
            val = getattr(data, field)
            if val is not None:
                setattr(asset, field, val.strip() if isinstance(val, str) else val)
        if data.purchase_amount is not None:
            asset.purchase_amount = _q2(data.purchase_amount)
        changed = sorted(f for f in _EDITABLE_ASSET_FIELDS if getattr(asset, f) != before[f])
        if changed:
            AuditService(self.db).record(
                company_id=company_id,
                actor=actor,
                action="ASSET_UPDATED",
                entity_type="asset",
                entity_id=asset.id,
                details={"fields": changed},
            )
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("Asset code already exists in this company.") from exc
        self.db.refresh(asset)
        return self._asset_resp(company_id, asset)

    def issue_asset(
        self,
        company_id: uuid.UUID,
        asset_id: uuid.UUID,
        data: AssetIssueRequest,
        actor_id: uuid.UUID,
        actor: User | None = None,
    ) -> AssetAssignmentResponse:
        asset = self.get_asset(company_id, asset_id)
        emp = self.db.scalar(
            select(Employee).where(
                Employee.id == data.employee_id,
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
            )
        )
        if emp is None:
            raise NotFoundError("Employee not found.")
        if actor is not None:
            from app.modules.hr.asset_lifecycle import AssetLifecycleService

            AssetLifecycleService(self.db).check_assign_reach(actor, emp)
        # A damaged, lost or retired asset is not handed out (package 25 phase 3): set it
        # back to available first. An assigned one fails below on the open assignment.
        if asset.status in ("damaged", "lost", "retired"):
            raise ConflictError(
                f"This asset is {asset.status}. Only an available asset can be assigned."
            )

        assignment = AssetAssignment(
            company_id=company_id,
            asset_id=asset.id,
            employee_id=emp.id,
            assigned_on=data.assigned_on or datetime.now(UTC).date(),
            assigned_by=actor_id,
            condition_out=data.condition_out,
            notes=data.notes,
        )
        self.db.add(assignment)
        asset.status = "assigned"
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("Asset already has an open assignment.") from exc
        self.db.refresh(assignment)
        return self._to_assignment_resp(assignment, asset)

    def _get_assignment(
        self, company_id: uuid.UUID, assignment_id: uuid.UUID
    ) -> tuple[AssetAssignment, Asset]:
        row = self.db.scalar(
            select(AssetAssignment).where(
                AssetAssignment.id == assignment_id,
                AssetAssignment.company_id == company_id,
                AssetAssignment.deleted_at.is_(None),
            )
        )
        if row is None:
            raise NotFoundError("Asset assignment not found.")
        asset = self.get_asset(company_id, row.asset_id)
        return row, asset

    def return_asset(
        self,
        company_id: uuid.UUID,
        assignment_id: uuid.UUID,
        data: AssetReturnRequest,
        actor_id: uuid.UUID,
        actor: User | None = None,
    ) -> AssetAssignmentResponse:
        assignment, asset = self._get_assignment(company_id, assignment_id)
        if actor is not None:
            from app.modules.hr.asset_lifecycle import AssetLifecycleService

            holder = self.db.get(Employee, assignment.employee_id)
            if holder is None:
                raise NotFoundError("Asset assignment not found.")
            AssetLifecycleService(self.db).check_assign_reach(actor, holder)
        assignment.returned_on = data.returned_on or datetime.now(UTC).date()
        assignment.outcome = data.outcome
        assignment.condition_in = data.condition_in or assignment.condition_out
        if data.recovery_amount is not None:
            assignment.recovery_amount = _q2(data.recovery_amount)
        if data.notes is not None:
            assignment.notes = data.notes
        asset.status = "lost" if data.outcome == "lost" else "available"
        if data.condition_in:
            asset.condition = data.condition_in
        self.db.commit()
        self.db.refresh(assignment)
        return self._to_assignment_resp(assignment, asset)

    def waive_assignment(
        self,
        company_id: uuid.UUID,
        assignment_id: uuid.UUID,
        data: AssetWaiveRequest,
        actor_id: uuid.UUID,
    ) -> AssetAssignmentResponse:
        assignment, asset = self._get_assignment(company_id, assignment_id)
        assignment.waived = True
        assignment.waived_by = actor_id
        assignment.waived_reason = data.reason.strip()
        if assignment.returned_on is None:
            assignment.returned_on = datetime.now(UTC).date()
        if assignment.outcome is None:
            assignment.outcome = "returned"
        assignment.recovery_amount = Decimal("0.00")
        asset.status = "available"
        AuditService(self.db).record(
            company_id=company_id,
            actor=None,
            action="asset_assignment.waive",
            entity_type="asset_assignment",
            entity_id=assignment.id,
            details={
                "asset_id": str(asset.id),
                "actor_id": str(actor_id),
                "reason": assignment.waived_reason,
            },
        )
        self.db.commit()
        self.db.refresh(assignment)
        return self._to_assignment_resp(assignment, asset)

    def override_fnf_recovery(
        self,
        company_id: uuid.UUID,
        assignment_id: uuid.UUID,
        data: AssetFnfOverrideRequest,
        actor_id: uuid.UUID,
    ) -> AssetAssignmentResponse:
        assignment, asset = self._get_assignment(company_id, assignment_id)
        old_val = effective_recovery_amount(assignment)
        new_val = _q2(data.recovery_amount) or Decimal("0.00")
        assignment.fnf_override_amount = new_val
        assignment.fnf_override_by = actor_id
        assignment.fnf_override_reason = data.reason.strip()
        AuditService(self.db).record(
            company_id=company_id,
            actor=None,
            action="asset_assignment.fnf_override",
            entity_type="asset_assignment",
            entity_id=assignment.id,
            details={
                "asset_id": str(asset.id),
                "actor_id": str(actor_id),
                "old_amount": str(old_val),
                "new_amount": str(new_val),
                "reason": assignment.fnf_override_reason,
            },
        )
        self.db.commit()
        self.db.refresh(assignment)
        return self._to_assignment_resp(assignment, asset)

    def list_my_assignments(self, actor: User) -> list[AssetAssignmentResponse]:
        """The items the signed-in person holds or held."""
        me = self.db.scalar(
            select(Employee).where(
                Employee.user_id == actor.id,
                Employee.company_id == actor.company_id,
                Employee.deleted_at.is_(None),
            )
        )
        if me is None:
            return []
        return self.list_employee_assignments(actor.company_id, me.id)

    def list_employee_assignments(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        open_only: bool = False,
    ) -> list[AssetAssignmentResponse]:
        stmt = (
            select(AssetAssignment, Asset)
            .join(Asset, Asset.id == AssetAssignment.asset_id)
            .where(
                AssetAssignment.company_id == company_id,
                AssetAssignment.employee_id == employee_id,
                AssetAssignment.deleted_at.is_(None),
                Asset.deleted_at.is_(None),
            )
        )
        if open_only:
            stmt = stmt.where(AssetAssignment.returned_on.is_(None))
        stmt = stmt.order_by(AssetAssignment.assigned_on.desc(), AssetAssignment.created_at.desc())
        rows = self.db.execute(stmt).all()
        return [self._to_assignment_resp(a, asset) for a, asset in rows]

    def suppress_checklist_item(
        self, company_id: uuid.UUID, item_id: uuid.UUID, department_id: uuid.UUID
    ) -> dict[str, str]:
        from app.modules.hr.models import DepartmentChecklistSuppression

        existing = self.db.scalar(
            select(DepartmentChecklistSuppression).where(
                DepartmentChecklistSuppression.company_id == company_id,
                DepartmentChecklistSuppression.department_id == department_id,
                DepartmentChecklistSuppression.checklist_item_id == item_id,
                DepartmentChecklistSuppression.deleted_at.is_(None),
            )
        )
        if existing is None:
            self.db.add(
                DepartmentChecklistSuppression(
                    company_id=company_id,
                    department_id=department_id,
                    checklist_item_id=item_id,
                )
            )
            self.db.commit()
        return {"status": "suppressed"}

    def unsuppress_checklist_item(
        self, company_id: uuid.UUID, item_id: uuid.UUID, department_id: uuid.UUID
    ) -> dict[str, str]:
        from app.modules.hr.models import DepartmentChecklistSuppression

        existing = self.db.scalar(
            select(DepartmentChecklistSuppression).where(
                DepartmentChecklistSuppression.company_id == company_id,
                DepartmentChecklistSuppression.department_id == department_id,
                DepartmentChecklistSuppression.checklist_item_id == item_id,
                DepartmentChecklistSuppression.deleted_at.is_(None),
            )
        )
        if existing is not None:
            self.db.delete(existing)
            self.db.commit()
        return {"status": "active"}

    def list_suppressed_checklist_items(
        self, company_id: uuid.UUID, department_id: uuid.UUID
    ) -> list[uuid.UUID]:
        from app.modules.hr.models import DepartmentChecklistSuppression

        rows = self.db.scalars(
            select(DepartmentChecklistSuppression.checklist_item_id).where(
                DepartmentChecklistSuppression.company_id == company_id,
                DepartmentChecklistSuppression.department_id == department_id,
                DepartmentChecklistSuppression.deleted_at.is_(None),
            )
        ).all()
        return list(rows)
