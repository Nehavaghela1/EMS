import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.dependencies import (
    get_tenant_db,
    require_permission,
    require_platform_role,
    require_role,
)
from app.core.exceptions import MissingIdempotencyKeyError
from app.core.pagination import Page, PageParams, page_params
from app.core.rate_limit import enforce_user_limit, get_user_or_ip_key, limiter
from app.modules.identity.models import PermissionLevel, PermissionScope, User, UserRole
from app.modules.payroll.models import (
    PayrollRunStatus,
    PtSlab,
    ReimbursementStatus,
    SalaryStructure,
    TaxRegime,
    TaxSlab,
)
from app.modules.payroll.my_pay_service import MyPayService
from app.modules.payroll.pay_register_service import REGISTER_MEDIA, PayRegisterService
from app.modules.payroll.payment_batch_service import PaymentBatchService
from app.modules.payroll.payroll_dashboard_service import PayrollDashboardService
from app.modules.payroll.payslip_release_service import PayslipReleaseService
from app.modules.payroll.schemas import (
    MAX_SALARY_DATE,
    MIN_SALARY_DATE,
    AdjustmentAmount,
    AdjustmentCreate,
    AdjustmentOut,
    AnnualEarningsResponse,
    BankAccountRequest,
    BankAccountResponse,
    BonusLetterItemOut,
    ContributionSummary,
    DashboardRow,
    DocumentEnabledIn,
    DocumentKindOut,
    DocumentTemplateOptionsIn,
    EmployeePfSettingsOut,
    EmployeePfSettingsUpdate,
    EmployeeSalaryResponse,
    EmployeeStatutoryIdsOut,
    EmployeeStatutoryIdsUpdate,
    HoldCreate,
    HoldOut,
    MyPayExplained,
    MyRecovery,
    MySalaryStructure,
    MyUnreleasedMonth,
    OvertimePolicyOut,
    OvertimePolicyWrite,
    PaymentBatchCreate,
    PaymentBatchDetail,
    PaymentBatchOut,
    PaymentBatchPending,
    PaymentBatchUpdate,
    PaymentExclusion,
    PayrollDashboard,
    PayrollItemResponse,
    PayrollPaymentRecordRequest,
    PayrollPaymentRecordResponse,
    PayrollPortalOut,
    PayrollReadiness,
    PayrollRunAttendanceRelockRequest,
    PayrollRunAttendanceUnlockRequest,
    PayrollRunCreateRequest,
    PayrollRunDetailResponse,
    PayrollRunResponse,
    PayrollValidationLog,
    PayrollValidationOut,
    PayrollValidationOverrideIn,
    PayslipActionResult,
    PayslipChannelOut,
    PayslipDeliverIn,
    PayslipDeliveryResult,
    PayslipIdsIn,
    PayslipPreviewOut,
    PayslipRow,
    PtSlabPutRequest,
    PtSlabResponse,
    RaiseProposalCreate,
    RaiseProposalOut,
    ReimbursementCreateRequest,
    ReimbursementResponse,
    ReimbursementReviewRequest,
    RunOutcome,
    SalaryAssignRequest,
    SalaryCertificateResponse,
    SalaryHistoryItem,
    SalaryRevisionItemOut,
    SalaryStructureCreateRequest,
    SalaryStructureListItem,
    SalaryStructureResponse,
    SalaryStructureSuggestion,
    SalaryStructureUpdateRequest,
    SendPayslipsRequest,
    SendPayslipsResponse,
    StatutoryConfigResponse,
    StatutoryConfigUpdateRequest,
    StatutoryOverrideOut,
    StatutoryOverrideWrite,
    StatutoryRateCreateRequest,
    StatutoryRateResponse,
    TaxSlabPostRequest,
    TaxSlabResponse,
    TaxWorksheetResponse,
    WorkOutRequest,
)
from app.modules.payroll.service import (
    AnnualEarningsService,
    DocumentTemplateService,
    EmployeeBankAccountService,
    EmployeePfSettingsService,
    EmployeeSalaryService,
    OvertimePolicyService,
    PaymentFileService,
    PayrollAdjustmentService,
    PayrollHoldService,
    PayrollLetterService,
    PayrollReadinessService,
    PayrollRunService,
    PayrollValidationService,
    PayslipService,
    PtSlabService,
    RaiseService,
    ReimbursementService,
    SalaryCertificateService,
    SalaryStructureService,
    StatutoryConfigService,
    StatutoryIdsService,
    StatutoryOverrideService,
    StatutoryRateService,
    TaxSlabService,
    TaxWorksheetService,
)

structures_router = APIRouter(prefix="/payroll/structures", tags=["Payroll — Salary Structures"])
employee_salary_router = APIRouter(prefix="/payroll/employees", tags=["Payroll — Employee Salary"])
statutory_config_router = APIRouter(
    prefix="/payroll/statutory-config", tags=["Payroll — Statutory Config"]
)
statutory_rates_router = APIRouter(
    prefix="/payroll/statutory-rates", tags=["Payroll — Statutory Rates"]
)
pt_slabs_router = APIRouter(prefix="/payroll/pt-slabs", tags=["Payroll — PT Slabs"])
tax_slabs_router = APIRouter(prefix="/payroll/tax-slabs", tags=["Payroll — Tax Slabs"])
tax_worksheet_router = APIRouter(prefix="/payroll/tax-worksheet", tags=["Payroll — Tax Worksheet"])
annual_earnings_router = APIRouter(
    prefix="/payroll/annual-earnings", tags=["Payroll — Annual Earnings"]
)
salary_certificate_router = APIRouter(
    prefix="/payroll/salary-certificate", tags=["Payroll — Salary Certificate"]
)


def _to_structure_response(structure: SalaryStructure) -> SalaryStructureResponse:
    response = SalaryStructureResponse.model_validate(structure)
    # Who made it and who last touched it, by email, as the audit log does.
    return response.model_copy(
        update={
            "created_by_email": getattr(structure.created_by_user, "email", None),
            "updated_by_email": getattr(structure.updated_by_user, "email", None),
        }
    )


# --- Routes 78-82: salary structures -----------------------------------


@structures_router.post("", response_model=SalaryStructureResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_structure(
    request: Request,
    data: SalaryStructureCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.structures", PermissionLevel.configure, PermissionScope.company)
    ),
):
    structure = SalaryStructureService(db).create_structure(user.company_id, data, user)
    return _to_structure_response(structure)


