import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.identity.models import User
from app.modules.performance.models import (
    PerformanceCompetency,
    PerformanceKRA,
    PerformanceSkill,
    PotentialBand,
)

router = APIRouter(prefix="/performance", tags=["performance-eval-methods"])


class KRACreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    weightage: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)


class KRAOut(KRACreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    is_active: bool


class SkillCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    skill_level: str = Field(default="intermediate", max_length=50)
    weightage: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)


class SkillOut(SkillCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    is_active: bool


class CompetencyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    category: str = Field(default="core", max_length=100)


class CompetencyOut(CompetencyCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    is_active: bool


class PotentialBandIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    min_score: Decimal
    max_score: Decimal
    display_order: int = 0


class PotentialBandOut(PotentialBandIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


@router.get("/kras", response_model=list[KRAOut])
def list_kras(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return list(
        db.scalars(
            select(PerformanceKRA).where(
                PerformanceKRA.company_id == user.company_id,
                PerformanceKRA.deleted_at.is_(None),
            )
        ).all()
    )


@router.post("/kras", response_model=KRAOut, status_code=201)
def create_kra(
    data: KRACreate,
    user: User = Depends(
        require_permission(
            "performance.templates", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    row = PerformanceKRA(company_id=user.company_id, **data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/kras/{kra_id}")
def delete_kra(
    kra_id: uuid.UUID,
    user: User = Depends(
        require_permission(
            "performance.templates", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    row = db.scalar(
        select(PerformanceKRA).where(
            PerformanceKRA.id == kra_id,
            PerformanceKRA.company_id == user.company_id,
            PerformanceKRA.deleted_at.is_(None),
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="KRA not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.get("/skills", response_model=list[SkillOut])
def list_skills(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return list(
        db.scalars(
            select(PerformanceSkill).where(
                PerformanceSkill.company_id == user.company_id,
                PerformanceSkill.deleted_at.is_(None),
            )
        ).all()
    )


@router.post("/skills", response_model=SkillOut, status_code=201)
def create_skill(
    data: SkillCreate,
    user: User = Depends(
        require_permission(
            "performance.templates", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    row = PerformanceSkill(company_id=user.company_id, **data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/skills/{skill_id}")
def delete_skill(
    skill_id: uuid.UUID,
    user: User = Depends(
        require_permission(
            "performance.templates", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    row = db.scalar(
        select(PerformanceSkill).where(
            PerformanceSkill.id == skill_id,
            PerformanceSkill.company_id == user.company_id,
            PerformanceSkill.deleted_at.is_(None),
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.get("/competencies", response_model=list[CompetencyOut])
def list_competencies(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return list(
        db.scalars(
            select(PerformanceCompetency).where(
                PerformanceCompetency.company_id == user.company_id,
                PerformanceCompetency.deleted_at.is_(None),
            )
        ).all()
    )


@router.post("/competencies", response_model=CompetencyOut, status_code=201)
def create_competency(
    data: CompetencyCreate,
    user: User = Depends(
        require_permission(
            "performance.templates", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    row = PerformanceCompetency(company_id=user.company_id, **data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/competencies/{competency_id}")
def delete_competency(
    competency_id: uuid.UUID,
    user: User = Depends(
        require_permission(
            "performance.templates", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    row = db.scalar(
        select(PerformanceCompetency).where(
            PerformanceCompetency.id == competency_id,
            PerformanceCompetency.company_id == user.company_id,
            PerformanceCompetency.deleted_at.is_(None),
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Competency not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.get("/potential-bands", response_model=list[PotentialBandOut])
def list_potential_bands(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return list(
        db.scalars(
            select(PotentialBand)
            .where(
                PotentialBand.company_id == user.company_id,
                PotentialBand.deleted_at.is_(None),
            )
            .order_by(PotentialBand.display_order.asc())
        ).all()
    )


@router.put("/potential-bands", response_model=list[PotentialBandOut])
def replace_potential_bands(
    items: list[PotentialBandIn],
    user: User = Depends(
        require_permission(
            "performance.templates", PermissionLevel.configure, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    for old in db.scalars(
        select(PotentialBand).where(PotentialBand.company_id == user.company_id)
    ).all():
        db.delete(old)
    db.flush()
    created: list[PotentialBand] = []
    for item in items:
        row = PotentialBand(company_id=user.company_id, **item.model_dump())
        db.add(row)
        created.append(row)
    db.commit()
    for r in created:
        db.refresh(r)
    return created


@router.get("/nine-box")
def get_nine_box(
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    bands = list(
        db.scalars(
            select(PotentialBand)
            .where(
                PotentialBand.company_id == user.company_id,
                PotentialBand.deleted_at.is_(None),
            )
            .order_by(PotentialBand.display_order.asc())
        ).all()
    )
    return {
        "potential_bands": [{"id": str(b.id), "name": b.name} for b in bands],
        "boxes": [
            {"performance": p, "potential": pot, "count": 0}
            for p in ("Low", "Moderate", "High")
            for pot in ("Low", "Moderate", "High")
        ],
    }
