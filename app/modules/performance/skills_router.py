"""Router for Skill Set (Package 12 Part D)."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.identity.models import User
from app.modules.performance.skills_service import (
    AssignSkillIn,
    DowngradeIn,
    EmployeeSkillOut,
    MatrixRowOut,
    SkillHistoryOut,
    SkillsService,
    UpgradeDecisionIn,
    UpgradeRequestIn,
    UpgradeRequestOut,
)

router = APIRouter(prefix="/performance/skills", tags=["performance-skills"])


@router.post("/assign", response_model=EmployeeSkillOut, status_code=status.HTTP_201_CREATED)
def assign_skill(
    data: AssignSkillIn,
    user: User = Depends(
        require_permission(
            "performance.assignment", PermissionLevel.operate, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    return SkillsService(db).assign_skill(user.company_id, data, user)


@router.post(
    "/{employee_skill_id}/upgrade",
    response_model=UpgradeRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def request_upgrade(
    employee_skill_id: uuid.UUID,
    data: UpgradeRequestIn,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.operate, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return SkillsService(db).request_upgrade(user.company_id, employee_skill_id, data, user)


@router.post("/upgrades/{request_id}/decide", response_model=EmployeeSkillOut)
def decide_upgrade(
    request_id: uuid.UUID,
    data: UpgradeDecisionIn,
    user: User = Depends(
        require_permission(
            "performance.assignment", PermissionLevel.operate, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    return SkillsService(db).decide_upgrade(user.company_id, request_id, data, user)


@router.post("/{employee_skill_id}/downgrade", response_model=EmployeeSkillOut)
def downgrade_skill(
    employee_skill_id: uuid.UUID,
    data: DowngradeIn,
    user: User = Depends(
        require_permission(
            "performance.assignment", PermissionLevel.operate, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    return SkillsService(db).downgrade_or_remove(user.company_id, employee_skill_id, data, user)


@router.get("/{employee_skill_id}/history", response_model=list[SkillHistoryOut])
def skill_history(
    employee_skill_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return SkillsService(db).history(user.company_id, employee_skill_id)


@router.get("/matrix", response_model=list[MatrixRowOut])
def skill_matrix(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return SkillsService(db).matrix(user.company_id)