@structures_router.get("", response_model=Page[SalaryStructureListItem])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_structures(
    request: Request,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.structures", PermissionLevel.view, PermissionScope.company)
    ),
):
    items, total, pages = SalaryStructureService(db).list_structures(user.company_id, params)
    return Page(
        items=[
            SalaryStructureListItem(
                id=s.id,
                name=s.name,
                country=s.country,
                level=s.level,
                is_active=s.is_active,
                version=s.version,
                component_count=len(s.components),
                location_ids=s.location_ids or [],
                department_ids=s.department_ids or [],
                group_ids=s.group_ids or [],
                restrict_to_scope=s.restrict_to_scope,
                created_at=s.created_at,
                updated_at=s.updated_at,
                created_by_email=getattr(s.created_by_user, "email", None),
                updated_by_email=getattr(s.updated_by_user, "email", None),
            )
            for s in items
        ],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@structures_router.get(
    "/for-employee/{employee_id}", response_model=list[SalaryStructureSuggestion]
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def suggest_structures(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.salary", PermissionLevel.operate, PermissionScope.company)
    ),
):
    """WP40: the active structures that fit this employee, most specific first."""
    fits = EmployeeSalaryService(db).suggest_structures(user.company_id, employee_id)
    return [
        SalaryStructureSuggestion(
            id=s.id,
            name=s.name,
            level=s.level,
            restrict_to_scope=s.restrict_to_scope,
            fits=matched is not None,
            matched_on=matched or [],
        )
        for s, matched in fits
    ]


@structures_router.get("/{structure_id}", response_model=SalaryStructureResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_structure(
    request: Request,
    structure_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.structures", PermissionLevel.view, PermissionScope.company)
    ),
):
    structure = SalaryStructureService(db).get_structure(user.company_id, structure_id)
    return _to_structure_response(structure)


@structures_router.put("/{structure_id}", response_model=SalaryStructureResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_structure(
    request: Request,
    structure_id: uuid.UUID,
    data: SalaryStructureUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.structures", PermissionLevel.configure, PermissionScope.company)
    ),
):
    structure = SalaryStructureService(db).update_structure(
        user.company_id, structure_id, data, user
    )
    return _to_structure_response(structure)


@structures_router.delete("/{structure_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_structure(
    request: Request,
    structure_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.structures", PermissionLevel.configure, PermissionScope.company)
    ),
):
    SalaryStructureService(db).delete_structure(user.company_id, structure_id, user)


# --- Routes 83-84: employee salary assignment ---------------------------


@employee_salary_router.post(
    "/{employee_id}/assign", response_model=EmployeeSalaryResponse, status_code=201
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def assign_salary(
    request: Request,
    employee_id: uuid.UUID,
    data: SalaryAssignRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.salary", PermissionLevel.operate, PermissionScope.company)
    ),
):
    salary, structure, earnings, deductions, gross = EmployeeSalaryService(db).assign_salary(
        user.company_id, employee_id, data, user
    )
    return EmployeeSalaryResponse(
        employee_id=salary.employee_id,
        structure_id=salary.structure_id,
        structure_name=structure.name,
        ctc=salary.ctc,
        hourly_rate=salary.hourly_rate,
        effective_from=salary.effective_from,
        effective_to=salary.effective_to,
        revision_reason=salary.revision_reason,
        earnings=earnings,
        deductions=deductions,
        gross_earnings=gross,
    )


@employee_salary_router.get("/{employee_id}/salary", response_model=EmployeeSalaryResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_salary(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.salary", PermissionLevel.view)),
):
    service = EmployeeSalaryService(db)
    salary, structure, earnings, deductions, gross = service.get_current_salary(
        user.company_id, employee_id, user
    )
    return EmployeeSalaryResponse(
        employee_id=salary.employee_id,
        structure_id=salary.structure_id,
        structure_name=structure.name,
        ctc=salary.ctc,
        hourly_rate=salary.hourly_rate,
        effective_from=salary.effective_from,
        effective_to=salary.effective_to,
        revision_reason=salary.revision_reason,
        earnings=earnings,
        deductions=deductions,
        gross_earnings=gross,
    )


@employee_salary_router.get("/{employee_id}/salary-history", response_model=Page[SalaryHistoryItem])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_salary_history(
    request: Request,
    employee_id: uuid.UUID,
    from_date: Annotated[
        date | None,
        Query(ge=MIN_SALARY_DATE, le=MAX_SALARY_DATE, description="effective_from on/after"),
    ] = None,
    to_date: Annotated[
        date | None,
        Query(ge=MIN_SALARY_DATE, le=MAX_SALARY_DATE, description="effective_from on/before"),
    ] = None,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.salary", PermissionLevel.view)),
):
    rows, total, pages = EmployeeSalaryService(db).list_history(
        user.company_id, employee_id, user, params, from_date, to_date
    )
    return Page(
        items=[
            SalaryHistoryItem(
                id=salary.id,
                structure_id=salary.structure_id,
                structure_name=structure_name,
                ctc=salary.ctc,
                effective_from=salary.effective_from,
                effective_to=salary.effective_to,
                revision_reason=salary.revision_reason,
                created_at=salary.created_at,
            )
            for salary, structure_name in rows
        ],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


# --- Routes 85-86: statutory config --------------------------------------


@statutory_config_router.get("", response_model=StatutoryConfigResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_statutory_config(
    request: Request,
    response: Response,
    reveal: bool = False,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "payroll.statutory_config", PermissionLevel.view, PermissionScope.company
        )
    ),
):
    if reveal:
        enforce_user_limit(request, "5/minute", scope="payout_reveal")
        response.headers["Cache-Control"] = "no-store"
    return StatutoryConfigService(db).view(user.company_id, user, reveal=reveal)


@statutory_config_router.put("", response_model=StatutoryConfigResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_statutory_config(
    request: Request,
    data: StatutoryConfigUpdateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "payroll.statutory_config", PermissionLevel.configure, PermissionScope.company
        )
    ),
):
    return StatutoryConfigService(db).update(user.company_id, data, user)


# --- 5.2: platform statutory rates (PF, ESI) -------------------------------


