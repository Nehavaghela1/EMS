import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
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
from app.modules.hr.asset_service import AssetService
from app.modules.identity.models import User

router = APIRouter(prefix="/assets", tags=["assets"])


@router.get("", response_model=list[AssetResponse])
def list_assets(
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    location_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).list_assets(
        user.company_id, q=q, category=category, status_filter=status, location_id=location_id
    )


@router.post("", response_model=AssetResponse, status_code=201)
def create_asset(
    data: AssetCreate,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).create_asset(user.company_id, data)


@router.put("/{asset_id}", response_model=AssetResponse)
def update_asset(
    asset_id: uuid.UUID,
    data: AssetUpdate,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).update_asset(user.company_id, asset_id, data)


@router.post("/{asset_id}/issue", response_model=AssetAssignmentResponse, status_code=201)
def issue_asset(
    asset_id: uuid.UUID,
    data: AssetIssueRequest,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).issue_asset(user.company_id, asset_id, data, user.id)


@router.post("/assignments/{assignment_id}/return", response_model=AssetAssignmentResponse)
def return_asset(
    assignment_id: uuid.UUID,
    data: AssetReturnRequest,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).return_asset(user.company_id, assignment_id, data, user.id)


@router.post("/assignments/{assignment_id}/waive", response_model=AssetAssignmentResponse)
def waive_asset(
    assignment_id: uuid.UUID,
    data: AssetWaiveRequest,
    user: User = Depends(
        require_permission("hr.asset_recovery", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).waive_assignment(user.company_id, assignment_id, data, user.id)


@router.post("/assignments/{assignment_id}/fnf-override", response_model=AssetAssignmentResponse)
def override_asset_fnf(
    assignment_id: uuid.UUID,
    data: AssetFnfOverrideRequest,
    user: User = Depends(
        require_permission("hr.asset_recovery", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).override_fnf_recovery(user.company_id, assignment_id, data, user.id)


@router.get("/employees/{employee_id}", response_model=list[AssetAssignmentResponse])
def list_employee_assets(
    employee_id: uuid.UUID,
    open_only: bool = Query(default=False),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.team)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).list_employee_assignments(
        user.company_id, employee_id, open_only=open_only
    )


@router.post("/checklist-items/{item_id}/suppress")
def suppress_checklist_item(
    item_id: uuid.UUID,
    department_id: uuid.UUID = Query(...),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).suppress_checklist_item(user.company_id, item_id, department_id)


@router.delete("/checklist-items/{item_id}/suppress")
def unsuppress_checklist_item(
    item_id: uuid.UUID,
    department_id: uuid.UUID = Query(...),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).unsuppress_checklist_item(user.company_id, item_id, department_id)


@router.get("/checklist-items/suppressions", response_model=list[uuid.UUID])
def list_suppressed_checklist_items(
    department_id: uuid.UUID = Query(...),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).list_suppressed_checklist_items(user.company_id, department_id)
