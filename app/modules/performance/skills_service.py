"""Skill Set service (Package 12 Part D): levels 1-4, upgrade approval, potential, matrix."""

import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.roles import HR_LEVEL_ROLES
from app.core.time import utcnow
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.identity.service import SettingsService
from app.modules.performance.models import (
    EmployeeSkill,
    PerformanceSkill,
    SkillLevelHistory,
    SkillUpgradeRequest,
)
from app.modules.platform.service import AuditService

PAISA = Decimal("0.01")
HUNDRED = Decimal("100")


def compute_potential_pct(levels: list[int]) -> Decimal:
    """Pure potential recalculation when skill levels change (Rule 13, mutation-tested).

    Each active skill has a max level of 4. Potential % = (sum(levels) / (4 * n)) * 100,
    rounded half-up to 2 decimal places. Returns 0.00 when there are no active skills.
    """
    if not levels:
        return Decimal("0.00")
    total = sum(levels)
    max_total = Decimal(4 * len(levels))
    return (Decimal(total) * HUNDRED / max_total).quantize(PAISA, rounding=ROUND_HALF_UP)


class AssignSkillIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    skill_id: uuid.UUID
    level: int = Field(default=1, ge=1, le=4)
    reason: str = Field(default="Initial assignment", min_length=1, max_length=500)


class EmployeeSkillOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    skill_id: uuid.UUID
    skill_name: str
    level: int
    is_active: bool
    potential_pct: Decimal


class UpgradeRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_level: int = Field(ge=2, le=4)
    document_url: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=3, max_length=2000)


class UpgradeDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]


class UpgradeRequestOut(BaseModel):
    id: uuid.UUID
    employee_skill_id: uuid.UUID
    from_level: int
    to_level: int
    document_url: str
    reason: str
    status: str
    reviewed_at: datetime | None


class DowngradeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=2000)


class SkillHistoryOut(BaseModel):
    id: uuid.UUID
    employee_skill_id: uuid.UUID
    from_level: int
    to_level: int
    action: str
    reason: str
    created_at: datetime


