import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.upload_validation import read_upload_file_capped
from app.modules.hr.asset_lifecycle import AssetLifecycleService, Photo
from app.modules.hr.asset_schemas import (
    AssetAssignmentResponse,
    AssetCategoryIn,
    AssetCategoryOut,
    AssetCreate,
    AssetDamageCase,
    AssetDamageCharge,
    AssetDamageWaive,
    AssetFnfOverrideRequest,
    AssetHead,
    AssetIssueRequest,
    AssetResponse,
    AssetReturnOut,
    AssetReturnRequest,
    AssetUpdate,
    AssetWaiveRequest,
    DefectLevel,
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
    return AssetService(db).update_asset(user.company_id, asset_id, data, actor=user)


@router.post("/{asset_id}/issue", response_model=AssetAssignmentResponse, status_code=201)
def issue_asset(
    asset_id: uuid.UUID,
    data: AssetIssueRequest,
    user: User = Depends(
        require_permission("hr.asset_assign", PermissionLevel.operate, PermissionScope.team)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).issue_asset(user.company_id, asset_id, data, user.id, actor=user)


@router.post("/assignments/{assignment_id}/return", response_model=AssetAssignmentResponse)
def return_asset(
    assignment_id: uuid.UUID,
    data: AssetReturnRequest,
    user: User = Depends(
        require_permission("hr.asset_assign", PermissionLevel.operate, PermissionScope.team)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).return_asset(user.company_id, assignment_id, data, user.id, actor=user)


@router.post("/assignments/{assignment_id}/waive", response_model=AssetAssignmentResponse)
def waive_asset(
    assignment_id: uuid.UUID,
    data: AssetWaiveRequest,
    user: User = Depends(
        require_permission("hr.asset_waive", PermissionLevel.operate, PermissionScope.company)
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


# --- Package 6: categories, returns, damage -----------------------------------------


async def _photos(files: list[UploadFile] | None) -> list[Photo]:
    out: list[Photo] = []
    for f in files or []:
        out.append(Photo(name=f.filename or "photo", data=await read_upload_file_capped(f)))
    return out


@router.get("/categories", response_model=list[AssetCategoryOut])
def list_asset_categories(
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).list_categories(user.company_id)


@router.post("/categories", response_model=AssetCategoryOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_asset_category(
    request: Request,
    data: AssetCategoryIn,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).save_category(user, data)


@router.put("/categories/{category_id}", response_model=AssetCategoryOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_asset_category(
    request: Request,
    category_id: uuid.UUID,
    data: AssetCategoryIn,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).save_category(user, data, category_id)


@router.get("/heads", response_model=list[AssetHead])
def list_asset_heads(
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).heads(user.company_id)


@router.get("/my", response_model=list[AssetAssignmentResponse])
def list_my_assets(
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetService(db).list_my_assignments(user)


@router.get("/my/returns", response_model=list[AssetReturnOut])
def list_my_asset_returns(
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    mine = AssetService(db).list_my_assignments(user)
    return AssetLifecycleService(db).my_returns(user, [a.id for a in mine])


@router.post(
    "/assignments/{assignment_id}/submit-return",
    response_model=AssetReturnOut,
    status_code=201,
)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
async def submit_asset_return(
    request: Request,
    assignment_id: uuid.UUID,
    head_id: uuid.UUID = Form(...),
    condition_note: str | None = Form(default=None, max_length=2000),
    photos: list[UploadFile] | None = File(default=None),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).submit_return(
        user, assignment_id, head_id, condition_note, await _photos(photos)
    )


@router.get("/returns/inbox", response_model=list[AssetReturnOut])
def list_asset_return_inbox(
    status: Literal["submitted", "approved", "rejected"] | None = Query(default="submitted"),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).returns_to_me(user, status)


@router.post("/returns/{return_id}/respond", response_model=AssetReturnOut)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
async def respond_to_asset_return(
    request: Request,
    return_id: uuid.UUID,
    decision: Literal["approve", "reject"] = Form(...),
    reason: str | None = Form(default=None, max_length=2000),
    defect_level: DefectLevel | None = Form(default=None),
    damage_detail: str | None = Form(default=None, max_length=4000),
    photos: list[UploadFile] | None = File(default=None),
    damage_photos: list[UploadFile] | None = File(default=None),
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).respond(
        user,
        return_id,
        decision == "approve",
        reason,
        await _photos(photos),
        defect_level,
        damage_detail,
        await _photos(damage_photos),
    )


@router.get("/damages", response_model=list[AssetDamageCase])
def list_asset_damages(
    open_only: bool = Query(default=True),
    user: User = Depends(
        require_permission(
            "hr.asset_damage_recovery", PermissionLevel.view, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).damage_cases(user.company_id, open_only)


@router.get("/damages/{damage_id}", response_model=AssetDamageCase)
def get_asset_damage(
    damage_id: uuid.UUID,
    user: User = Depends(
        require_permission(
            "hr.asset_damage_recovery", PermissionLevel.view, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).damage_case(user.company_id, damage_id)


@router.post("/damages/{damage_id}/charge", response_model=AssetDamageCase)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
def charge_asset_damage(
    request: Request,
    damage_id: uuid.UUID,
    data: AssetDamageCharge,
    user: User = Depends(
        require_permission(
            "hr.asset_damage_recovery", PermissionLevel.operate, PermissionScope.company
        )
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).charge(user, damage_id, data)


@router.post("/damages/{damage_id}/waive", response_model=AssetDamageCase)
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
def waive_asset_damage(
    request: Request,
    damage_id: uuid.UUID,
    data: AssetDamageWaive,
    user: User = Depends(
        require_permission("hr.asset_waive", PermissionLevel.operate, PermissionScope.company)
    ),
    db: Session = Depends(get_tenant_db),
):
    return AssetLifecycleService(db).waive(user, damage_id, data)
