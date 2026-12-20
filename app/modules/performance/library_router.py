"""Shared Performance Library Router (Package 12 Part E: KRA, Skill Set, Competency)."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.identity.models import User
from app.modules.performance.library_schemas import (
    LibraryBulkImportIn,
    LibraryItemCreate,
    LibraryItemOut,
    LibraryKind,
    TagCriteriaIn,
    TagRuleOut,
)
from app.modules.performance.library_service import PerformanceLibraryService

router = APIRouter(prefix="/performance/libraries", tags=["performance-library"])


@router.get("/{kind}", response_model=list[LibraryItemOut])
def list_library_items(
    kind: LibraryKind,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return PerformanceLibraryService(db).list_items(user.company_id, kind)


@router.post("/{kind}", response_model=LibraryItemOut, status_code=status.HTTP_201_CREATED)
def create_library_item(
    kind: LibraryKind,
    data: LibraryItemCreate,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return PerformanceLibraryService(db).create_item(user.company_id, kind, data, user)


@router.post(
    "/{kind}/import", response_model=list[LibraryItemOut], status_code=status.HTTP_201_CREATED
)
def bulk_import_library_items(
    kind: LibraryKind,
    data: LibraryBulkImportIn,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return PerformanceLibraryService(db).bulk_import(user.company_id, kind, data, user)


@router.post(
    "/{kind}/{item_id}/tag", response_model=TagRuleOut, status_code=status.HTTP_201_CREATED
)
def tag_library_item(
    kind: LibraryKind,
    item_id: uuid.UUID,
    data: TagCriteriaIn,
    user: User = Depends(
        require_permission("performance.cycles", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return PerformanceLibraryService(db).tag_item(user.company_id, kind, item_id, data, user)


@router.get("/{kind}/for-employee/{employee_id}", response_model=list[LibraryItemOut])
def items_for_employee(
    kind: LibraryKind,
    employee_id: uuid.UUID,
    user: User = Depends(
        require_permission("performance.reviews", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return PerformanceLibraryService(db).items_for_employee(user.company_id, kind, employee_id)