class MatrixRowOut(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    potential_pct: Decimal
    skills: dict[str, int]


class SkillsService:
    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    def _potential_for_employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Decimal:
        levels = list(
            self.db.scalars(
                select(EmployeeSkill.level).where(
                    EmployeeSkill.company_id == company_id,
                    EmployeeSkill.employee_id == employee_id,
                    EmployeeSkill.is_active.is_(True),
                )
            ).all()
        )
        return compute_potential_pct(levels)

    def assign_skill(
        self, company_id: uuid.UUID, data: AssignSkillIn, actor: User
    ) -> EmployeeSkillOut:
        skill = self.db.scalar(
            select(PerformanceSkill).where(
                PerformanceSkill.company_id == company_id, PerformanceSkill.id == data.skill_id
            )
        )
        if skill is None:
            raise NotFoundError("Skill not found.")
        emp = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id, Employee.id == data.employee_id
            )
        )
        if emp is None:
            raise NotFoundError("Employee not found.")

        es = EmployeeSkill(
            company_id=company_id,
            employee_id=data.employee_id,
            skill_id=data.skill_id,
            level=data.level,
            is_active=True,
        )
        self.db.add(es)
        self.db.flush()
        self.db.add(
            SkillLevelHistory(
                company_id=company_id,
                employee_skill_id=es.id,
                from_level=0,
                to_level=data.level,
                action="assigned",
                reason=data.reason.strip(),
                changed_by=actor.id,
            )
        )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SKILL_ASSIGNED",
            entity_type="employee_skill",
            entity_id=es.id,
            details={"level": data.level},
        )
        self.db.commit()
        self.db.refresh(es)
        return EmployeeSkillOut(
            id=es.id,
            employee_id=es.employee_id,
            skill_id=es.skill_id,
            skill_name=skill.name,
            level=es.level,
            is_active=es.is_active,
            potential_pct=self._potential_for_employee(company_id, es.employee_id),
        )

    def request_upgrade(
        self,
        company_id: uuid.UUID,
        employee_skill_id: uuid.UUID,
        data: UpgradeRequestIn,
        actor: User,
    ) -> UpgradeRequestOut:
        es = self.db.scalar(
            select(EmployeeSkill).where(
                EmployeeSkill.company_id == company_id,
                EmployeeSkill.id == employee_skill_id,
                EmployeeSkill.is_active.is_(True),
            )
        )
        if es is None:
            raise NotFoundError("Employee skill not found.")
        # Package 25, phase 2: a person asks to upgrade their own skill (the route is
        # scope ``own``); someone else's skill is not found. HR-level may ask for anyone.
        if actor.role not in HR_LEVEL_ROLES:
            me = self.db.scalar(
                select(Employee.id).where(
                    Employee.company_id == company_id, Employee.user_id == actor.id
                )
            )
            if me is None or me != es.employee_id:
                raise NotFoundError("Employee skill not found.")
        if data.to_level <= es.level:
            raise ValidationError("Requested level must be higher than current level.")
        needs_approval = bool(
            SettingsService(self.db).value(company_id, "performance.skill_upgrade_approval")
        )
        req = SkillUpgradeRequest(
            company_id=company_id,
            employee_skill_id=es.id,
            from_level=es.level,
            to_level=data.to_level,
            document_url=data.document_url.strip(),
            reason=data.reason.strip(),
            status="pending" if needs_approval else "approved",
        )
        if not needs_approval:
            # performance.skill_upgrade_approval off: the upgrade takes effect at once.
            req.reviewed_at = utcnow()
            self.db.add(
                SkillLevelHistory(
                    company_id=company_id,
                    employee_skill_id=es.id,
                    from_level=es.level,
                    to_level=data.to_level,
                    action="upgraded",
                    reason=req.reason,
                    changed_by=actor.id,
                )
            )
            es.level = data.to_level
        self.db.add(req)
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SKILL_UPGRADE_REQUESTED",
            entity_type="skill_upgrade_request",
            entity_id=req.id,
            details={"from": es.level, "to": data.to_level},
        )
        self.db.commit()
        self.db.refresh(req)
        return UpgradeRequestOut(
            id=req.id,
            employee_skill_id=req.employee_skill_id,
            from_level=req.from_level,
            to_level=req.to_level,
            document_url=req.document_url,
            reason=req.reason,
            status=req.status,
            reviewed_at=req.reviewed_at,
        )

    def decide_upgrade(
        self,
        company_id: uuid.UUID,
        request_id: uuid.UUID,
        data: UpgradeDecisionIn,
        actor: User,
    ) -> EmployeeSkillOut:
        req = self.db.scalar(
            select(SkillUpgradeRequest).where(
                SkillUpgradeRequest.company_id == company_id,
                SkillUpgradeRequest.id == request_id,
            )
        )
        if req is None:
            raise NotFoundError("Upgrade request not found.")
        if req.status != "pending":
            raise ConflictError("This upgrade request has already been decided.")
        es = self.db.scalar(
            select(EmployeeSkill).where(
                EmployeeSkill.company_id == company_id,
                EmployeeSkill.id == req.employee_skill_id,
            )
        )
        if es is None:
            raise NotFoundError("Employee skill not found.")
        req.status = data.decision
        req.reviewed_by = actor.id
        req.reviewed_at = utcnow()
        if data.decision == "approved":
            old_level = es.level
            es.level = req.to_level
            self.db.add(
                SkillLevelHistory(
                    company_id=company_id,
                    employee_skill_id=es.id,
                    from_level=old_level,
                    to_level=req.to_level,
                    action="upgraded",
                    reason=req.reason,
                    changed_by=actor.id,
                )
            )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SKILL_UPGRADE_DECIDED",
            entity_type="skill_upgrade_request",
            entity_id=req.id,
            details={"decision": data.decision},
        )
        self.db.commit()
        self.db.refresh(es)
        skill = self.db.scalar(select(PerformanceSkill).where(PerformanceSkill.id == es.skill_id))
        return EmployeeSkillOut(
            id=es.id,
            employee_id=es.employee_id,
            skill_id=es.skill_id,
            skill_name=skill.name if skill else "Unknown",
            level=es.level,
            is_active=es.is_active,
            potential_pct=self._potential_for_employee(company_id, es.employee_id),
        )

    def downgrade_or_remove(
        self,
        company_id: uuid.UUID,
        employee_skill_id: uuid.UUID,
        data: DowngradeIn,
        actor: User,
    ) -> EmployeeSkillOut:
        """Delete means downgrade: 4->3->2->1; at level 1 untags, keeping history."""
        es = self.db.scalar(
            select(EmployeeSkill).where(
                EmployeeSkill.company_id == company_id,
                EmployeeSkill.id == employee_skill_id,
                EmployeeSkill.is_active.is_(True),
            )
        )
        if es is None:
            raise NotFoundError("Employee skill not found.")
        old_level = es.level
        if old_level > 1:
            es.level = old_level - 1
            action = "downgraded"
            new_level = es.level
        else:
            es.is_active = False
            action = "untagged"
            new_level = 0
        self.db.add(
            SkillLevelHistory(
                company_id=company_id,
                employee_skill_id=es.id,
                from_level=old_level,
                to_level=new_level,
                action=action,
                reason=data.reason.strip(),
                changed_by=actor.id,
            )
        )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SKILL_DOWNGRADED",
            entity_type="employee_skill",
            entity_id=es.id,
            details={"from": old_level, "to": new_level, "action": action},
        )
        self.db.commit()
        self.db.refresh(es)
        skill = self.db.scalar(select(PerformanceSkill).where(PerformanceSkill.id == es.skill_id))
        return EmployeeSkillOut(
            id=es.id,
            employee_id=es.employee_id,
            skill_id=es.skill_id,
            skill_name=skill.name if skill else "Unknown",
            level=es.level,
            is_active=es.is_active,
            potential_pct=self._potential_for_employee(company_id, es.employee_id),
        )

    def history(self, company_id: uuid.UUID, employee_skill_id: uuid.UUID) -> list[SkillHistoryOut]:
        es = self.db.scalar(
            select(EmployeeSkill).where(
                EmployeeSkill.company_id == company_id,
                EmployeeSkill.id == employee_skill_id,
            )
        )
        if es is None:
            raise NotFoundError("Employee skill not found.")
        rows = self.db.scalars(
            select(SkillLevelHistory)
            .where(
                SkillLevelHistory.company_id == company_id,
                SkillLevelHistory.employee_skill_id == employee_skill_id,
            )
            .order_by(SkillLevelHistory.created_at.asc())
        ).all()
        return [
            SkillHistoryOut(
                id=r.id,
                employee_skill_id=r.employee_skill_id,
                from_level=r.from_level,
                to_level=r.to_level,
                action=r.action,
                reason=r.reason,
                created_at=r.created_at,
            )
            for r in rows
        ]

    def matrix(self, company_id: uuid.UUID) -> list[MatrixRowOut]:
        emps = self.db.scalars(
            select(Employee).where(Employee.company_id == company_id, Employee.is_active.is_(True))
        ).all()
        skills = {
            s.id: s.name
            for s in self.db.scalars(
                select(PerformanceSkill).where(PerformanceSkill.company_id == company_id)
            ).all()
        }
        rows = self.db.scalars(
            select(EmployeeSkill).where(
                EmployeeSkill.company_id == company_id, EmployeeSkill.is_active.is_(True)
            )
        ).all()
        by_emp: dict[uuid.UUID, dict[str, int]] = {}
        for r in rows:
            by_emp.setdefault(r.employee_id, {})[skills.get(r.skill_id, str(r.skill_id))] = r.level
        out: list[MatrixRowOut] = []
        for e in emps:
            emp_skills = by_emp.get(e.id, {})
            out.append(
                MatrixRowOut(
                    employee_id=e.id,
                    employee_name=f"{e.first_name} {e.last_name or ''}".strip(),
                    potential_pct=compute_potential_pct(list(emp_skills.values())),
                    skills=emp_skills,
                )
            )
        return out
