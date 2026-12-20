"""Approval delegation service and pure window/permission helpers (Package 18, S41)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.platform.models import ApprovalDelegation

APPROVAL_TYPE_PERMISSION: dict[str, str] = {
    "leave": "leave.requests",
    "attendance": "attendance.records",
    "expense": "payroll.reimbursements",
    "timesheet": "projects.timesheets",
}


def is_delegation_active_on(
    start_date: date,
    end_date: date,
    ended_early_at: datetime | None,
    check_date: date,
) -> bool:
    """Return True if a delegation is active on ``check_date`` (inclusive boundaries)."""
    if ended_early_at is not None:
        return False
    return start_date <= check_date <= end_date


def dates_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    """Return True if two inclusive date ranges overlap."""
    return start_a <= end_b and start_b <= end_a


def delegate_has_permission(
    delegate_grants: dict[str, Any],
    approval_type: str,
) -> bool:
    """Return True if the delegate holds approve/operate/configure on the delegated type."""
    if approval_type == "all":
        return any(
            _grant_allows_approval(delegate_grants.get(perm_key))
            for perm_key in APPROVAL_TYPE_PERMISSION.values()
        )
    perm_key = APPROVAL_TYPE_PERMISSION.get(approval_type)
    if not perm_key:
        return False
    return _grant_allows_approval(delegate_grants.get(perm_key))


def _grant_allows_approval(grant: Any) -> bool:
    if not grant or not isinstance(grant, dict):
        return False
    level = grant.get("level")
    return level in ("operate", "configure")


class DelegationService:
    """Manages manager approval delegations with tenant isolation and overlap checks."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_delegations(
        self,
        company_id: UUID,
        delegator_id: UUID | None = None,
    ) -> list[ApprovalDelegation]:
        stmt = select(ApprovalDelegation).where(ApprovalDelegation.company_id == company_id)
        if delegator_id is not None:
            stmt = stmt.where(ApprovalDelegation.delegator_id == delegator_id)
        stmt = stmt.order_by(ApprovalDelegation.start_date.desc())
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def create_delegation(
        self,
        *,
        company_id: UUID,
        delegator_id: UUID,
        delegate_id: UUID,
        approval_type: str,
        start_date: date,
        end_date: date,
        created_by: UUID,
        delegate_grants: dict[str, Any],
    ) -> ApprovalDelegation:
        if end_date < start_date:
            raise ValidationError("end_date must be on or after start_date")
        if delegator_id == delegate_id:
            raise ValidationError("Cannot delegate approvals to yourself")
        if approval_type != "all" and approval_type not in APPROVAL_TYPE_PERMISSION:
            raise ValidationError(f"Unsupported approval_type: {approval_type}")
        if not delegate_has_permission(delegate_grants, approval_type):
            raise ForbiddenError(
                "Delegate does not hold the required approval permission for this approval type"
            )

        existing = await self.list_delegations(company_id, delegator_id=delegator_id)
        for item in existing:
            if item.ended_early_at is not None:
                continue
            if item.approval_type in (approval_type, "all") or approval_type == "all":
                if dates_overlap(start_date, end_date, item.start_date, item.end_date):
                    raise ConflictError(
                        f"Overlaps with existing delegation {item.id} "
                        f"({item.start_date} to {item.end_date})"
                    )

        delegation = ApprovalDelegation(
            company_id=company_id,
            delegator_id=delegator_id,
            delegate_id=delegate_id,
            approval_type=approval_type,
            start_date=start_date,
            end_date=end_date,
            created_by=created_by,
        )
        self.db.add(delegation)
        await self.db.commit()
        await self.db.refresh(delegation)
        return delegation

    async def end_early(
        self,
        *,
        company_id: UUID,
        delegation_id: UUID,
    ) -> ApprovalDelegation:
        stmt = select(ApprovalDelegation).where(
            ApprovalDelegation.id == delegation_id,
            ApprovalDelegation.company_id == company_id,
        )
        result = await self.db.execute(stmt)
        delegation = result.scalar_one_or_none()
        if delegation is None:
            raise NotFoundError("Approval delegation not found")
        if delegation.ended_early_at is None:
            delegation.ended_early_at = datetime.now(UTC)
            await self.db.commit()
            await self.db.refresh(delegation)
        return delegation