@statutory_rates_router.post("", response_model=StatutoryRateResponse, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def add_statutory_rate(
    request: Request,
    data: StatutoryRateCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    rate = StatutoryRateService(db).add_rate(data, user)
    return StatutoryRateResponse.model_validate(rate)


@statutory_rates_router.get("", response_model=Page[StatutoryRateResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_statutory_rates(
    request: Request,
    scheme: str | None = None,
    on_date: date | None = None,
    country: str | None = None,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_role(UserRole.hr_admin, UserRole.super_admin)),
):
    rows, total, pages = StatutoryRateService(db).list_rates(params, scheme, on_date, country)
    return Page(
        items=[StatutoryRateResponse.model_validate(r) for r in rows],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@statutory_rates_router.delete("/{rate_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_statutory_rate(
    rate_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    StatutoryRateService(db).delete_rate(rate_id, user)
    return None


# --- Routes 87-88: PT slabs -----------------------------------------------


def _to_pt_slab_response(slab: PtSlab) -> PtSlabResponse:
    return PtSlabResponse.model_validate(slab)


@pt_slabs_router.get("", response_model=list[PtSlabResponse])
def list_pt_slabs(
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_role(UserRole.hr_admin, UserRole.super_admin)),
):
    slabs = PtSlabService(db).list_for_company(user.company_id)
    return [_to_pt_slab_response(s) for s in slabs]


@pt_slabs_router.put("", response_model=list[PtSlabResponse])
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def put_pt_slabs(
    request: Request,
    data: PtSlabPutRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    slabs = PtSlabService(db).add_slab_set(data, user)
    return [_to_pt_slab_response(s) for s in slabs]


# --- Routes 89-90: tax slabs -----------------------------------------------


def _to_tax_slab_response(slab: TaxSlab) -> TaxSlabResponse:
    return TaxSlabResponse.model_validate(slab)


@tax_slabs_router.get("", response_model=list[TaxSlabResponse])
def list_tax_slabs(
    financial_year: str,
    regime: TaxRegime | None = None,
    country: str = "IN",
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_role(UserRole.hr_admin, UserRole.super_admin)),
):
    slabs = TaxSlabService(db).list_for(country, financial_year, regime)
    return [_to_tax_slab_response(s) for s in slabs]


@tax_slabs_router.post("", response_model=list[TaxSlabResponse], status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def post_tax_slabs(
    request: Request,
    data: TaxSlabPostRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_platform_role()),
):
    slabs = TaxSlabService(db).add_bracket_set(data, user)
    return [_to_tax_slab_response(s) for s in slabs]


# --- 5.8: employee bank accounts --------------------------------------------

bank_accounts_router = APIRouter(prefix="/payroll", tags=["Payroll — Bank Accounts"])


def _bank_view(
    response: Response,
    db: Session,
    user: User,
    employee_id: uuid.UUID | None,
) -> BankAccountResponse:
    response.headers["Cache-Control"] = "private, no-store"
    return EmployeeBankAccountService(db).view(user, employee_id)


@bank_accounts_router.get("/bank-account/me", response_model=BankAccountResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_my_bank_account(
    request: Request,
    response: Response,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.bank_accounts", PermissionLevel.view)),
):
    return _bank_view(response, db, user, None)


@bank_accounts_router.post(
    "/bank-account/me/reveal",
    response_model=BankAccountResponse,
    status_code=200,
)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def reveal_my_bank_account(
    request: Request,
    response: Response,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.bank_accounts", PermissionLevel.operate)),
):
    """Return the full decrypted account number for the caller's own record.
    Rate-limited to 5/minute. Audited. Cache-Control: private, no-store."""
    response.headers["Cache-Control"] = "private, no-store"
    return EmployeeBankAccountService(db).reveal(user, None)


@bank_accounts_router.put("/bank-account/me", response_model=BankAccountResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def save_my_bank_account(
    request: Request,
    response: Response,
    data: BankAccountRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.bank_accounts", PermissionLevel.operate)),
):
    response.headers["Cache-Control"] = "private, no-store"
    return EmployeeBankAccountService(db).save(user, None, data)


@bank_accounts_router.get(
    "/employees/{employee_id}/bank-account", response_model=BankAccountResponse
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_bank_account(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.bank_accounts", PermissionLevel.view)),
):
    return _bank_view(response, db, user, employee_id)


@bank_accounts_router.post(
    "/employees/{employee_id}/bank-account/reveal",
    response_model=BankAccountResponse,
    status_code=200,
)
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def reveal_employee_bank_account(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.bank_accounts", PermissionLevel.operate)),
):
    """Return the full decrypted account number for a specific employee.
    hr_admin and owner only. Rate-limited 5/minute. Audited. Cache-Control: private, no-store."""
    response.headers["Cache-Control"] = "private, no-store"
    return EmployeeBankAccountService(db).reveal(user, employee_id)


@bank_accounts_router.put(
    "/employees/{employee_id}/bank-account", response_model=BankAccountResponse
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def save_employee_bank_account(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    data: BankAccountRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.bank_accounts", PermissionLevel.operate)),
):
    response.headers["Cache-Control"] = "private, no-store"
    return EmployeeBankAccountService(db).save(user, employee_id, data)


# --- Routes 91-94: payroll runs --------------------------------------------

payroll_runs_router = APIRouter(prefix="/payroll/runs", tags=["Payroll — Payroll Runs"])
adjustments_router = APIRouter(prefix="/payroll/adjustments", tags=["Payroll — One-off pay"])
holds_router = APIRouter(prefix="/payroll/holds", tags=["Payroll — Salary holds"])
overtime_router = APIRouter(prefix="/payroll/overtime-policies", tags=["Payroll — Overtime"])
raises_router = APIRouter(prefix="/payroll/raises", tags=["Payroll — Raises"])
overrides_router = APIRouter(
    prefix="/payroll/statutory-overrides", tags=["Payroll — Statutory overrides"]
)


@payroll_runs_router.post("", response_model=PayrollRunResponse, status_code=202)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def create_payroll_run(
    request: Request,
    data: PayrollRunCreateRequest,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    if not idempotency_key:
        # Same {"error": {...}} envelope as every other error (BUG-052).
        raise MissingIdempotencyKeyError("Idempotency-Key header is required.")

    service = PayrollRunService(db)
    run = service.create_run(
        company_id=user.company_id,
        data=data,
        idempotency_key=idempotency_key,
        actor=user,
    )
    return PayrollRunResponse.model_validate(run)


@payroll_runs_router.get("/readiness", response_model=PayrollReadiness)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def payroll_run_readiness(
    request: Request,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    """Phase 8 (8.1): what must be cleared before a run for this month."""
    return PayrollReadinessService(db).check(user.company_id, month, year)


def _validation_log(
    db: Session, company_id: uuid.UUID, month: int, year: int, run_type: str, refresh: bool
) -> PayrollValidationLog:
    service = PayrollValidationService(db)
    rows = (
        service.refresh(company_id, year, month, run_type)
        if refresh
        else service.log(company_id, year, month, run_type)
    )
    findings = [PayrollValidationOut.model_validate(r) for r in rows]
    return PayrollValidationLog(
        month=month,
        year=year,
        run_type=run_type,  # type: ignore[arg-type]  # validated by the Query Literal
        can_run=service.can_run(rows),
        findings=findings,
    )


@payroll_runs_router.get("/validations", response_model=PayrollValidationLog)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def payroll_run_validation_log(
    request: Request,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    run_type: Literal["regular", "off_cycle"] = Query("regular"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    """Package 5: the validation log of the period as last written."""
    return _validation_log(db, user.company_id, month, year, run_type, refresh=False)


@payroll_runs_router.post("/validations/refresh", response_model=PayrollValidationLog)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def refresh_payroll_run_validations(
    request: Request,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    run_type: Literal["regular", "off_cycle"] = Query("regular"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    """Package 5: run every check now and write every finding at once."""
    return _validation_log(db, user.company_id, month, year, run_type, refresh=True)


@payroll_runs_router.post(
    "/validations/{validation_id}/override", response_model=PayrollValidationOut
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def override_payroll_run_validation(
    request: Request,
    validation_id: uuid.UUID,
    data: PayrollValidationOverrideIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    """Package 5: proceed past an overridable finding; who and why are recorded and the
    finding stays in the log, marked overridden."""
    row = PayrollValidationService(db).override(user.company_id, validation_id, data.reason, user)
    return PayrollValidationOut.model_validate(row)


@payroll_runs_router.get("", response_model=Page[PayrollRunResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_payroll_runs(
    request: Request,
    status_filter: PayrollRunStatus | None = None,
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    runs, total, pages = service.list_runs(user.company_id, params, status_filter)
    items = [PayrollRunResponse.model_validate(r) for r in runs]
    return Page(
        items=items,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@payroll_runs_router.get("/{id}", response_model=PayrollRunDetailResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_payroll_run_detail(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)
    ),
):
    # Run totals and everyone's pay are HR-level only; employees and managers read their own
    # pay through the payslip routes.
    service = PayrollRunService(db)
    run, items, exclusions = service.get_run_detail(user.company_id, id)
    return PayrollRunDetailResponse(
        run=PayrollRunResponse.model_validate(run),
        items=[PayrollItemResponse.model_validate(i) for i in items],
        payment_exclusions=(
            None
            if exclusions is None
            else [PaymentExclusion(employee_id=e, reason=r) for e, r in exclusions]
        ),
    )


@payroll_runs_router.get("/{id}/payment-file")
@limiter.limit("5/minute", key_func=get_user_or_ip_key)
def download_payment_file(
    request: Request,
    id: uuid.UUID,
    file_format: str = Query("csv", alias="format"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)
    ),
):
    content, file_name, content_type, excluded = PaymentFileService(db).export(
        user, id, file_format
    )
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Excluded-Count": str(excluded),
        },
    )


# --- Package 9 Part B: payment batches (P50-P52) ----------------------------------

_RUNS_VIEW = Depends(
    require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)
)
_RUNS_OPERATE = Depends(
    require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
)


@payroll_runs_router.get("/{run_id}/outcome", response_model=RunOutcome)
def run_outcome(run_id: uuid.UUID, db: Session = Depends(get_tenant_db), user: User = _RUNS_VIEW):
    """P49: payables, tax and one block per configured statutory component."""
    return PaymentBatchService(db).outcome(user.company_id, run_id)


@payroll_runs_router.get("/{run_id}/outcome/{component}", response_model=ContributionSummary)
def run_contribution_summary(
    run_id: uuid.UUID,
    component: str,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_VIEW,
):
    """P49 "View Summary": one configured statutory component, employee by employee."""
    return PaymentBatchService(db).contribution_summary(user.company_id, run_id, component)


@payroll_runs_router.get("/{run_id}/batches/pending", response_model=PaymentBatchPending)
def pending_payments(
    run_id: uuid.UUID, db: Session = Depends(get_tenant_db), user: User = _RUNS_VIEW
):
    """Salaries still to be batched: amount and number of employees."""
    return PaymentBatchService(db).pending(user.company_id, run_id)


@payroll_runs_router.get("/{run_id}/batches", response_model=list[PaymentBatchOut])
def list_payment_batches(
    run_id: uuid.UUID, db: Session = Depends(get_tenant_db), user: User = _RUNS_VIEW
):
    return PaymentBatchService(db).list_batches(user.company_id, run_id)


@payroll_runs_router.post("/{run_id}/batches", response_model=PaymentBatchOut, status_code=201)
def create_payment_batch(
    run_id: uuid.UUID,
    data: PaymentBatchCreate,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    return PaymentBatchService(db).create(user, run_id, data)


@payroll_runs_router.get("/{run_id}/batches/{batch_id}", response_model=PaymentBatchDetail)
def get_payment_batch(
    run_id: uuid.UUID,
    batch_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_VIEW,
):
    return PaymentBatchService(db).detail(user.company_id, run_id, batch_id)


@payroll_runs_router.patch("/{run_id}/batches/{batch_id}", response_model=PaymentBatchOut)
def update_payment_batch(
    run_id: uuid.UUID,
    batch_id: uuid.UUID,
    data: PaymentBatchUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    return PaymentBatchService(db).update(user, run_id, batch_id, data)


@payroll_runs_router.delete("/{run_id}/batches/{batch_id}", status_code=204)
def delete_payment_batch(
    run_id: uuid.UUID,
    batch_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    PaymentBatchService(db).delete(user, run_id, batch_id)
    return Response(status_code=204)


@payroll_runs_router.post("/{run_id}/batches/{batch_id}/mark-paid", response_model=PaymentBatchOut)
def mark_payment_batch_paid(
    run_id: uuid.UUID,
    batch_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    """The point of no return: closes the run's unlock window under `until_paid`."""
    return PaymentBatchService(db).mark_paid(user, run_id, batch_id)


@payroll_runs_router.get("/{run_id}/batches/{batch_id}/statement")
def download_payment_batch_statement(
    run_id: uuid.UUID,
    batch_id: uuid.UUID,
    file_format: Literal["xlsx", "pdf"] = Query("xlsx", alias="format"),
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_VIEW,
):
    content, media, file_name = PaymentBatchService(db).statement(
        user.company_id, run_id, batch_id, file_format
    )
    return Response(
        content=content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@payroll_runs_router.get("/{run_id}/register")
def download_pay_register(
    run_id: uuid.UUID, db: Session = Depends(get_tenant_db), user: User = _RUNS_VIEW
):
    """P54: the pay register of a finalized run as Excel, warnings included. Audited."""
    file_name, content = PayRegisterService(db).xlsx(user, run_id)
    return Response(
        content=content,
        media_type=REGISTER_MEDIA,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@payroll_runs_router.get("/{run_id}/payslips", response_model=list[PayslipRow])
def list_run_payslips(
    run_id: uuid.UUID,
    department_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    search: str | None = Query(None, max_length=100),
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_VIEW,
):
    """P53: the run's payslips, released and emailed or not."""
    return PayslipReleaseService(db).rows(
        user.company_id, run_id, department_id, location_id, search
    )


@payroll_runs_router.get("/{run_id}/payslips/channels", response_model=list[PayslipChannelOut])
def list_payslip_channels(
    run_id: uuid.UUID, db: Session = Depends(get_tenant_db), user: User = _RUNS_VIEW
):
    """C1: only the delivery channels set up for this company."""
    return PayslipReleaseService(db).channels(user.company_id)


@payroll_runs_router.post("/{run_id}/payslips/release", response_model=PayslipActionResult)
def release_run_payslips(
    run_id: uuid.UUID,
    body: PayslipIdsIn,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    """Show the payslips on the employees' own pages. Closes the unlock window (C2)."""
    return PayslipReleaseService(db).release(user, run_id, body.employee_ids)


@payroll_runs_router.post("/{run_id}/payslips/hold", response_model=PayslipActionResult)
def hold_back_run_payslips(
    run_id: uuid.UUID,
    body: PayslipIdsIn,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    """Hide the payslips from the employees again."""
    return PayslipReleaseService(db).hold_back(user, run_id, body.employee_ids)


@payroll_runs_router.post("/{run_id}/payslips/deliver", response_model=PayslipDeliveryResult)
def deliver_run_payslips(
    run_id: uuid.UUID,
    body: PayslipDeliverIn,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    """C1: send the payslips through one configured channel."""
    return PayslipReleaseService(db).deliver(user, run_id, body.channel, body.employee_ids)


@payroll_runs_router.post("/{run_id}/payslips/generate")
def generate_run_payslips(
    run_id: uuid.UUID,
    body: PayslipIdsIn,
    db: Session = Depends(get_tenant_db),
    user: User = _RUNS_OPERATE,
):
    """The chosen payslips as PDFs in one zip. Audited."""
    file_name, content = PayslipReleaseService(db).generate(user, run_id, body.employee_ids)
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@payroll_runs_router.post("/{id}/approve", response_model=PayrollRunResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def approve_payroll_run(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    run = service.approve_run(user.company_id, id, user)
    return PayrollRunResponse.model_validate(run)


@payroll_runs_router.post("/{id}/preview", response_model=PayrollRunResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def preview_payroll_run(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    """8.11 Preview Run Payroll: work a draft run out again in place."""
    run = PayrollRunService(db).preview_run(user.company_id, id, user)
    return PayrollRunResponse.model_validate(run)


@payroll_runs_router.post("/{id}/send-payslips", response_model=SendPayslipsResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def send_payroll_run_payslips(
    request: Request,
    id: uuid.UUID,
    data: SendPayslipsRequest | None = None,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    employee_ids = data.employee_ids if data else []
    return service.send_payslips(user.company_id, id, employee_ids, user)


@payroll_runs_router.get("/{id}/payments", response_model=list[PayrollPaymentRecordResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_payroll_run_payments(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.view, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    return service.list_run_payments(user.company_id, id)


@payroll_runs_router.post("/{id}/payments", response_model=PayrollRunResponse)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def record_payroll_payments(
    request: Request,
    id: uuid.UUID,
    data: PayrollPaymentRecordRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    run = service.record_payments(user.company_id, id, data, user)
    return PayrollRunResponse.model_validate(run)


@payroll_runs_router.post("/{id}/unlock-attendance", response_model=PayrollRunResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def unlock_payroll_run_attendance(
    request: Request,
    id: uuid.UUID,
    data: PayrollRunAttendanceUnlockRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    run = service.unlock_attendance(user.company_id, id, data, user)
    return PayrollRunResponse.model_validate(run)


@payroll_runs_router.post("/{id}/lock-attendance", response_model=PayrollRunResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def relock_payroll_run_attendance(
    request: Request,
    id: uuid.UUID,
    data: PayrollRunAttendanceRelockRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    run = service.relock_attendance(user.company_id, id, data, user)
    return PayrollRunResponse.model_validate(run)


@payroll_runs_router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def delete_payroll_run(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.runs", PermissionLevel.operate, PermissionScope.company)
    ),
):
    service = PayrollRunService(db)
    service.delete_run(user.company_id, id, user)


# --- Routes 95-96: payslips -----------------------------------------------

payslips_router = APIRouter(prefix="/payroll/payslips", tags=["Payroll — Payslips"])


def _payslip_page(
    items: list, total: int, pages: int, params: PageParams
) -> Page[PayrollItemResponse]:
    return Page(
        items=[PayrollItemResponse.model_validate(i) for i in items],
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@payslips_router.get("/me", response_model=Page[PayrollItemResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_my_payslips(
    request: Request,
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.payslips", PermissionLevel.view)),
):
    items, total, pages = PayslipService(db).list_own(user, params, year, month)
    return _payslip_page(items, total, pages, params)


_OWN_PAYSLIPS = Depends(require_permission("payroll.payslips", PermissionLevel.view))


@payslips_router.get("/me/unreleased", response_model=list[MyUnreleasedMonth])
def list_my_unreleased_months(db: Session = Depends(get_tenant_db), user: User = _OWN_PAYSLIPS):
    """F1: finalized months whose payslip is not yet released to me."""
    return MyPayService(db).unreleased(user)


@payslips_router.get("/me/structure", response_model=MySalaryStructure)
def get_my_salary_structure(db: Session = Depends(get_tenant_db), user: User = _OWN_PAYSLIPS):
    """F3: my annual package by component, read-only."""
    return MyPayService(db).structure(user)


@payslips_router.get("/me/recoveries", response_model=list[MyRecovery])
def list_my_recoveries(db: Session = Depends(get_tenant_db), user: User = _OWN_PAYSLIPS):
    """F4: my loans and advances being recovered from my pay."""
    return MyPayService(db).recoveries(user)


@payslips_router.get("/me/{payroll_item_id}/explain", response_model=MyPayExplained)
def explain_my_payslip(
    payroll_item_id: uuid.UUID, db: Session = Depends(get_tenant_db), user: User = _OWN_PAYSLIPS
):
    """F2: my pay this month, and why it differs from last month."""
    return MyPayService(db).explain(user, payroll_item_id)


@payslips_router.get("/{employee_id}", response_model=Page[PayrollItemResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_employee_payslips(
    request: Request,
    employee_id: uuid.UUID,
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.payslips", PermissionLevel.view, PermissionScope.company)
    ),
):
    items, total, pages = PayslipService(db).list_for_employee(
        user, employee_id, params, year, month
    )
    return _payslip_page(items, total, pages, params)


@payslips_router.get("/me/{payroll_item_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_my_payslip_pdf(
    request: Request,
    payroll_item_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.payslips", PermissionLevel.view)),
):
    content, filename = PayslipService(db).export_payslip_pdf(user, payroll_item_id, None)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@payslips_router.get("/{employee_id}/{payroll_item_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_employee_payslip_pdf(
    request: Request,
    employee_id: uuid.UUID,
    payroll_item_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.payslips", PermissionLevel.view, PermissionScope.company)
    ),
):
    content, filename = PayslipService(db).export_payslip_pdf(user, payroll_item_id, employee_id)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# --- Routes 97-99: reimbursements ------------------------------------------

reimbursements_router = APIRouter(
    prefix="/payroll/reimbursements", tags=["Payroll — Reimbursements"]
)


@reimbursements_router.post("", response_model=ReimbursementResponse, status_code=201)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def submit_reimbursement_claim(
    request: Request,
    data: ReimbursementCreateRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.reimbursements", PermissionLevel.operate)),
):
    service = ReimbursementService(db)
    claim = service.submit_claim(user.company_id, data, user)
    return ReimbursementResponse.model_validate(claim)


@reimbursements_router.get("", response_model=Page[ReimbursementResponse])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_reimbursement_claims(
    request: Request,
    status_filter: ReimbursementStatus | None = Query(None, alias="status"),
    employee_id: uuid.UUID | None = None,
    month: int | None = Query(None, ge=1, le=12),
    year: int | None = Query(None, ge=2000, le=2100),
    params: PageParams = Depends(page_params),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.reimbursements", PermissionLevel.view)),
):
    service = ReimbursementService(db)
    claims, total, pages = service.list_claims(
        user.company_id, user, params, status_filter, employee_id, month, year
    )
    items = [ReimbursementResponse.model_validate(c) for c in claims]
    return Page(
        items=items,
        page=params.page,
        limit=params.limit,
        total=total,
        pages=pages,
        has_next=params.page < pages,
    )


@reimbursements_router.put("/{id}", response_model=ReimbursementResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def review_reimbursement_claim(
    request: Request,
    id: uuid.UUID,
    data: ReimbursementReviewRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.reimbursements", PermissionLevel.operate)),
):
    # Who may decide (reporting chain, HR-level) is checked in the service, with the same
    # refusal for an employee and for a manager outside the chain.
    service = ReimbursementService(db)
    claim = service.review_claim(user.company_id, id, data, user)
    return ReimbursementResponse.model_validate(claim)


@reimbursements_router.get("/{id}/receipt")
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def view_reimbursement_receipt(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.reimbursements", PermissionLevel.view)),
):
    path, file_name, content_type = ReimbursementService(db).open_receipt(user.company_id, id, user)
    return FileResponse(
        path=str(path),
        filename=file_name,
        media_type=content_type,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@reimbursements_router.post("/{id}/withdraw", response_model=ReimbursementResponse)
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def withdraw_reimbursement_claim(
    request: Request,
    id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.reimbursements", PermissionLevel.operate)),
):
    claim = ReimbursementService(db).withdraw_claim(user.company_id, id, user)
    return ReimbursementResponse.model_validate(claim)


# --- Tax Worksheet Endpoints (Spec 1A) --------------------------------------


@tax_worksheet_router.get("/me", response_model=TaxWorksheetResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_my_tax_worksheet(
    request: Request,
    response: Response,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    response.headers["Cache-Control"] = "private, no-store"
    return TaxWorksheetService(db).get_worksheet(user, None, month, year)


@tax_worksheet_router.get("/me/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_my_tax_worksheet_pdf(
    request: Request,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    content, filename = TaxWorksheetService(db).export_tax_worksheet_pdf(user, None, month, year)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@tax_worksheet_router.get("/{employee_id}", response_model=TaxWorksheetResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_tax_worksheet(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.statements", PermissionLevel.view, PermissionScope.company)
    ),
):
    response.headers["Cache-Control"] = "private, no-store"
    return TaxWorksheetService(db).get_worksheet(user, employee_id, month, year)


@tax_worksheet_router.get("/{employee_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_employee_tax_worksheet_pdf(
    request: Request,
    employee_id: uuid.UUID,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.statements", PermissionLevel.view, PermissionScope.company)
    ),
):
    content, filename = TaxWorksheetService(db).export_tax_worksheet_pdf(
        user, employee_id, month, year
    )
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# --- Annual Earnings Endpoints (Spec 1B & 1C) --------------------------------


@annual_earnings_router.get("/me", response_model=AnnualEarningsResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_my_annual_earnings(
    request: Request,
    response: Response,
    financial_year: str = Query(..., pattern=r"^\d{4}-\d{4}$"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    response.headers["Cache-Control"] = "private, no-store"
    return AnnualEarningsService(db).get_annual_earnings(user, None, financial_year)


@annual_earnings_router.get("/me/export")
@limiter.limit("20/minute", key_func=get_user_or_ip_key)
def export_my_annual_earnings(
    request: Request,
    financial_year: str = Query(..., pattern=r"^\d{4}-\d{4}$"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    content, filename = AnnualEarningsService(db).export_annual_earnings_xlsx(
        user, None, financial_year
    )
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@annual_earnings_router.get("/{employee_id}", response_model=AnnualEarningsResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_annual_earnings(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    financial_year: str = Query(..., pattern=r"^\d{4}-\d{4}$"),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.statements", PermissionLevel.view, PermissionScope.company)
    ),
):
    response.headers["Cache-Control"] = "private, no-store"
    return AnnualEarningsService(db).get_annual_earnings(user, employee_id, financial_year)


# --- Salary Certificate Endpoints (Spec 1D) ---------------------------------


@salary_certificate_router.get("/me", response_model=SalaryCertificateResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_my_salary_certificate(
    request: Request,
    response: Response,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    response.headers["Cache-Control"] = "private, no-store"
    return SalaryCertificateService(db).get_certificate(user, None)


@salary_certificate_router.get("/me/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_my_salary_certificate_pdf(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    content, filename = SalaryCertificateService(db).export_certificate_pdf(user, None)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@salary_certificate_router.get("/{employee_id}", response_model=SalaryCertificateResponse)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_employee_salary_certificate(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.statements", PermissionLevel.view, PermissionScope.company)
    ),
):
    response.headers["Cache-Control"] = "private, no-store"
    return SalaryCertificateService(db).get_certificate(user, employee_id)


@salary_certificate_router.get("/{employee_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def download_employee_salary_certificate_pdf(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.statements", PermissionLevel.view, PermissionScope.company)
    ),
):
    content, filename = SalaryCertificateService(db).export_certificate_pdf(user, employee_id)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# --- One-off pay lines (phase 8, package 8.3) ---


@adjustments_router.get("", response_model=list[AdjustmentOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_payroll_adjustments(
    request: Request,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    employee_id: uuid.UUID | None = Query(None),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.adjustments", PermissionLevel.view, PermissionScope.company)
    ),
):
    return PayrollAdjustmentService(db).list_month(user.company_id, year, month, employee_id)


@adjustments_router.post("", response_model=AdjustmentOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def add_payroll_adjustment(
    request: Request,
    data: AdjustmentCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.adjustments", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return PayrollAdjustmentService(db).create(user, data)


@adjustments_router.post("/work-out", response_model=list[AdjustmentOut])
@limiter.limit("10/minute", key_func=get_user_or_ip_key)
def work_out_payroll_lines(
    request: Request,
    data: WorkOutRequest,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.adjustments", PermissionLevel.operate, PermissionScope.company)
    ),
):
    """8.7 / 8.8: work out the month's corrections and overtime now."""
    return PayrollAdjustmentService(db).work_out(user, data.year, data.month)


@adjustments_router.put("/{adjustment_id}", response_model=AdjustmentOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def overwrite_payroll_adjustment(
    request: Request,
    adjustment_id: uuid.UUID,
    data: AdjustmentAmount,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.adjustments", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return PayrollAdjustmentService(db).overwrite_amount(user, adjustment_id, data.amount)


@adjustments_router.delete("/{adjustment_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def remove_payroll_adjustment(
    request: Request,
    adjustment_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.adjustments", PermissionLevel.operate, PermissionScope.company)
    ),
):
    PayrollAdjustmentService(db).delete(user, adjustment_id)
    return Response(status_code=204)


# --- Salary holds (phase 8, package 8.4) ---


@holds_router.get("", response_model=list[HoldOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_salary_holds(
    request: Request,
    month: int = Query(..., ge=1, le=12),
    year: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.holds", PermissionLevel.view, PermissionScope.company)
    ),
):
    return PayrollHoldService(db).list_month(user.company_id, year, month)


@holds_router.post("", response_model=HoldOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def hold_salary(
    request: Request,
    data: HoldCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.holds", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return PayrollHoldService(db).create(user, data.employee_id, data.year, data.month, data.reason)


@holds_router.post("/{hold_id}/release", response_model=HoldOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def release_salary_hold(
    request: Request,
    hold_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.holds", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return PayrollHoldService(db).release(user, hold_id)


# --- Per-employee statutory overrides (phase 8, package 8.5) ---


@overrides_router.get("", response_model=list[StatutoryOverrideOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_statutory_overrides(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "payroll.statutory_overrides", PermissionLevel.view, PermissionScope.company
        )
    ),
):
    return StatutoryOverrideService(db).list_all(user.company_id)


@overrides_router.put("/{employee_id}", response_model=StatutoryOverrideOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def set_statutory_override(
    request: Request,
    employee_id: uuid.UUID,
    data: StatutoryOverrideWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "payroll.statutory_overrides", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    return StatutoryOverrideService(db).put(user, employee_id, data)


@overrides_router.delete("/{employee_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def clear_statutory_override(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission(
            "payroll.statutory_overrides", PermissionLevel.operate, PermissionScope.company
        )
    ),
):
    StatutoryOverrideService(db).clear(user, employee_id)
    return Response(status_code=204)


# --- Overtime policies (phase 8, package 8.8) ---


@overtime_router.get("", response_model=list[OvertimePolicyOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_overtime_policies(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.overtime", PermissionLevel.view, PermissionScope.company)
    ),
):
    return OvertimePolicyService(db).list_policies(user.company_id)


@overtime_router.post("", response_model=OvertimePolicyOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def create_overtime_policy(
    request: Request,
    data: OvertimePolicyWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.overtime", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return OvertimePolicyService(db).create(user, data)


@overtime_router.put("/{policy_id}", response_model=OvertimePolicyOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_overtime_policy(
    request: Request,
    policy_id: uuid.UUID,
    data: OvertimePolicyWrite,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.overtime", PermissionLevel.configure, PermissionScope.company)
    ),
):
    return OvertimePolicyService(db).update(user, policy_id, data)


@overtime_router.delete("/{policy_id}", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def delete_overtime_policy(
    request: Request,
    policy_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.overtime", PermissionLevel.configure, PermissionScope.company)
    ),
):
    OvertimePolicyService(db).delete(user, policy_id)
    return Response(status_code=204)


# --- Raises (phase 9, package 9.1; spec 10.6c) ---


@raises_router.post("", response_model=RaiseProposalOut, status_code=201)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def propose_raise(
    request: Request,
    data: RaiseProposalCreate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.raises", PermissionLevel.operate, PermissionScope.team)
    ),
):
    return RaiseService(db).propose(user, data)


@raises_router.get("", response_model=list[RaiseProposalOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_raises(
    request: Request,
    status: Literal["pending", "approved", "rejected", "cancelled"] | None = None,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.raises", PermissionLevel.view, PermissionScope.team)
    ),
):
    return RaiseService(db).list(user, status)


@raises_router.get("/{proposal_id}", response_model=RaiseProposalOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_raise(
    request: Request,
    proposal_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.raises", PermissionLevel.view, PermissionScope.team)
    ),
):
    return RaiseService(db).get(user, proposal_id)


@raises_router.post("/{proposal_id}/cancel", response_model=RaiseProposalOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def cancel_raise(
    request: Request,
    proposal_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.raises", PermissionLevel.operate, PermissionScope.team)
    ),
):
    return RaiseService(db).cancel(user, proposal_id)


# --- Payslip and letter templates (Settings, Payroll) ------------------------------------

document_templates_router = APIRouter(
    prefix="/payroll/document-templates", tags=["Payroll — Payslip and letter templates"]
)


def _documents_guard(level: PermissionLevel):
    return require_permission("payroll.documents", level, PermissionScope.company)


def _pdf(content: bytes, filename: str, *, inline: bool = False) -> Response:
    disposition = "inline" if inline else "attachment"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@document_templates_router.get("", response_model=list[DocumentKindOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def list_document_templates(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.view)),
):
    return DocumentTemplateService(db).list_kinds(user.company_id)


@document_templates_router.get("/{kind}", response_model=DocumentKindOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def get_document_template(
    request: Request,
    kind: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.view)),
):
    return DocumentTemplateService(db).get_kind(user.company_id, kind)


@document_templates_router.put("/{kind}/{layout}", response_model=DocumentKindOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def save_document_template(
    request: Request,
    kind: str,
    layout: str,
    data: DocumentTemplateOptionsIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.configure)),
):
    return DocumentTemplateService(db).save(user, kind, layout, data)


@document_templates_router.post("/{kind}/{layout}/default", response_model=DocumentKindOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def set_default_document_template(
    request: Request,
    kind: str,
    layout: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.configure)),
):
    return DocumentTemplateService(db).set_default(user, kind, layout)


@document_templates_router.post("/{kind}/enabled", response_model=DocumentKindOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def set_document_enabled(
    request: Request,
    kind: str,
    data: DocumentEnabledIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.configure)),
):
    return DocumentTemplateService(db).set_enabled(user, kind, data.enabled)


@document_templates_router.delete("/{kind}/{layout}", response_model=DocumentKindOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def reset_document_template(
    request: Request,
    kind: str,
    layout: str,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.configure)),
):
    return DocumentTemplateService(db).reset(user, kind, layout)


@document_templates_router.post("/{kind}/{layout}/preview")
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def preview_document_template(
    request: Request,
    kind: str,
    layout: str,
    data: DocumentTemplateOptionsIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.view)),
):
    content = DocumentTemplateService(db).preview(user, kind, layout, data)
    return _pdf(content, f"Preview_{kind}_{layout}.pdf", inline=True)


@document_templates_router.post("/{kind}/{layout}/preview-data", response_model=PayslipPreviewOut)
@limiter.limit("120/minute", key_func=get_user_or_ip_key)
def preview_document_template_data(
    request: Request,
    kind: str,
    layout: str,
    data: DocumentTemplateOptionsIn,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_documents_guard(PermissionLevel.view)),
):
    """The live preview's content (package 19): every figure from the backend."""
    return DocumentTemplateService(db).preview_data(user, kind, layout, data)


# --- Payroll letters and the employee portal ---------------------------------------------

payroll_letters_router = APIRouter(prefix="/payroll/letters", tags=["Payroll — Letters"])


@payroll_letters_router.get("/portal", response_model=PayrollPortalOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def payroll_portal(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.payslips", PermissionLevel.view)),
):
    return PayrollLetterService(db).portal(user.company_id)


@payroll_letters_router.get("/me/revisions", response_model=list[SalaryRevisionItemOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def my_salary_revisions(
    request: Request,
    response: Response,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    response.headers["Cache-Control"] = "private, no-store"
    svc = PayrollLetterService(db)
    svc.require_portal_document(user.company_id, "revision_letter")
    return svc.list_revisions(user.company_id, svc._own_employee(user))


@payroll_letters_router.get("/me/revisions/{salary_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def my_revision_letter(
    request: Request,
    salary_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    return _pdf(*PayrollLetterService(db).revision_letter(user, salary_id, None))


@payroll_letters_router.get("/me/bonuses", response_model=list[BonusLetterItemOut])
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def my_bonuses(
    request: Request,
    response: Response,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    response.headers["Cache-Control"] = "private, no-store"
    svc = PayrollLetterService(db)
    svc.require_portal_document(user.company_id, "bonus_letter")
    return svc.list_bonuses(user.company_id, svc._own_employee(user), own=True)


@payroll_letters_router.get("/me/bonuses/{adjustment_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def my_bonus_letter(
    request: Request,
    adjustment_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(require_permission("payroll.statements", PermissionLevel.view)),
):
    return _pdf(*PayrollLetterService(db).bonus_letter(user, adjustment_id, None))


def _hr_statements():
    return require_permission("payroll.statements", PermissionLevel.view, PermissionScope.company)


@payroll_letters_router.get(
    "/employees/{employee_id}/revisions", response_model=list[SalaryRevisionItemOut]
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def employee_salary_revisions(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_hr_statements()),
):
    response.headers["Cache-Control"] = "private, no-store"
    svc = PayrollLetterService(db)
    return svc.list_revisions(user.company_id, svc._employee(user, employee_id))


@payroll_letters_router.get("/employees/{employee_id}/revisions/{salary_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def employee_revision_letter(
    request: Request,
    employee_id: uuid.UUID,
    salary_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_hr_statements()),
):
    return _pdf(*PayrollLetterService(db).revision_letter(user, salary_id, employee_id))


@payroll_letters_router.get(
    "/employees/{employee_id}/bonuses", response_model=list[BonusLetterItemOut]
)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def employee_bonuses(
    request: Request,
    response: Response,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_hr_statements()),
):
    response.headers["Cache-Control"] = "private, no-store"
    svc = PayrollLetterService(db)
    return svc.list_bonuses(user.company_id, svc._employee(user, employee_id), own=False)


@payroll_letters_router.get("/employees/{employee_id}/bonuses/{adjustment_id}/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def employee_bonus_letter(
    request: Request,
    employee_id: uuid.UUID,
    adjustment_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_hr_statements()),
):
    return _pdf(*PayrollLetterService(db).bonus_letter(user, adjustment_id, employee_id))


@payroll_letters_router.get("/employees/{employee_id}/final-settlement/pdf")
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def employee_final_settlement_statement(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(_hr_statements()),
):
    return _pdf(*PayrollLetterService(db).fnf_statement(user, employee_id))


# --- WP44: an employee's statutory numbers ----------------------------------------------

statutory_ids_router = APIRouter(
    prefix="/payroll/statutory-ids", tags=["Payroll — Statutory numbers"]
)


@statutory_ids_router.get("/me", response_model=EmployeeStatutoryIdsOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def my_statutory_ids(
    request: Request,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.statements", PermissionLevel.view, PermissionScope.own)
    ),
):
    return StatutoryIdsService(db).mine(user)


@statutory_ids_router.get("/{employee_id}", response_model=EmployeeStatutoryIdsOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def employee_statutory_ids(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.statements", PermissionLevel.view, PermissionScope.company)
    ),
):
    return StatutoryIdsService(db).get(user, employee_id)


@statutory_ids_router.put("/{employee_id}", response_model=EmployeeStatutoryIdsOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_employee_statutory_ids(
    request: Request,
    employee_id: uuid.UUID,
    data: EmployeeStatutoryIdsUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.salary", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return StatutoryIdsService(db).update(user, employee_id, data)


# --- WP45: an employee's own PF settings --------------------------------------------------

pf_settings_router = APIRouter(prefix="/payroll/employees", tags=["Payroll — PF settings"])


@pf_settings_router.get("/{employee_id}/pf-settings", response_model=EmployeePfSettingsOut)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def employee_pf_settings(
    request: Request,
    employee_id: uuid.UUID,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.salary", PermissionLevel.view, PermissionScope.company)
    ),
):
    return EmployeePfSettingsService(db).get(user, employee_id)


@pf_settings_router.put("/{employee_id}/pf-settings", response_model=EmployeePfSettingsOut)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def update_employee_pf_settings(
    request: Request,
    employee_id: uuid.UUID,
    data: EmployeePfSettingsUpdate,
    db: Session = Depends(get_tenant_db),
    user: User = Depends(
        require_permission("payroll.salary", PermissionLevel.operate, PermissionScope.company)
    ),
):
    return EmployeePfSettingsService(db).update(user, employee_id, data)


dashboard_router = APIRouter(prefix="/payroll/dashboard", tags=["Payroll — Dashboard"])
_DASHBOARD = Depends(
    require_permission("payroll.dashboard", PermissionLevel.view, PermissionScope.company)
)


@dashboard_router.get("", response_model=PayrollDashboard)
def get_payroll_dashboard(
    run_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    db: Session = Depends(get_tenant_db),
    user: User = _DASHBOARD,
):
    """L22: read-only. Every figure is computed here and respects the filter."""
    return PayrollDashboardService(db).dashboard(
        user.company_id, run_id, department_id, location_id
    )


@dashboard_router.get("/rows", response_model=list[DashboardRow])
def get_payroll_dashboard_rows(
    run_id: uuid.UUID,
    department_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    db: Session = Depends(get_tenant_db),
    user: User = _DASHBOARD,
):
    """The rows behind a dashboard chart."""
    return PayrollDashboardService(db).rows(user.company_id, run_id, department_id, location_id)
