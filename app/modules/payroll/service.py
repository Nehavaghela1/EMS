import dataclasses
import functools
import logging
import uuid
from calendar import monthrange
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal, cast

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.approval_authority import DEFAULT_FORBIDDEN_MESSAGE, can_approve_for
from app.core.config import settings
from app.core.email_templates import payslip_email
from app.core.encryption import (
    TAX_ID_AAD_COLUMN,
    DecryptionFailedError,
    decrypt_field,
    encrypt_field,
)
from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.locale import company_date_formatter, company_name_formatter
from app.core.money_format import (
    amount_in_words,
    currency_symbol,
    format_money,
    money_with_code,
    pay_period_text,
)
from app.core.pagination import PageParams
from app.core.payroll_packs import (
    SCHEME_NAMES,
    SWITCH_SCHEMES,
    basic_or_fallback,
    contribution_on,
    contributions,
    employee_id_fields,
    employee_id_problem,
    employer_id_fields,
    employer_id_problem,
    excluded,
    fiscal_year_label,
    fiscal_year_start_month,
    fiscal_year_start_year,
    pack_for,
    rate_row_schemes,
    rated_schemes,
    switch_defaults,
)
from app.core.regions import (
    COUNTRY_REGIONS_MAP,
    DEFAULT_COUNTRY,
    allowed_country_codes,
    canonical_country,
    canonical_state,
    country_name,
    is_payroll_ready,
)
from app.core.roles import HR_LEVEL_ROLES
from app.core.time import utcnow
from app.core.timezone import company_timezone, company_today, local_date
from app.modules.hr.models import Employee, EmploymentType, ResignationStatus
from app.modules.hr.repository import (
    DepartmentRepository,
    EmployeeRepository,
    EmployeeSectionRepository,
)
from app.modules.identity.models import (
    AttendancePayMode,
    PayrollWorkingDaysBasis,
    User,
    UserRole,
    WorkedHoursBasis,
)
from app.modules.identity.repository import (
    CompanyRepository,
    CompanySettingsRepository,
    UserRepository,
)
from app.modules.identity.service import CompanySettingsReader, SettingsService
from app.modules.payroll.models import (
    CalculationType,
    EmployeeBankAccount,
    EmployeeSalary,
    PayrollItem,
    PayrollRun,
    PayrollRunStatus,
    PayrollRunType,
    PayrollRunValidation,
    PercentageOf,
    PtSlab,
    Reimbursement,
    ReimbursementStatus,
    SalaryComponent,
    SalaryComponentType,
    SalaryRevisionProposal,
    SalaryStructure,
    StatutoryConfig,
    StatutoryRate,
    TaxRegime,
    TaxSlab,
)
from app.modules.payroll.payment_files import PAYMENT_FILE_FORMATS, PaymentLine
from app.modules.payroll.payslip_engine import (
    ROUNDING_CENT,
    TAX_LINE_CODE,
    TWO_PLACES,
    ComponentSpec,
    ContributionSpec,
    EsiRateSpec,
    MissingRateError,
    OneOffLine,
    PayslipInput,
    PfRateSpec,
    PTSlabSpec,
    SalarySegment,
    StatutoryConfigSpec,
    TaxSlabSpec,
    calculate_payslip,
    statutory_deduction_codes,
)
from app.modules.payroll.repository import (
    EmployeeBankAccountRepository,
    EmployeePfSettingsRepository,
    EmployeeSalaryRepository,
    PayrollItemRepository,
    PayrollRunPaymentRepository,
    PayrollRunRepository,
    PtSlabRepository,
    ReimbursementRepository,
    SalaryComponentRepository,
    SalaryStructureRepository,
    StatutoryConfigRepository,
    StatutoryIdsRepository,
    StatutoryRateRepository,
    TaxSlabRepository,
)
from app.modules.payroll.schemas import (
    IBAN,
    AnnualEarningsMonthInfo,
    AnnualEarningsResponse,
    AnnualEarningsRowItem,
    BankAccountRequest,
    BankAccountResponse,
    EmployeePfSettingsOut,
    EmployeePfSettingsUpdate,
    EmployeeStatutoryIdsOut,
    EmployeeStatutoryIdsUpdate,
    PayrollPaymentRecordRequest,
    PayrollReadiness,
    PayrollRunAttendanceRelockRequest,
    PayrollRunAttendanceUnlockRequest,
    PayrollRunCreateRequest,
    PtSlabPutRequest,
    RaiseProposalCreate,
    RaiseProposalOut,
    ReadinessCheck,
    ReadinessItem,
    ReimbursementCreateRequest,
    ReimbursementReviewRequest,
    SalaryAssignRequest,
    SalaryCertificateComponent,
    SalaryCertificateResponse,
    SalaryComponentAmount,
    SalaryComponentCreateRequest,
    SalaryStructureCreateRequest,
    SalaryStructureUpdateRequest,
    SendPayslipsRecipientResult,
    SendPayslipsResponse,
    StatutoryConfigResponse,
    StatutoryConfigUpdateRequest,
    StatutoryIdField,
    StatutoryRateCreateRequest,
    StatutoryRateResponse,
    TaxSlabPostRequest,
    TaxWorksheetColumnItem,
    TaxWorksheetResponse,
    TaxWorksheetSlabRow,
    is_masked_account_number,
    mask_payout_account_number,
)
from app.modules.payroll.xlsx_export import generate_annual_earnings_xlsx
from app.modules.platform.service import AuditService, NotificationService
from app.modules.time_leave.models import AttendanceStatus, Leave
from app.modules.time_leave.repository import AttendanceRepository, LeaveRepository
from app.modules.time_leave.service import (
    LeaveService,
    require_deciding_role,
    verify_approval_authority,
)
from app.workers.tasks.email import send_email_task

logger = logging.getLogger(__name__)

#: WP40: statutory_configs.pt_state_source values.
PT_SOURCE_COMPANY = "company"
PT_SOURCE_WORK_LOCATION = "work_location"


def pay_date_for(
    year: int, month: int, rule: str, day_of_next_month: int, working_dates: Sequence[date]
) -> date:
    """WP40: the day a month's salary is paid, from the company's pay-day settings.
    "last_working_day": the last of the month's working dates (the last day of the month
    when it has none); "last_day": the month's last day; "day_of_next_month": that day of
    the following month."""
    last = date(year, month, monthrange(year, month)[1])
    if rule == "day_of_next_month":
        nxt_year, nxt_month = (year + 1, 1) if month == 12 else (year, month + 1)
        return date(nxt_year, nxt_month, day_of_next_month)
    if rule == "last_working_day":
        in_month = [d for d in working_dates if d.year == year and d.month == month]
        return max(in_month) if in_month else last
    return last


class InvalidStructureError(AppError):
    """A structure's own components are internally inconsistent — a
    business-rule violation (400), not a request-body schema failure (422,
    reserved for FastAPI's own RequestValidationError)."""

    status_code = 400
    code = "invalid_structure"


class SalaryOverlapError(ConflictError):
    """Spec 7.6: no two employee_salaries rows for the same employee may
    overlap."""

    code = "salary_overlap"


class InsufficientCtcError(AppError):
    """Spec 19 WP-16 gate: percentage + fixed earnings must not exceed the
    CTC being assigned — a negative `balance` component means the
    structure was over-allocated for this specific CTC."""

    status_code = 400
    code = "insufficient_ctc"


# A structure's Basic-equivalent component must carry this exact code for
# `percentage_of=basic` components (e.g. HRA) to resolve against it — the
# same "stable key the engine reads" role Spec 7.6 assigns to `code` for
# every component (BASIC, HRA, EPF_EE, ...). Documented here once rather
# than repeated at every call site.
BASIC_CODE = "BASIC"


def _round(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


NO_SALARY_MESSAGE = "No salary is currently assigned to this employee."


def _name_taken(name: str) -> str:
    return f"A salary structure named '{name}' already exists."


class SalaryStructureService:
    """Routes 78-82 (Spec 10.6)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = SalaryStructureRepository(db)
        self.component_repo = SalaryComponentRepository(db)
        self.run_repo = PayrollRunRepository(db)
        self.audit = AuditService(db)

    def _get_or_404(self, company_id: uuid.UUID, structure_id: uuid.UUID) -> SalaryStructure:
        structure = self.repo.get_by_id(structure_id, company_id)
        if structure is None:
            raise NotFoundError("Salary structure not found.")
        return structure

    def _assert_name_free(
        self, company_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
    ) -> None:
        if self.repo.get_by_name(company_id, name, exclude_id) is not None:
            raise ConflictError(_name_taken(name))

    def _add_components(
        self,
        company_id: uuid.UUID,
        structure_id: uuid.UUID,
        components: list[SalaryComponentCreateRequest],
    ) -> None:
        for c in components:
            self.component_repo.create(
                company_id=company_id,
                structure_id=structure_id,
                name=c.name,
                code=c.code,
                type=c.type,
                calculation_type=c.calculation_type,
                value=c.value,
                percentage_of=c.percentage_of,
                is_taxable=c.is_taxable,
                is_statutory=c.is_statutory,
                display_order=c.display_order,
                in_pf_wage=c.in_pf_wage,
                in_esi_wage=c.in_esi_wage,
                is_prorated=c.is_prorated,
                rounding=c.rounding,
                hide_when_zero=c.hide_when_zero,
                payslip_name=c.payslip_name,
                pf_below_ceiling_only=c.pf_below_ceiling_only,
            )

    def _scope_fields(
        self,
        company_id: uuid.UUID,
        data: SalaryStructureCreateRequest | SalaryStructureUpdateRequest,
    ) -> dict[str, Any]:
        """WP40: the scope lists sent, de-duplicated, each id checked to be this company's.
        An unknown id is refused (422) without saying whether it exists elsewhere."""
        sent = data.model_fields_set
        fields: dict[str, list[uuid.UUID]] = {}
        for name in ("location_ids", "department_ids", "group_ids"):
            if name in sent:
                fields[name] = list(dict.fromkeys(getattr(data, name) or []))
        if not fields:
            return {}
        known = self.repo.known_scope_ids(
            company_id,
            fields.get("location_ids", []),
            fields.get("department_ids", []),
            fields.get("group_ids", []),
        )
        labels = {"location_ids": "location", "department_ids": "department", "group_ids": "group"}
        for (name, label), found in zip(labels.items(), known, strict=True):
            unknown = [i for i in fields.get(name, []) if i not in found]
            if unknown:
                raise ValidationError(f"Unknown {label}: {unknown[0]}.", details={"field": name})
        return dict(fields)

    def _assert_assigned_salaries_stay_valid(
        self,
        company_id: uuid.UUID,
        structure_id: uuid.UUID,
        components: list[SalaryComponentCreateRequest],
    ) -> None:
        """An edit may not make a salary that is in force today, or starts later, refuse its
        own CTC check (Spec 19 WP-16 gate)."""
        salaries = self.repo.list_current_and_future_salaries(
            structure_id, company_id, company_today(self.db, company_id, now=utcnow())
        )
        earnings = [
            SalaryComponent(
                id=uuid.uuid4(),
                code=c.code,
                name=c.name,
                type=c.type,
                calculation_type=c.calculation_type,
                value=c.value,
                percentage_of=c.percentage_of,
            )
            for c in components
            if c.type == SalaryComponentType.earning
        ]
        broken = 0
        for salary in salaries:
            try:
                check_ctc_covers_earnings(earnings, salary.ctc)
            except InsufficientCtcError:
                broken += 1
        if broken:
            raise ConflictError(
                f"This edit would make {broken} {'salary' if broken == 1 else 'salaries'} "
                "on this structure invalid. Revise those salaries first."
            )

    @staticmethod
    def _validate_components(components: list[SalaryComponentCreateRequest]) -> None:
        """Structural sanity, checkable without a concrete CTC (Spec 19
        WP-16 gate's other half — the CTC-dependent "sums to 100%" check
        happens at assignment time, in assign_salary, where a real CTC
        exists to check it against)."""
        codes = [c.code for c in components]
        if len(codes) != len(set(codes)):
            raise InvalidStructureError("Component codes must be unique within a structure.")

        balance_count = sum(1 for c in components if c.calculation_type == CalculationType.balance)
        if balance_count > 1:
            raise InvalidStructureError("A structure may have at most one `balance` component.")
        for c in components:
            # WP40: the balance absorbs the rounding of every other line and is cut for unpaid
            # days with them, so it is always prorated and rounded to the cent.
            if c.calculation_type == CalculationType.balance and (
                not c.is_prorated or c.rounding != ROUNDING_CENT
            ):
                raise InvalidStructureError(
                    f"Component '{c.code}' is the balance: it is always cut for unpaid days "
                    "and rounded to the cent."
                )
            if c.type != SalaryComponentType.earning and (
                c.in_pf_wage or not c.is_prorated or c.rounding != ROUNDING_CENT
            ):
                raise InvalidStructureError(
                    f"Component '{c.code}' is not an earning: wage, proration and rounding "
                    "settings apply to earnings only."
                )

        percentage_of_ctc_total = Decimal("0")
        for c in components:
            if c.calculation_type == CalculationType.percentage:
                if c.value is None or c.percentage_of is None:
                    raise InvalidStructureError(
                        f"Component '{c.code}' is percentage-based and needs both value and "
                        "percentage_of."
                    )
                if c.percentage_of == PercentageOf.ctc:
                    percentage_of_ctc_total += c.value
            elif c.calculation_type == CalculationType.fixed:
                if c.value is None:
                    raise InvalidStructureError(f"Component '{c.code}' is fixed and needs a value.")
            elif c.calculation_type == CalculationType.statutory:
                if not c.is_statutory:
                    raise InvalidStructureError(
                        f"Component '{c.code}' is calculation_type=statutory and must have "
                        "is_statutory=true."
                    )
            elif c.calculation_type == CalculationType.balance:
                if c.value is not None:
                    raise InvalidStructureError(
                        f"Component '{c.code}' is calculation_type=balance and must not carry a "
                        "value — balance is whatever remains of CTC, computed at assignment time."
                    )

        if percentage_of_ctc_total > 100:
            raise InvalidStructureError(
                f"Percentage-of-CTC components sum to {percentage_of_ctc_total}%, over 100%."
            )

        has_percentage_of_basic = any(
            c.calculation_type == CalculationType.percentage
            and c.percentage_of == PercentageOf.basic
            for c in components
        )
        if has_percentage_of_basic and BASIC_CODE not in codes:
            raise InvalidStructureError(
                f"A component uses percentage_of=basic but no component is coded '{BASIC_CODE}'."
            )

    def create_structure(
        self, company_id: uuid.UUID, data: SalaryStructureCreateRequest, actor: User
    ) -> SalaryStructure:
        self._validate_components(data.components)
        self._assert_name_free(company_id, data.name)
        scope = self._scope_fields(company_id, data)
        try:
            structure = self.repo.create(
                company_id=company_id,
                name=data.name,
                country=data.country,
                level=data.level,
                restrict_to_scope=data.restrict_to_scope,
                created_by=actor.id,
                updated_by=actor.id,
                **scope,
            )
        except IntegrityError as exc:
            # Two requests passed the look-up above at the same moment; the unique index decided.
            self.db.rollback()
            raise ConflictError(_name_taken(data.name)) from exc
        self._add_components(company_id, structure.id, data.components)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SALARY_STRUCTURE_CREATED",
            entity_type="salary_structure",
            entity_id=structure.id,
            details={"structure_id": str(structure.id), "component_count": len(data.components)},
        )
        self.db.commit()
        reloaded = self.repo.get_by_id(structure.id, company_id)  # reload with components
        assert reloaded is not None
        return reloaded

    def list_structures(
        self, company_id: uuid.UUID, page_params: PageParams
    ) -> tuple[list[SalaryStructure], int, int]:
        return self.repo.list_structures(company_id, page_params)

    def get_structure(self, company_id: uuid.UUID, structure_id: uuid.UUID) -> SalaryStructure:
        return self._get_or_404(company_id, structure_id)

    def update_structure(
        self,
        company_id: uuid.UUID,
        structure_id: uuid.UUID,
        data: SalaryStructureUpdateRequest,
        actor: User,
    ) -> SalaryStructure:
        structure = self._get_or_404(company_id, structure_id)
        updates = data.model_dump(exclude={"version", "components"}, exclude_unset=True)
        # The caller states the edition it read. If the row has moved on since,
        # saving would wipe out whoever edited it in between with nobody told,
        # so the edit is refused and the person is asked to reload.
        if data.version is not None and data.version != structure.version:
            raise ConflictError(
                "This salary structure was changed by someone else while you were "
                "editing it. Reload the structure and apply your change again."
            )
        # Every check runs before the first write, so a refused edit changes nothing.
        updates.update(self._scope_fields(company_id, data))
        if "name" in updates:
            self._assert_name_free(company_id, updates["name"], exclude_id=structure.id)
        if data.components is not None:
            self._validate_components(data.components)
            if self.run_repo.count_in_flight(company_id):
                raise ConflictError(
                    "Components cannot be edited while a payroll run is processing or "
                    "waiting for approval."
                )
            self._assert_assigned_salaries_stay_valid(company_id, structure.id, data.components)

        # Named before the bookkeeping columns join them, so the audit row lists
        # what the person actually changed.
        changed_fields = sorted(updates.keys())
        if updates or data.components is not None:
            # The counter moves on every accepted edit, components included, so
            # a page holding the old edition cannot save over this one.
            updates["version"] = structure.version + 1
            updates["updated_by"] = actor.id
            try:
                self.repo.update(structure, **updates)
            except IntegrityError as exc:
                self.db.rollback()
                raise ConflictError(_name_taken(updates.get("name", ""))) from exc
        details: dict = {"structure_id": str(structure.id)}
        fields = changed_fields
        if data.components is not None:
            self.component_repo.delete_all_for_structure(structure.id, company_id)
            self._add_components(company_id, structure.id, data.components)
            fields = sorted([*fields, "components"])
            details["component_count"] = len(data.components)
        details["fields"] = fields

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SALARY_STRUCTURE_UPDATED",
            entity_type="salary_structure",
            entity_id=structure.id,
            details=details,
        )
        self.db.commit()
        reloaded = self.repo.get_by_id(structure.id, company_id)
        assert reloaded is not None
        return reloaded

    def delete_structure(self, company_id: uuid.UUID, structure_id: uuid.UUID, actor: User) -> None:
        structure = self._get_or_404(company_id, structure_id)
        in_use = len(
            self.repo.list_current_and_future_salaries(
                structure.id, company_id, company_today(self.db, company_id, now=utcnow())
            )
        )
        if in_use:
            raise ConflictError(
                f"Cannot delete this structure: {in_use} current or future "
                f"{'salary uses' if in_use == 1 else 'salaries use'} it."
            )
        self.repo.soft_delete(structure)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SALARY_STRUCTURE_DELETED",
            entity_type="salary_structure",
            entity_id=structure.id,
            details={"structure_id": str(structure.id)},
        )
        self.db.commit()


def _resolve_earning_amounts(
    earnings: list[SalaryComponent], ctc: Decimal
) -> dict[uuid.UUID, Decimal]:
    """Percentage-of-CTC and fixed earnings first, then percentage-of-BASIC
    (which needs Basic's own resolved rupee amount), then `balance` absorbs
    whatever remains of the CTC. The one place this resolution logic lives
    — both resolve_earning_breakdown (for display) and assign_salary (for
    the CTC-sufficiency gate) call this, so there is exactly one balance
    calculation to get right, not two that could drift apart.
    """
    resolved: dict[uuid.UUID, Decimal] = {}
    basic_amount: Decimal | None = None

    for c in earnings:
        # value is only nullable for balance/statutory components (Spec
        # 7.6); _validate_components already guarantees a percentage or
        # fixed component always carries one — the asserts below are for
        # mypy, not a runtime possibility this branch actually hits.
        if c.calculation_type == CalculationType.percentage and c.percentage_of == PercentageOf.ctc:
            assert c.value is not None
            amount = _round(ctc * c.value / Decimal("100"))
            resolved[c.id] = amount
            if c.code == BASIC_CODE:
                basic_amount = amount
        elif c.calculation_type == CalculationType.fixed:
            assert c.value is not None
            resolved[c.id] = _round(c.value)

    for c in earnings:
        if (
            c.calculation_type == CalculationType.percentage
            and c.percentage_of == PercentageOf.basic
        ):
            assert c.value is not None
            base = basic_amount if basic_amount is not None else Decimal("0")
            resolved[c.id] = _round(base * c.value / Decimal("100"))

    non_balance_total = sum(resolved.values(), Decimal("0"))
    balance_component = next(
        (c for c in earnings if c.calculation_type == CalculationType.balance), None
    )
    if balance_component is not None:
        resolved[balance_component.id] = _round(ctc - non_balance_total)

    return resolved


def resolve_earning_breakdown(
    components: list[SalaryComponent], ctc: Decimal
) -> tuple[list[SalaryComponentAmount], list[SalaryComponentAmount], Decimal]:
    """The structural (non-statutory) part of a salary breakdown — resolves
    earnings against a concrete CTC via `_resolve_earning_amounts`.
    Deductions are listed but never computed here — is_statutory ones
    (PF/ESI/PT/TDS) are the payslip engine's job (WP-18), not this
    session's.
    """
    earnings = [c for c in components if c.type == SalaryComponentType.earning]
    deductions = [c for c in components if c.type == SalaryComponentType.deduction]
    resolved = _resolve_earning_amounts(earnings, ctc)

    earning_amounts = [
        SalaryComponentAmount(
            code=c.code,
            name=c.name,
            type=c.type,
            amount=resolved.get(c.id) if c.calculation_type != CalculationType.statutory else None,
            note="Computed by the payroll run, not shown here."
            if c.calculation_type == CalculationType.statutory
            else None,
        )
        for c in sorted(earnings, key=lambda c: c.display_order)
    ]
    deduction_amounts = [
        SalaryComponentAmount(
            code=c.code,
            name=c.name,
            type=c.type,
            amount=None if c.is_statutory else (_round(c.value) if c.value is not None else None),
            note="Computed by the payroll run, not shown here." if c.is_statutory else None,
        )
        for c in sorted(deductions, key=lambda c: c.display_order)
    ]
    gross = sum((a.amount for a in earning_amounts if a.amount is not None), Decimal("0"))
    return earning_amounts, deduction_amounts, gross


def resolve_monthly_earning_breakdown(
    components: list[SalaryComponent], ctc: Decimal
) -> tuple[list[SalaryComponentAmount], list[SalaryComponentAmount], Decimal]:
    """Helper that returns MONTHLY component amounts (annual / 12, ROUND_HALF_UP).
    Used by the tax worksheet projection, salary certificate, and other monthly views
    so monthly figures are consistently derived across all endpoints.
    """
    annual_earnings, deductions, _ = resolve_earning_breakdown(components, ctc)
    monthly_earnings = [
        SalaryComponentAmount(
            code=ea.code,
            name=ea.name,
            type=ea.type,
            amount=_round(ea.amount / Decimal("12")) if ea.amount is not None else None,
            note=ea.note,
        )
        for ea in annual_earnings
    ]
    monthly_gross = sum(
        (a.amount for a in monthly_earnings if a.amount is not None), Decimal("0.00")
    )
    return monthly_earnings, deductions, monthly_gross


def check_ctc_covers_earnings(earning_components: list[SalaryComponent], ctc: Decimal) -> None:
    """Spec 19 WP-16 gate: with a balance component the CTC must be at least the fixed and
    percentage earnings (the balance is what is left and may not go negative); without one the
    earnings must total the CTC exactly. Raises InsufficientCtcError with the numbers."""
    resolved = _resolve_earning_amounts(earning_components, ctc)
    balance_component = next(
        (c for c in earning_components if c.calculation_type == CalculationType.balance), None
    )
    non_balance_total = sum(
        (
            amount
            for cid, amount in resolved.items()
            if balance_component is None or cid != balance_component.id
        ),
        Decimal("0"),
    )
    if balance_component is not None:
        if resolved[balance_component.id] < 0:
            raise InsufficientCtcError(
                f"This structure's fixed and percentage earnings total {non_balance_total}, "
                f"more than the {ctc} CTC being assigned.",
                details={"required_minimum": str(non_balance_total)},
            )
    elif non_balance_total != _round(ctc):
        raise InsufficientCtcError(
            f"This structure has no `balance` component, and its earnings total "
            f"{non_balance_total}, not the {ctc} CTC being assigned.",
            details={"components_total": str(non_balance_total)},
        )


def structure_match(
    structure: SalaryStructure, employee: Employee, group_ids: set[uuid.UUID]
) -> list[str] | None:
    """WP40: what a structure matched an employee on, or None when it does not fit. Every
    scope list that is set must hold the employee (any one group of the list is enough), and
    a level, when set, must be the employee's (ignoring case)."""
    matched: list[str] = []
    if structure.location_ids:
        if employee.location_id not in structure.location_ids:
            return None
        matched.append("location")
    if structure.department_ids:
        if employee.department_id not in structure.department_ids:
            return None
        matched.append("department")
    if structure.group_ids:
        if not group_ids.intersection(structure.group_ids):
            return None
        matched.append("group")
    if structure.level:
        if (employee.level or "").lower() != structure.level.lower():
            return None
        matched.append("level")
    return matched


class EmployeeSalaryService:
    """Route 83-84 (Spec 10.6)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = EmployeeSalaryRepository(db)
        self.structure_repo = SalaryStructureRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.payroll_item_repo = PayrollItemRepository(db)
        self.audit = AuditService(db)

    def assign_salary(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, data: SalaryAssignRequest, actor: User
    ) -> tuple[EmployeeSalary, SalaryStructure, list, list, Decimal]:
        target_company_id = company_id
        # The employee row is locked first: two assignments for one employee queue up here, so
        # the second one sees the first one's row when it looks for overlaps.
        employee = self.employee_repo.get_by_id_for_update(employee_id, target_company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")

        structure = self.structure_repo.get_by_id(data.structure_id, target_company_id)
        if structure is None:
            raise NotFoundError("Salary structure not found.")
        if not structure.is_active:
            raise ConflictError("This salary structure is inactive and cannot be assigned.")
        if (
            structure.restrict_to_scope
            and structure_match(
                structure, employee, self._employee_groups(company_id, employee.id, [structure])
            )
            is None
        ):
            raise ValidationError(
                f"The salary structure '{structure.name}' is only for the locations, "
                "departments, groups or level it is set to, and this employee is not in them.",
                details={"field": "structure_id"},
            )

        if self.repo.count_for_employee(employee_id, target_company_id) and not (
            data.revision_reason
        ):
            raise ValidationError("A reason is required when revising an existing salary.")

        # A new salary is open-ended, so it overlaps every existing row that is still open or
        # ends on/after its start. The one open-ended row that started earlier is closed below;
        # everything else is a conflict.
        open_ended = None
        for row in self.repo.get_overlapping(employee_id, target_company_id, data.effective_from):
            if row.effective_to is None:
                if row.effective_from >= data.effective_from:
                    raise SalaryOverlapError(
                        "Cannot assign salary with effective_from on or before "
                        "existing open-ended salary. Existing salary starts on "
                        f"{row.effective_from.isoformat()}."
                    )
                open_ended = row
            else:
                raise SalaryOverlapError(
                    f"This overlaps an existing salary period "
                    f"({row.effective_from.isoformat()} to {row.effective_to.isoformat()})."
                )

        # History that a payslip already relies on is not rewritten: no start in, or before, a
        # month that an approved or paid run has already paid this employee for.
        paid = self.payroll_item_repo.first_released_month_from(
            employee_id, target_company_id, data.effective_from.year, data.effective_from.month
        )
        if paid is not None:
            raise ConflictError(
                f"This employee has already been paid for {paid[1]:02d}/{paid[0]} by an approved "
                "or paid payroll run. Choose a start date after that month."
            )

        # Validate the CTC actually covers the structure's fixed + percentage
        # earnings before committing anything (Spec 19 WP-16 gate): with a
        # balance component, the CTC must be at least the non-balance total
        # (balance is then whatever's left, and must not go negative);
        # without one, the earnings must total the CTC exactly.
        earning_components = [
            c for c in structure.components if c.type == SalaryComponentType.earning
        ]
        check_ctc_covers_earnings(earning_components, data.ctc)

        # Closing the old row and creating the new one are one save: any failure rolls both back.
        try:
            if open_ended is not None:
                self.repo.close(open_ended, data.effective_from - timedelta(days=1))
            salary = self.repo.create(
                company_id=target_company_id,
                employee_id=employee_id,
                structure_id=data.structure_id,
                ctc=data.ctc,
                hourly_rate=data.hourly_rate,
                effective_from=data.effective_from,
                revision_reason=data.revision_reason,
                created_by=actor.id,
            )
            self.audit.record(
                company_id=target_company_id,
                actor=actor,
                action="EMPLOYEE_SALARY_ASSIGNED",
                entity_type="employee_salary",
                entity_id=salary.id,
                details={
                    "employee_id": str(employee_id),
                    "structure_id": str(data.structure_id),
                    "effective_from": data.effective_from.isoformat(),
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            if "ex_employee_salaries_no_overlap" in str(exc.orig):
                raise SalaryOverlapError(
                    "This overlaps an existing salary period for this employee."
                ) from exc
            raise
        except Exception:
            self.db.rollback()
            raise
        earnings, deductions, gross = resolve_earning_breakdown(structure.components, salary.ctc)
        return salary, structure, earnings, deductions, gross

    def _employee_groups(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        structures: list[SalaryStructure],
    ) -> set[uuid.UUID]:
        """The groups named on these structures that hold the employee right now."""
        from app.modules.hr.service import GroupService

        wanted = {g for s in structures for g in (s.group_ids or [])}
        if not wanted:
            return set()
        groups = GroupService(self.db)
        found: set[uuid.UUID] = set()
        for group_id in wanted:
            try:
                if groups.is_member(company_id, group_id, employee_id):
                    found.add(group_id)
            except NotFoundError:
                continue  # a group deleted since the structure named it holds nobody
        return found

    def suggest_structures(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[tuple[SalaryStructure, list[str] | None]]:
        """WP40: the active structures for the employee's salary screen. Those that fit come
        first, most specific first (the most things matched), then by name; a structure meant
        for anyone fits everyone. A structure that does not fit is listed after them (matched
        None), unless it is limited to its scope, when it is left out."""
        employee = self.employee_repo.get_by_id(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        structures = self.structure_repo.list_active(company_id)
        groups = self._employee_groups(company_id, employee.id, structures)
        fits: list[tuple[SalaryStructure, list[str]]] = []
        others: list[tuple[SalaryStructure, list[str] | None]] = []
        for structure in structures:
            matched = structure_match(structure, employee, groups)
            if matched is not None:
                fits.append((structure, matched))
            elif not structure.restrict_to_scope:
                others.append((structure, None))
        fits.sort(key=lambda f: (-len(f[1]), f[0].name.lower()))
        others.sort(key=lambda f: f[0].name.lower())
        return [*fits, *others]

    def get_current_salary(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, current_user: User
    ) -> tuple[EmployeeSalary, SalaryStructure, list, list, Decimal]:
        """Route 84: Own, HR, Super Admin."""
        employee, lookup_company_id = self._employee_visible_to(
            company_id, employee_id, current_user
        )
        from app.core.timezone import company_today

        salary = self.repo.get_in_force(
            employee_id, lookup_company_id, company_today(self.db, lookup_company_id)
        )
        if salary is None:
            raise NotFoundError(NO_SALARY_MESSAGE)
        # A structure deleted after the salary was assigned still describes that salary.
        structure = self.structure_repo.get_by_id_including_deleted(
            salary.structure_id, lookup_company_id
        )
        if structure is None:
            raise NotFoundError("Salary structure not found.")
        self._audit_hr_view(lookup_company_id, employee, current_user, "employee_salary")
        earnings, deductions, gross = resolve_earning_breakdown(structure.components, salary.ctc)
        return salary, structure, earnings, deductions, gross

    def list_history(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        current_user: User,
        page_params: PageParams,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> tuple[list[tuple[EmployeeSalary, str]], int, int]:
        """Every salary row of an employee, newest first, with its structure's name."""
        if from_date is not None and to_date is not None and from_date > to_date:
            raise ValidationError("from_date must not be after to_date.")
        employee, lookup_company_id = self._employee_visible_to(
            company_id, employee_id, current_user
        )
        rows, total, pages = self.repo.list_history(
            employee_id, lookup_company_id, page_params, from_date, to_date
        )
        names = self.repo.structure_names([r.structure_id for r in rows], lookup_company_id)
        self._audit_hr_view(lookup_company_id, employee, current_user, "employee_salary_history")
        return [(r, names.get(r.structure_id, "")) for r in rows], total, pages

    def _employee_visible_to(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, current_user: User
    ) -> tuple[Employee, uuid.UUID]:
        """Own salary, or owner / HR admin for anyone in the company. A
        manager gets no access, not even to a direct report. Another company's employee and a
        missing one are the same 404."""
        employee = self.employee_repo.get_by_id_any_status(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        is_hr = current_user.role in HR_LEVEL_ROLES
        is_own = employee.user_id == current_user.id
        if not (is_hr or is_own):
            raise ForbiddenError("You do not have permission to view this employee's salary.")
        return employee, company_id

    def _audit_hr_view(
        self, company_id: uuid.UUID, employee: Employee, viewer: User, entity_type: str
    ) -> None:
        """An owner or HR admin reading someone else's pay leaves one audit row (ids only)."""
        if viewer.role not in (UserRole.hr_admin, UserRole.owner) or employee.user_id == viewer.id:
            return
        self.audit.record(
            company_id=company_id,
            actor=viewer,
            action="SALARY_VIEWED_BY_HR",
            entity_type=entity_type,
            entity_id=employee.id,
            details={"employee_id": str(employee.id)},
        )
        self.db.commit()


# 5.7: only a company's own owner and hr_admin read or change its payout (bank) settings;
# a platform account (super_admin) must not move a company's bank details.
PAYOUT_ROLES = (UserRole.owner, UserRole.hr_admin)
PAYOUT_FIELDS = frozenset(
    {"payout_bank_name", "payout_account_number", "payout_ifsc_code", "payout_enabled"}
)
PAYOUT_ACCOUNT_COLUMN = "payout_account_number"
#: WP34: the company payout account's branch-code field, and an employee account's (the
#: columns keep their names; what the code is called comes from the pack).
PAYOUT_BRANCH_CODE = "payout_ifsc_code"
BRANCH_CODE_FIELD = "ifsc_code"
PAYOUT_FORBIDDEN_MESSAGE = "You do not have permission to view or change the payout settings."

# 5.6 reimbursement claims. The age window and the receipt types are the claim rules the
# business set for this module (input rules, not statutory figures).
MAX_EXPENSE_AGE_DAYS = 90
RECEIPT_FILE_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg"})
MAX_CHAIN_DEPTH = 20
CLAIMS_PAGE_URL = "/payroll/reimbursements"
CLAIM_NOT_FOUND_MESSAGE = "Reimbursement claim not found."
RECEIPT_NOT_FOUND_MESSAGE = "Receipt file not found."
RECEIPT_FORBIDDEN_MESSAGE = "You do not have permission to view this receipt."
RECEIPT_IN_USE_MESSAGE = "This receipt is already attached to another claim."
DUPLICATE_CLAIM_MESSAGE = "A claim for the same date, type and amount already exists."


def scheme_on(config: Any, switch: str, country: str) -> bool:
    """WP27: a statutory switch counts only when the company's country has that scheme, so an
    Indian scheme never reaches a UAE company even if a stored switch says on."""
    return bool(getattr(config, switch)) and not excluded(country, SWITCH_SCHEMES[switch])


class GratuityService:
    """WP27: a country's statutory end-of-service gratuity, from its `gratuity_rules` row.
    Every figure is read from the row; nothing here is a statutory number."""

    def __init__(self, db: Session):
        from app.modules.payroll.repository import GratuityRuleRepository

        self.db = db
        self.repo = GratuityRuleRepository(db)

    def end_of_service(
        self, country: str, monthly_basic: Decimal, hire_date: date, last_day: date
    ) -> Decimal:
        rule = self.repo.get_in_force(country, last_day)
        if rule is None:
            raise MissingRateError(
                f"No end-of-service gratuity rule for {country_name(country)} is in force on "
                f"{last_day}; ask the platform administrator to add it."
            )
        return eosb_amount(rule, monthly_basic, hire_date, last_day)


def eosb_amount(rule: Any, monthly_basic: Decimal, hire_date: date, last_day: date) -> Decimal:
    """Days of basic wage per year of service, tiered, pro rata for a part year, capped.
    Service counts from the joining date to the last working day, both included."""
    days = Decimal((last_day - hire_date).days + 1)
    years = days / rule.days_per_service_year
    if monthly_basic <= 0 or years < rule.min_service_years:
        return Decimal("0.00")
    first = min(years, rule.tier1_years)
    after = max(years - rule.tier1_years, Decimal("0"))
    wage_days = first * rule.tier1_days_per_year + after * rule.tier2_days_per_year
    amount = monthly_basic / rule.days_per_month * wage_days
    amount = min(amount, monthly_basic * rule.cap_months)
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def pf_employer_in_ctc(config: StatutoryConfig, country: str | None) -> bool:
    """WP45: is the employer's PF paid out of the CTC? The company's choice, else the
    country's convention (its pack)."""
    if config.pf_employer_in_ctc is not None:
        return bool(config.pf_employer_in_ctc)
    pack = pack_for(country)
    return pack is not None and any(
        r.shape == "provident_fund" and k in pack.ctc_includes_employer_share
        for k, r in pack.rated_schemes.items()
    )


#: WP44: the employer's registration numbers on statutory_configs, checked per country.
EMPLOYER_ID_COLUMNS = ("tan_number", "pf_establishment_code", "esi_employer_code")


class StatutoryConfigService:
    """Routes 85-86 (Spec 10.6)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = StatutoryConfigRepository(db)
        self.rate_repo = StatutoryRateRepository(db)
        self.company_repo = CompanyRepository(db)
        self.audit = AuditService(db)

    def company_country(self, company_id: uuid.UUID) -> str:
        """The company's country: the one source for which payroll rules apply. The config's
        own `country` column is only a copy made when the row is created."""
        company = self.company_repo.get_by_id(company_id)
        return company.country if company is not None else DEFAULT_COUNTRY

    def get_or_create(self, company_id: uuid.UUID) -> StatutoryConfig:
        """Lazily created on first access with the defaults of the company's country, from
        its pack (WP33): every switch, and the tax regime where the country has one. Rates
        and ceilings are not stored here: they are the platform's effective-dated rows in
        `statutory_rates` (5.2)."""
        config = self.repo.get_by_company(company_id)
        if config is not None:
            return config
        country = self.company_country(company_id)
        pack = pack_for(country)
        regime = {}
        if pack is not None and pack.default_tax_regime is not None:
            regime = {"default_tax_regime": TaxRegime(pack.default_tax_regime)}
        config = self.repo.create(
            company_id=company_id, country=country, **switch_defaults(country), **regime
        )
        self.db.commit()
        return config

    # --- payout settings (5.7) ---------------------------------------------

    def view(
        self, company_id: uuid.UUID, actor: User, *, reveal: bool = False
    ) -> StatutoryConfigResponse:
        """The company's statutory settings. The payout account number is always masked,
        unless `reveal` is set: then the plain number is returned and the reveal is audited
        (every time). Platform accounts never see any payout field."""
        config = self.get_or_create(company_id)
        if not reveal:
            return self._response(config, actor)
        if actor.role not in PAYOUT_ROLES:
            raise ForbiddenError(PAYOUT_FORBIDDEN_MESSAGE)
        number = self._stored_number(config)
        if number is not None:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="PAYOUT_ACCOUNT_REVEALED",
                entity_type="statutory_config",
                entity_id=config.id,
                details={"fields": [PAYOUT_ACCOUNT_COLUMN]},
            )
            self.db.commit()
        return self._response(config, actor, revealed=number)

    def update(
        self, company_id: uuid.UUID, data: StatutoryConfigUpdateRequest, actor: User
    ) -> StatutoryConfigResponse:
        changes = data.model_dump(exclude_unset=True)
        payout_touched = PAYOUT_FIELDS & changes.keys()
        if payout_touched and actor.role not in PAYOUT_ROLES:
            raise ForbiddenError(PAYOUT_FORBIDDEN_MESSAGE)
        config = self.get_or_create(company_id)
        country = self.company_country(company_id)
        for switch, scheme in SWITCH_SCHEMES.items():
            if changes.get(switch) and excluded(country, scheme):
                raise ValidationError(
                    f"{SCHEME_NAMES[scheme]} is not a statutory scheme in {country_name(country)}.",
                    details={"field": switch},
                )
        for field in ("pt_state", "pt_exempt_states"):
            if changes.get(field) and excluded(country, "professional_tax"):
                raise ValidationError(
                    f"{country_name(country)} has no professional tax.", details={"field": field}
                )
        if "scheme_switches" in changes:
            wanted = changes.pop("scheme_switches") or {}
            offered = contributions(country)
            for scheme in wanted:
                if scheme not in offered:
                    raise ValidationError(
                        f"{SCHEME_NAMES.get(scheme, 'That scheme')} is not a scheme a company "
                        f"in {country_name(country)} switches on here.",
                        details={"field": "scheme_switches"},
                    )
            if wanted:
                changes["scheme_switches"] = {
                    **(config.scheme_switches or {}),
                    **{scheme: bool(on) for scheme, on in wanted.items()},
                }
        self._check_professional_tax(config, changes, country)
        # WP45: these two are plain switches; a null is "not sent".
        for field in (
            "pf_edli_in_ctc",
            "pf_prorate_ceiling",
            "payslip_release",
            "statutory_due_days",
        ):
            if field in changes and changes[field] is None:
                changes.pop(field)
        for field in EMPLOYER_ID_COLUMNS:
            problem = employer_id_problem(country, field, changes.get(field))
            if problem:
                raise ValidationError(f"{field}: {problem}", details={"field": field})

        if payout_touched:
            # WP34: the payout account follows the country's rule, as employee accounts do.
            check_bank_identifier(
                country,
                changes.get("payout_account_number"),
                changes.get(PAYOUT_BRANCH_CODE),
                number_field="payout_account_number",
                code_field=PAYOUT_BRANCH_CODE,
                code_required=False,
            )
        number_columns: dict[str, object] = {}
        if "payout_account_number" in changes:
            number_columns = self._number_columns(config, changes.pop("payout_account_number"))

        if payout_touched:
            self._assert_payout_can_be_enabled(config, changes, number_columns, country)

        # Field names only: the audit row never holds a value (not even a masked one).
        fields = sorted([*changes, *([PAYOUT_ACCOUNT_COLUMN] if number_columns else [])])
        if fields:
            self.repo.update(config, **changes, **number_columns, updated_by=actor.id)
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="STATUTORY_CONFIG_UPDATED",
                entity_type="statutory_config",
                entity_id=config.id,
                details={"fields": fields},
            )
            self.db.commit()
        return self._response(config, actor)

    @staticmethod
    def _check_professional_tax(
        config: StatutoryConfig, changes: dict[str, object], country: str
    ) -> None:
        """The professional-tax state is CHOSEN from the states of the company's country (a
        match ignores case and is stored in the canonical spelling); switching professional
        tax on needs a state. Settings that do not touch either are never blocked here."""
        if "pt_state" in changes and changes["pt_state"] is not None:
            canonical = canonical_state(country, str(changes["pt_state"]))
            if canonical is None:
                raise ValidationError(
                    f"The professional-tax state must be one of the states of "
                    f"{country_name(country)} in the shared list.",
                    details={"field": "pt_state"},
                )
            changes["pt_state"] = canonical
        if "pt_exempt_states" in changes:
            # WP40: states the company confirms charge no professional tax, chosen from the
            # same shared list and stored in its spelling.
            exempt: list[str] = []
            for raw in cast("list[str]", changes["pt_exempt_states"] or []):
                found = canonical_state(country, str(raw))
                if found is None:
                    raise ValidationError(
                        f"'{raw}' is not one of the states of {country_name(country)} in the "
                        "shared list.",
                        details={"field": "pt_exempt_states"},
                    )
                if found not in exempt:
                    exempt.append(found)
            changes["pt_exempt_states"] = exempt
        if {"pt_enabled", "pt_state", "pt_state_source"} & changes.keys():
            enabled = changes.get("pt_enabled", config.pt_enabled)
            state = (
                (str(changes["pt_state"]) if changes["pt_state"] else None)
                if "pt_state" in changes
                else config.pt_state
            )
            source = str(changes.get("pt_state_source", config.pt_state_source))
            # By work location the state comes from each employee's location; the company
            # state is then only the fallback for someone with no location state.
            if enabled and not state and source == PT_SOURCE_COMPANY:
                raise ValidationError(
                    "Professional tax is switched on, so a state must be chosen.",
                    details={"field": "pt_state"},
                )

    def _response(
        self, config: StatutoryConfig, actor: User, *, revealed: str | None = None
    ) -> StatutoryConfigResponse:
        country = self.company_country(config.company_id)
        response = StatutoryConfigResponse.model_validate(config)
        pack = pack_for(country)
        response = response.model_copy(
            update={
                "country": country,
                "offered_schemes": sorted(pack.schemes) if pack is not None else [],
                "currency": pack.currency if pack is not None else None,
                "country_name": country_name(country),
                "scheme_switches": {
                    scheme: contribution_on(config.scheme_switches, scheme, country)
                    for scheme in contributions(country)
                },
                "scheme_labels": {
                    scheme: SCHEME_NAMES.get(scheme, rule.label)
                    for scheme, rule in contributions(country).items()
                },
                **{switch: scheme_on(config, switch, country) for switch in SWITCH_SCHEMES},
                "pf_employer_in_ctc": pf_employer_in_ctc(config, country),
                "employer_id_fields": [
                    StatutoryIdField(key=key, label=label, hint=hint)
                    for key, (label, _pattern, hint) in employer_id_fields(country).items()
                ],
                "effective_rates": [
                    StatutoryRateResponse.model_validate(rate)
                    for rate in self.rate_repo.list_in_force(
                        country, company_today(self.db, config.company_id, now=utcnow())
                    )
                ],
            }
        )
        if actor.role not in PAYOUT_ROLES:
            return response.model_copy(
                update={
                    "payout_bank_name": None,
                    "payout_account_number": None,
                    "payout_ifsc_code": None,
                    "payout_enabled": False,
                }
            )
        shown = revealed or mask_payout_account_number(config.payout_account_last4)
        return response.model_copy(update={"payout_account_number": shown})

    @staticmethod
    def _stored_number(config: StatutoryConfig) -> str | None:
        if config.payout_account_number_enc is None:
            return None
        return decrypt_field(
            config.payout_account_number_enc,
            company_id=config.company_id,
            column=PAYOUT_ACCOUNT_COLUMN,
        )

    def _number_columns(self, config: StatutoryConfig, submitted: str | None) -> dict[str, object]:
        """The column values to write for a submitted account number: nothing when the value
        is the mask or the number already stored, a fresh encryption otherwise."""
        if submitted is None:
            if config.payout_account_number_enc is None:
                return {}
            return {"payout_account_number_enc": None, "payout_account_last4": None}
        if is_masked_account_number(submitted):
            stored_last4 = config.payout_account_last4
            if stored_last4 is None or submitted.lstrip("*") not in ("", stored_last4):
                raise ValidationError("The masked account number does not match the stored one.")
            return {}
        if config.payout_account_last4 == submitted[-4:]:
            try:
                if self._stored_number(config) == submitted:
                    return {}
            except DecryptionFailedError:
                pass  # a damaged stored value is replaced by the number just entered
        return {
            "payout_account_number_enc": encrypt_field(
                submitted, company_id=config.company_id, column=PAYOUT_ACCOUNT_COLUMN
            ),
            "payout_account_last4": submitted[-4:],
        }

    @staticmethod
    def _assert_payout_can_be_enabled(
        config: StatutoryConfig,
        changes: dict[str, object],
        number_columns: dict[str, object],
        country: str | None,
    ) -> None:
        enabled = changes.get("payout_enabled", config.payout_enabled)
        if not enabled:
            return
        bank = changes.get("payout_bank_name", config.payout_bank_name)
        code = changes.get(PAYOUT_BRANCH_CODE, getattr(config, PAYOUT_BRANCH_CODE))
        number = number_columns.get("payout_account_number_enc", config.payout_account_number_enc)
        # WP34: the branch code is needed only where the country identifies accounts by it.
        pack = pack_for(country)
        label = pack.branch_code_label if pack is not None else None
        if not (bank and number and (code or label is None)):
            raise ValidationError(
                f"Payout can be enabled only when the bank name, account number and {label} "
                "are all set."
                if label
                else "Payout can be enabled only when the bank name and account number are set."
            )


def attach_money(country: str | None, currency: str | None, items: list[PayrollItem]) -> None:
    """WP34: each payslip carries the unit it was computed in and its net pay in words, the
    country's way, so a screen never guesses either (Spec rule 13 extends to the unit)."""
    for item in items:
        object.__setattr__(item, "currency", currency)
        object.__setattr__(item, "net_pay_in_words", amount_in_words(item.net_salary, country))


def check_bank_identifier(
    country: str | None,
    account_number: str | None,
    branch_code: str | None,
    *,
    number_field: str = "account_number",
    code_field: str = BRANCH_CODE_FIELD,
    code_required: bool = True,
) -> None:
    """WP27/WP34: an account is identified the way its company's country does it: a branch
    code (the pack names it, e.g. India's) and a 9-18 digit number, or an IBAN of that
    country and no branch code where the pack says "iban". Employee accounts and the
    company's payout account both ask here.
    A country with no pack is not checked (it is not payroll ready)."""
    pack = pack_for(country)
    if pack is None:
        return
    is_iban = account_number is not None and IBAN.fullmatch(account_number) is not None
    if pack.bank_identifier != "iban":
        if code_required and branch_code is None:
            raise ValidationError(
                f"{pack.branch_code_label} is required.", details={"field": code_field}
            )
        if is_iban:
            raise ValidationError(
                "Account number must be 9 to 18 digits.", details={"field": number_field}
            )
        return
    if branch_code is not None:
        raise ValidationError(
            f"Accounts in {country_name(pack.country)} have no branch code; give the IBAN.",
            details={"field": code_field},
        )
    if account_number is None or is_masked_account_number(account_number):
        return
    if not (
        is_iban
        and account_number.startswith(pack.country)
        and len(account_number) == pack.iban_length
    ):
        raise ValidationError(
            f"The account number must be a {country_name(pack.country)} IBAN "
            f"({pack.iban_length} characters starting {pack.country}).",
            details={"field": number_field},
        )


_ONE_PAISA = Decimal("0.01")

# 5.8 bank details. The column names are part of the encryption's associated data (a number
# copied to another column fails to decrypt); the snapshot of an approved run has its own.
BANK_ACCOUNT_COLUMN = "bank_account_number"
PAYMENT_ACCOUNT_COLUMN = "payment_account_number"
BANK_ROLES = (UserRole.owner, UserRole.hr_admin)
BANK_FORBIDDEN_MESSAGE = "You do not have permission to view or change these bank details."
BANK_NOT_FOUND_MESSAGE = "No bank details are saved for this employee."
BANK_EMPLOYEE_NOT_FOUND_MESSAGE = "Employee not found."
BANK_INACTIVE_MESSAGE = "Bank details can be saved only for an active employee."
BANK_NOTIFICATION_TYPE = "bank_details_changed"
BANK_PAGE_URL = "/payroll/payslip"
PAYMENT_EXCLUDED_NO_BANK = "no_bank_details"
PAYMENT_EXCLUDED_NET_PAY = "net_pay_not_positive"
PAYMENT_EXCLUDED_UNREADABLE = "bank_details_unreadable"
PAYMENT_EXCLUDED_ON_HOLD = "salary_on_hold"  # 8.4
NO_PAYMENT_LINES_MESSAGE = (
    "This run was approved before payment files existed, so it has no saved payment details; "
    "a file cannot be built for it."
)
NOBODY_PAYABLE_MESSAGE = (
    "Nobody in this run can be paid by file: every employee is missing bank details or has no "
    "net pay."
)


def _assert_contiguous(ranges: list[tuple[Decimal, Decimal | None]], what: str) -> None:
    """A slab set must start at 0.00, have no gap and no overlap (the next lower bound is the
    previous upper bound plus one paisa) and end with an open-ended slab (5.2 rule 6)."""
    ordered = sorted(ranges, key=lambda r: r[0])
    if ordered[0][0] != 0:
        raise ValidationError(f"The first {what} must start at 0.00.")
    for index, (low, high) in enumerate(ordered):
        is_last = index == len(ordered) - 1
        if high is not None and high < low:
            raise ValidationError(f"A {what} has an upper limit below its lower limit ({low}).")
        if high is None and not is_last:
            raise ValidationError(f"Only the last {what} may have no upper limit.")
        if is_last and high is not None:
            raise ValidationError(f"The last {what} must have no upper limit.")
        if high is not None:
            expected = high + _ONE_PAISA
            following = ordered[index + 1][0]
            if following < expected:
                raise ValidationError(f"The {what}s overlap at {following}.")
            if following > expected:
                raise ValidationError(f"The {what}s have a gap between {high} and {following}.")


def _save(db: Session, commit: bool) -> None:
    """Commit, or only flush when the caller (a rate draft approval) owns the transaction and
    commits once itself, so a failing step leaves nothing behind."""
    if commit:
        db.commit()
    else:
        db.flush()


def _listed_country(code: str) -> str:
    """The upper-case code of a country in the shared list, else a 422 naming the codes."""
    country = canonical_country(code)
    if country is None:
        raise ValidationError(
            f"Country must be one of: {allowed_country_codes()}.",
            details={"field": "country", "allowed": allowed_country_codes().split(", ")},
        )
    return country


def _periods(rows: list[tuple[date, date | None]]) -> str:
    return ", ".join(f"{start} to {end}" if end else f"{start} onwards" for start, end in rows)


class StatutoryRateService:
    """`/payroll/statutory-rates` (5.2): platform-managed, effective-dated PF and ESI rows."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = StatutoryRateRepository(db)
        self.audit = AuditService(db)

    def list_rates(
        self,
        page_params: PageParams,
        scheme: str | None,
        on_date: date | None,
        country: str | None = None,
    ) -> tuple[list[StatutoryRate], int, int]:
        if country is not None:
            country = _listed_country(country)
        if scheme is not None:
            scheme = scheme.strip().lower()
            # WP35: checked for every country (it used to be India only). With no country
            # given, a scheme any listed country uses is accepted.
            valid_schemes = (
                set(rate_row_schemes(country))
                if country is not None
                else set().union(*(rate_row_schemes(c) for c in COUNTRY_REGIONS_MAP))
            )
            if scheme not in valid_schemes:
                allowed_str = ", ".join(sorted(valid_schemes))
                raise ValidationError(
                    f"Scheme for {country or 'any country'} must be one of: {allowed_str}.",
                    details={"field": "scheme", "allowed": sorted(valid_schemes)},
                )
        return self.repo.list_rates(page_params, scheme, on_date, country)

    def add_rate(
        self, data: StatutoryRateCreateRequest, actor: User, *, commit: bool = True
    ) -> StatutoryRate:
        """A new rate adds a row and ends the open row the day before, in one save. Rows of
        a scheme in one country never overlap: checked here (naming the dates) and by the
        database."""
        country = _listed_country(data.country)
        # WP35: every country's rows are checked against its own schemes.
        valid_schemes = set(rate_row_schemes(country))
        if data.scheme not in valid_schemes:
            raise ValidationError(
                f"Scheme for {country} must be one of: {', '.join(sorted(valid_schemes))}.",
                details={"field": "scheme", "allowed": sorted(valid_schemes)},
            )
        rows = self.repo.list_for_scheme_locked(country, data.scheme)
        start = data.effective_from
        open_row = next((r for r in rows if r.effective_to is None), None)
        clash = (open_row is not None and start <= open_row.effective_from) or any(
            r.effective_to is not None and start <= r.effective_to for r in rows
        )
        if clash:
            raise ConflictError(
                f"A new {data.scheme.upper()} rate starting {start} would overlap or precede the "
                f"existing rates ({_periods([(r.effective_from, r.effective_to) for r in rows])}). "
                "A new rate must start after the current rate's start date and outside every "
                "ended period."
            )
        try:
            if open_row is not None:
                self.repo.set_effective_to(open_row, start - timedelta(days=1))
            rate = self.repo.create(
                country=country,
                scheme=data.scheme,
                employee_rate=data.employee_rate,
                employer_rate=data.employer_rate,
                wage_ceiling=data.wage_ceiling,
                employer_epf_rate=data.employer_epf_rate,
                employer_eps_rate=data.employer_eps_rate,
                edli_rate=data.edli_rate,
                admin_charge_rate=data.admin_charge_rate,
                employee_exempt_daily_wage=data.employee_exempt_daily_wage,
                # WP45: a new row keeps the open row's contribution periods unless given.
                contribution_period_starts=(
                    data.contribution_period_starts
                    if data.contribution_period_starts is not None
                    else (open_row.contribution_period_starts if open_row is not None else None)
                ),
                effective_from=start,
                effective_to=None,
                source_url=data.source_url,
                source_title=data.source_title,
                source_note=data.source_note,
                verified_on=data.verified_on,
            )
        except IntegrityError:
            # Two simultaneous adds: the exclusion constraint decides, the loser is a 409.
            self.db.rollback()
            raise ConflictError(
                f"Another {data.scheme.upper()} rate was added at the same time and overlaps "
                f"the one starting {start}. Reload and try again."
            ) from None
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="STATUTORY_RATE_ADDED",
            entity_type="statutory_rate",
            entity_id=rate.id,
            details={
                "country": rate.country,
                "scheme": rate.scheme,
                "rate_id": str(rate.id),
                "closed_rate_id": str(open_row.id) if open_row is not None else None,
            },
        )
        _save(self.db, commit)
        return rate

    def delete_rate(self, rate_id: uuid.UUID, actor: User, *, commit: bool = True) -> None:
        """Super admin soft-deletes / cancels a published statutory rate."""
        rate = self.repo.get_by_id(rate_id)
        if rate is None:
            raise NotFoundError("Statutory rate not found.")
        self.repo.soft_delete(rate)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="STATUTORY_RATE_DELETED",
            entity_type="statutory_rate",
            entity_id=rate.id,
            details={
                "country": rate.country,
                "scheme": rate.scheme,
                "rate_id": str(rate.id),
            },
        )
        _save(self.db, commit)


class PtSlabService:
    """Routes 87-88 (Spec 10.6)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = PtSlabRepository(db)
        self.audit = AuditService(db)

    def list_for_company(self, company_id: uuid.UUID) -> list:
        """The slabs of the company's own professional-tax state; none while no state is
        chosen (there is no default state)."""
        config = StatutoryConfigService(self.db).get_or_create(company_id)
        if not config.pt_state:
            return []
        country = StatutoryConfigService(self.db).company_country(company_id)
        return self.repo.list_for_state(country, config.pt_state)

    def add_slab_set(self, data: PtSlabPutRequest, actor: User, *, commit: bool = True) -> list:
        """SA only. Always adds a new effective-dated set and ends the state's open set the
        day before — never mutates a historical row, so a payroll date before this change
        keeps resolving to whatever was in force then (Spec 12)."""
        country = _listed_country(data.country)
        state = canonical_state(country, data.state)
        if state is None:
            raise ValidationError(
                f"The state must be one of the states of {country_name(country)} in the "
                "shared list.",
                details={"field": "state"},
            )
        _assert_contiguous([(s.income_min, s.income_max) for s in data.slabs], "slab")
        existing = self.repo.list_open_locked(country, state)
        everything = self.repo.list_for_state(country, state)
        start = data.effective_from
        if any(
            r.effective_from >= start or (r.effective_to and start <= r.effective_to)
            for r in everything
        ):
            known = sorted({(r.effective_from, r.effective_to) for r in everything})
            raise ConflictError(
                f"A new {state} professional-tax set starting {start} must start after the "
                f"current set's start date and outside every ended period (existing: "
                f"{_periods(known)})."
            )
        if existing:
            self.repo.set_effective_to(existing, start - timedelta(days=1))
        created = [
            self.repo.create(
                country=country,
                state=state,
                income_min=row.income_min,
                income_max=row.income_max,
                monthly_amount=row.monthly_amount,
                special_month=row.special_month,
                special_month_amount=row.special_month_amount,
                leaver_rule=data.leaver_rule,
                effective_from=start,
                effective_to=None,
                source_url=data.source_url,
                source_title=data.source_title,
                source_note=data.source_note,
                verified_on=data.verified_on,
            )
            for row in data.slabs
        ]
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="PT_SLAB_SET_ADDED",
            entity_type="pt_slab",
            entity_id=created[0].id,
            details={
                "country": country,
                "state": state,
                "slab_ids": [str(s.id) for s in created],
            },
        )
        _save(self.db, commit)
        return created


class TaxSlabService:
    """Routes 89-90 (Spec 10.6)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = TaxSlabRepository(db)
        self.audit = AuditService(db)

    def list_for(self, country: str, financial_year: str, regime=None) -> list:
        return self.repo.list_for(_listed_country(country), financial_year, regime)

    def add_bracket_set(
        self, data: TaxSlabPostRequest, actor: User, *, commit: bool = True
    ) -> list:
        """SA only. Always adds a new effective-dated set and ends the open set the day before —
        never mutates a historical row (5.9 / T2)."""
        _listed_country(data.country)
        _assert_contiguous([(b.min_income, b.max_income) for b in data.brackets], "bracket")
        existing = self.repo.list_open_locked(data.country, data.financial_year, data.regime)
        everything = self.repo.list_for(data.country, data.financial_year, data.regime)
        start = data.effective_from
        if any(
            r.effective_from >= start or (r.effective_to and start <= r.effective_to)
            for r in everything
        ):
            known = sorted({(r.effective_from, r.effective_to) for r in everything})
            raise ConflictError(
                f"A new {data.regime.value} regime set starting {start} must start after the "
                f"current set's start date and outside every ended period (existing: "
                f"{_periods(known)})."
            )
        if existing:
            self.repo.set_effective_to(existing, start - timedelta(days=1))
        created = [
            self.repo.create(
                country=data.country,
                financial_year=data.financial_year,
                regime=data.regime,
                min_income=bracket.min_income,
                max_income=bracket.max_income,
                rate_percent=bracket.rate_percent,
                cess_percent=data.cess_percent,
                surcharge_rules=data.surcharge_rules,
                effective_from=data.effective_from,
                effective_to=None,
                source_url=data.source_url,
                source_title=data.source_title,
                source_note=data.source_note,
                verified_on=data.verified_on,
            )
            for bracket in data.brackets
        ]
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="TAX_SLAB_SET_ADDED",
            entity_type="tax_slab",
            entity_id=created[0].id,
            details={
                "country": data.country,
                "financial_year": data.financial_year,
                "regime": data.regime.value,
                "slab_ids": [str(s.id) for s in created],
            },
        )
        _save(self.db, commit)
        return created


_ONE = Decimal("1")
_HALF = Decimal("0.5")
_ZERO = Decimal("0")

CANNOT_APPROVE_OWN_RUN = "You cannot approve a payroll run that you created."


@dataclass(frozen=True)
class AttendanceSummary:
    lop_days: Decimal
    absent_days: Decimal
    half_days: Decimal
    paid_leave_days: Decimal
    # The loss of pay of each date, so that a month split across salary rows charges every
    # such day at the daily rate of the segment that contains it (5.3 / 5.4, B3).
    lop_by_date: tuple[tuple[date, Decimal], ...] = ()


@dataclass(frozen=True)
class MonthAttendance:
    """What `_month_attendance` works out for one employee and month."""

    working_days: Decimal
    working_dates: list[date]
    summary: AttendanceSummary
    lop_days: Decimal
    lop_by_date: tuple[tuple[date, Decimal], ...]


def summarise_attendance(
    *,
    month_start: date,
    month_end: date,
    working_dates: list[date],
    joined_on: date,
    last_working_date: date | None,
    attendance: dict[date, AttendanceStatus],
    leaves: list[tuple[Leave, bool]],
    attendance_exempt: bool,
    pay_mode: AttendancePayMode = AttendancePayMode.fixed,
    worked_hours_basis: WorkedHoursBasis = WorkedHoursBasis.intervals,
    full_day_hours: Decimal = Decimal("8"),
    attendance_hours: dict[date, tuple[Decimal | None, Decimal | None]] | None = None,
    lop_cutoff: date | None = None,
) -> AttendanceSummary:
    """Loss of pay for one employee and month, one date at a time so that no date is counted
    twice. A calendar day before joining or after the approved last working date is loss of
    pay. On a working date, an approved leave decides (unpaid = loss of pay, paid = none) and
    attendance is not looked at; otherwise a missing or `absent` row is a full day and a
    `half_day` row half a day. Weekends and holidays are never loss of pay. Mispunch and
    pending_regularization rows are not deducted.

    WP40: with `lop_cutoff`, a date after it while employed is not loss of pay this month
    (absence and unpaid leave there are recovered by the next run's correction); days
    before joining or after leaving still are."""
    working = set(working_dates)
    leave_on: dict[date, tuple[bool, Decimal]] = {}
    for leave, is_paid in leaves:
        fraction = _HALF if leave.is_half_day else _ONE
        day = max(leave.start_date, month_start)
        stop = min(leave.end_date, month_end)
        while day <= stop:
            leave_on.setdefault(day, (is_paid, fraction))
            day += timedelta(days=1)

    lop = absent = half = paid_leave = _ZERO
    lop_dates: list[tuple[date, Decimal]] = []
    day = month_start
    while day <= month_end:
        lop_before = lop
        if day < joined_on or (last_working_date is not None and day > last_working_date):
            lop += _ONE
        elif lop_cutoff is not None and day > lop_cutoff:
            pass  # after the attendance cut-off: settled by next month's correction
        elif day in working:
            covered = leave_on.get(day)
            if covered is not None:
                is_paid, fraction = covered
                if is_paid:
                    paid_leave += fraction
                else:
                    lop += fraction
            elif not attendance_exempt:
                status = attendance.get(day)
                if status is None or status == AttendanceStatus.absent:
                    lop += _ONE
                    absent += _ONE
                elif status == AttendanceStatus.half_day:
                    lop += _HALF
                    half += _ONE
                elif (
                    status == AttendanceStatus.present
                    and pay_mode == AttendancePayMode.hourly_prorata
                    and attendance_hours is not None
                    and full_day_hours > _ZERO
                ):
                    worked, span = attendance_hours.get(day, (None, None))
                    hours = worked if worked_hours_basis == WorkedHoursBasis.intervals else span
                    if hours is not None and hours < full_day_hours:
                        shortfall = ((full_day_hours - hours) / full_day_hours).quantize(
                            Decimal("0.0001"), rounding=ROUND_HALF_UP
                        )
                        lop += max(_ZERO, min(_ONE, shortfall))
        if lop != lop_before:
            lop_dates.append((day, lop - lop_before))
        day += timedelta(days=1)
    return AttendanceSummary(lop, absent, half, paid_leave, tuple(lop_dates))


@dataclass(frozen=True)
class MonthRates:
    """What a payroll month needs, resolved on the first day of that month."""

    pf: PfRateSpec | None
    esi: EsiRateSpec | None
    pt_slabs: list[PtSlab]
    tax_slabs: list[TaxSlab]
    #: The income-tax year's key, None where the country has no income tax (WP33).
    financial_year: str | None
    #: WP32: the country's percentage schemes switched on, by scheme key, priced from the
    #: rows in force on the first day of the month.
    contributions: dict[str, ContributionSpec] = dataclasses.field(default_factory=dict)
    #: WP33: the first month of the country's income-tax year (None: no income tax).
    fiscal_year_start_month: int | None = None
    #: WP45: the state-insurance row's contribution periods (first months), or empty.
    esi_period_starts: tuple[int, ...] = ()


def _wage_rule_override(settings: Any) -> bool | None:
    """WP45: an employee's own PF wage rule as the engine's override (None: the company's)."""
    rule = getattr(settings, "pf_wage_rule", None)
    if rule == "restricted":
        return True
    if rule == "actual":
        return False
    return None


@dataclass(frozen=True)
class GateFinding:
    """One thing the run gate found, before it is written to the validation log."""

    code: str
    employee_id: uuid.UUID | None
    employee: Any
    detail: str
    entity_id: uuid.UUID | None


class PayrollReadinessService:
    """The payroll run gate (phase 8, package 8.1): what must be cleared before a run.
    Each check's severity is a company setting (``payroll.gate_<check>``): block, warn
    or off. A run is refused (409) while any blocking check finds something that has not
    been overridden (package 5: the validation log)."""

    CHECKS = (
        "pending_leaves",
        "pending_regularizations",
        "attendance_not_settled",
        "unresolved_attendance",
        "pending_reimbursements",
        "exits_without_fnf",
        "missing_salary",
        "auto_lines",
        "missing_bank_details",
        "previous_run_open",
        "statutory_rates_missing",
    )
    SHOWN = 20

    def __init__(self, db: Session):
        from app.modules.payroll.repository import PayrollReadinessRepository

        self.db = db
        self.repo = PayrollReadinessRepository(db)

    def severities(self, company_id: uuid.UUID) -> dict[str, str]:
        from app.modules.identity.service import SettingsService

        settings_service = SettingsService(self.db)
        return {
            key: str(settings_service.value(company_id, f"payroll.gate_{key}"))
            for key in self.CHECKS
        }

    def _rows(
        self, key: str, company_id: uuid.UUID, month: int, year: int, start: date, end: date
    ) -> list[tuple]:
        """(employee id, employee or name, detail, id of the record behind it) rows."""
        if key == "pending_leaves":
            return self.repo.pending_leaves(company_id, start, end)
        if key == "pending_regularizations":
            return self.repo.pending_regularizations(company_id, start, end)
        if key == "attendance_not_settled":
            if self.repo.attendance_not_settled(company_id, start):
                return [(None, None, f"Settle {month}/{year} on the Policies screen.", None)]
            return []
        if key == "unresolved_attendance":
            return self.repo.unresolved_attendance(company_id, start, end)
        if key == "pending_reimbursements":
            return self.repo.pending_reimbursements(company_id, end)
        if key == "exits_without_fnf":
            return self.repo.exits_without_fnf(company_id, start, end)
        if key == "missing_salary":
            return self.repo.missing_salary(company_id, start, end)
        if key == "missing_bank_details":
            return self.repo.missing_bank_details(company_id, start, end)
        if key == "previous_run_open":
            return [
                (None, None, f"{r.run_type.value} run {r.status.value}", r.id)
                for r in self.repo.open_runs(company_id, month, year)
            ]
        if key == "statutory_rates_missing":
            return self._missing_rates(company_id, month, year)
        if key == "auto_lines":
            return [
                (r["employee_id"], r["employee_name"], r["detail"], r["employee_id"])
                for r in PayrollRunService(self.db).work_out_auto_lines(
                    company_id, year, month, write=False
                )
            ]
        return []

    def _missing_rates(self, company_id: uuid.UUID, month: int, year: int) -> list[tuple]:
        """The same lookup the run makes, done early so it is listed with the rest. A
        company whose statutory settings were never opened is skipped: the run creates
        them with the country's defaults."""
        run_service = PayrollRunService(self.db)
        config = run_service.statutory_service.repo.get_by_company(company_id)
        if config is None:
            return []
        country = run_service.statutory_service.company_country(company_id)
        try:
            run_service._rates_for_month(
                config, PayrollRunCreateRequest(month=month, year=year), country
            )
        except MissingRateError as exc:
            return [(None, None, exc.message, None)]
        return []

    def findings(
        self, company_id: uuid.UUID, month: int, year: int, severities: dict[str, str]
    ) -> list[GateFinding]:
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
        found: list[GateFinding] = []
        for key in self.CHECKS:
            if severities[key] == "off":
                continue
            for eid, emp, detail, entity_id in self._rows(key, company_id, month, year, start, end):
                found.append(GateFinding(key, eid, emp, detail, entity_id))
        return found

    def check(self, company_id: uuid.UUID, month: int, year: int) -> PayrollReadiness:
        from app.core.settings_catalogue import SETTINGS

        severities = self.severities(company_id)
        found = self.findings(company_id, month, year, severities)
        name_of = company_name_formatter(self.db, company_id)
        checks: list[ReadinessCheck] = []
        for key in self.CHECKS:
            rows = [f for f in found if f.code == key]
            checks.append(
                ReadinessCheck(
                    key=key,
                    label=SETTINGS[f"payroll.gate_{key}"].label,
                    severity=severities[key],  # type: ignore[arg-type]  # a choice setting
                    count=len(rows),
                    items=[
                        ReadinessItem(
                            employee_id=f.employee_id,
                            employee_name=(
                                f.employee
                                if f.employee is None or isinstance(f.employee, str)
                                else name_of(f.employee)
                            ),
                            detail=f.detail,
                        )
                        for f in rows[: self.SHOWN]
                    ],
                )
            )
        ready = not any(c.severity == "block" and c.count for c in checks)
        return PayrollReadiness(month=month, year=year, ready=ready, checks=checks)

    def require_ready(
        self, company_id: uuid.UUID, month: int, year: int, run_type: str = "regular"
    ) -> None:
        """Refresh the validation log for the period and refuse while any error in it is
        open (neither fixed nor overridden)."""
        from app.core.settings_catalogue import SETTINGS

        rows = PayrollValidationService(self.db).refresh(company_id, year, month, run_type)
        open_errors = [r for r in rows if r.severity == "error" and r.overridden_at is None]
        if not PayrollValidationService.can_run(rows):
            counts: dict[str, int] = {}
            for r in open_errors:
                counts[r.code] = counts.get(r.code, 0) + 1
            blocking = [k for k in self.CHECKS if k in counts]
            raise ConflictError(
                "The payroll run is blocked: "
                + "; ".join(
                    f"{SETTINGS[f'payroll.gate_{k}'].label} ({counts[k]})" for k in blocking
                )
                + ".",
                details={"checks": blocking},
            )


# Package 5: what each check's finding links to, and the sentence it writes. Every
# sentence names the employee (code and name) and what the problem blocks.
_FINDING_ENTITY: dict[str, str] = {
    "pending_leaves": "leave",
    "pending_regularizations": "attendance",
    "unresolved_attendance": "attendance",
    "attendance_not_settled": "attendance_settlement",
    "pending_reimbursements": "reimbursement",
    "exits_without_fnf": "employee",
    "missing_salary": "employee",
    "missing_bank_details": "employee",
    "auto_lines": "employee",
    "previous_run_open": "payroll_run",
    "statutory_rates_missing": "statutory_rate",
}

_FINDING_SENTENCE: dict[str, str] = {
    "pending_leaves": "{who} has a leave request ({detail}) still waiting for a decision, "
    "so loss of pay for the month cannot be worked out.",
    "pending_regularizations": "{who} has an attendance correction for {detail} still waiting "
    "for a decision, so the days paid cannot be worked out.",
    "unresolved_attendance": "{who} has a day left unresolved ({detail}), so that day may be "
    "paid wrongly.",
    "attendance_not_settled": "The month's attendance penalties are not settled, so penalty "
    "days cannot be charged. {detail}",
    "pending_reimbursements": "{who} has a reimbursement claim ({detail}) still waiting for a "
    "decision, so it will not be paid in this run.",
    "exits_without_fnf": "{who} is leaving ({detail}) and the full and final is not settled, "
    "so their final pay is not worked out yet.",
    "missing_salary": "{who} has no salary structure assigned, so gross cannot be computed.",
    "missing_bank_details": "{who} has no active bank account, so the salary cannot be paid "
    "into one.",
    "auto_lines": "{who}: {detail} was worked out by the system and will be added to the run.",
    "previous_run_open": "An earlier payroll run for the month is not approved or paid "
    "({detail}), so a second run may pay twice.",
    "statutory_rates_missing": "{detail} Statutory deductions cannot be computed until it is "
    "added.",
}

# A finding the business may override (proceed without fixing): the item is picked up
# later (next month's run, the full and final, a correction) and the run's own figures
# stay right. Findings that change what this run computes are never overridable.
OVERRIDABLE_CHECKS = frozenset(
    {
        "unresolved_attendance",
        "pending_reimbursements",
        "exits_without_fnf",
        "auto_lines",
        "missing_bank_details",
    }
)


class PayrollValidationService:
    """Package 5: the run gate's validation log for one pay period. Every finding is
    written at once; a fixed finding leaves the log; an overridden one stays, marked."""

    def __init__(self, db: Session):
        from app.modules.payroll.repository import (
            PayrollReadinessRepository,
            PayrollRunValidationRepository,
        )

        self.db = db
        self.repo = PayrollRunValidationRepository(db)
        self.readiness_repo = PayrollReadinessRepository(db)
        self.audit = AuditService(db)

    def _sentence(self, f: GateFinding, people: dict[uuid.UUID, Employee], name_of: Any) -> str:
        who = "An employee"
        emp = people.get(f.employee_id) if f.employee_id else None
        if emp is not None:
            who = f"Employee {emp.employee_code} ({name_of(emp)})"
        elif isinstance(f.employee, str):
            who = f.employee
        return _FINDING_SENTENCE[f.code].format(who=who, detail=f.detail).strip()

    def refresh(
        self, company_id: uuid.UUID, year: int, month: int, run_type: str
    ) -> list[PayrollRunValidation]:
        """Run every check and write every finding: new ones are added, ones still found
        are updated (an override is kept), fixed ones leave the log unless overridden."""
        readiness = PayrollReadinessService(self.db)
        severities = readiness.severities(company_id)
        found = readiness.findings(company_id, month, year, severities)
        people = self.readiness_repo.employees(
            company_id, {f.employee_id for f in found if f.employee_id}
        )
        name_of = company_name_formatter(self.db, company_id)
        existing = {
            r.fingerprint: r for r in self.repo.for_period(company_id, year, month, run_type)
        }
        seen: set[str] = set()
        for f in found:
            fingerprint = f"{f.code}:{f.entity_id or f.employee_id or '-'}:{f.detail}"[:200]
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            severity = "error" if severities[f.code] == "block" else "warning"
            row = existing.get(fingerprint)
            if row is None:
                row = PayrollRunValidation(
                    company_id=company_id,
                    period_year=year,
                    period_month=month,
                    run_type=run_type,
                    fingerprint=fingerprint,
                    code=f.code,
                )
                self.repo.add(row)
            row.severity = severity
            row.message = self._sentence(f, people, name_of)
            row.employee_id = f.employee_id
            row.entity_type = _FINDING_ENTITY[f.code]
            row.entity_id = f.entity_id
            row.is_overridable = f.code in OVERRIDABLE_CHECKS
        for fingerprint, row in existing.items():
            if fingerprint not in seen and row.overridden_at is None:
                self.repo.delete(row)
        self.db.commit()
        return self.repo.for_period(company_id, year, month, run_type)

    def log(
        self, company_id: uuid.UUID, year: int, month: int, run_type: str
    ) -> list[PayrollRunValidation]:
        return self.repo.for_period(company_id, year, month, run_type)

    @staticmethod
    def can_run(rows: list[PayrollRunValidation]) -> bool:
        """The run may go on only when no error is open (fixed or overridden)."""
        return not any(r.severity == "error" and r.overridden_at is None for r in rows)

    def override(
        self, company_id: uuid.UUID, validation_id: uuid.UUID, reason: str, actor: User
    ) -> PayrollRunValidation:
        row = self.repo.get(company_id, validation_id)
        if row is None:
            raise NotFoundError("Validation finding not found.")
        if not row.is_overridable:
            raise ConflictError(
                "This finding cannot be overridden; fix it before the run.",
                details={"code": row.code},
            )
        if row.overridden_at is not None:
            raise ConflictError("This finding is already overridden.")
        row.overridden_by = actor.id
        row.overridden_at = utcnow()
        row.override_reason = reason.strip()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="payroll.validation_overridden",
            entity_type="payroll_run_validation",
            entity_id=row.id,
            details={
                "code": row.code,
                "period": f"{row.period_month}/{row.period_year}",
                "run_type": row.run_type,
            },
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def attach_run(
        self, company_id: uuid.UUID, year: int, month: int, run_type: str, run_id: uuid.UUID
    ) -> None:
        """The run for the period now exists: its log rows point at it (no commit; the
        run's own commit saves both)."""
        for row in self.repo.for_period(company_id, year, month, run_type):
            if row.run_id is None:
                row.run_id = run_id


class PayrollRunService:
    """Routes 91-94 (Spec 10.6, Spec 11.9)."""

    def __init__(self, db: Session):
        self.db = db
        self.rate_repo = StatutoryRateRepository(db)
        self.repo = PayrollRunRepository(db)
        from app.modules.time_leave.repository import AttendancePolicyRepository

        self.penalty_repo = AttendancePolicyRepository(db)
        self.item_repo = PayrollItemRepository(db)
        self.reimbursement_repo = ReimbursementRepository(db)
        from app.modules.payroll.repository import PayrollAdjustmentRepository

        self.adjustment_repo = PayrollAdjustmentRepository(db)
        self.statutory_service = StatutoryConfigService(db)
        self.pt_repo = PtSlabRepository(db)
        self.tax_repo = TaxSlabRepository(db)
        self.salary_repo = EmployeeSalaryRepository(db)
        self.structure_repo = SalaryStructureRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.leave_repo = LeaveRepository(db)
        self.attendance_repo = AttendanceRepository(db)
        self.leave_service = LeaveService(db)
        from app.modules.projects.repository import ProjectRepository

        self.project_repo = ProjectRepository(db)
        self.payment_repo = PayrollRunPaymentRepository(db)
        self.bank_repo = EmployeeBankAccountRepository(db)
        self.settings_repo = CompanySettingsReader(db)
        self.company_repo = CompanyRepository(db)
        self.notification_service = NotificationService(db)
        self.audit = AuditService(db)

    def create_run(
        self,
        company_id: uuid.UUID,
        data: PayrollRunCreateRequest,
        idempotency_key: str,
        actor: User,
    ) -> PayrollRun:
        # 1. Idempotency Check (Spec 11.9 Step 2)
        existing = self.repo.get_by_idempotency_key(company_id, idempotency_key)
        if existing is not None:
            return existing

        # 2. Only a completed month can be paid
        from app.core.timezone import company_today

        today = company_today(self.db, company_id)
        if (data.year, data.month) >= (today.year, today.month):
            raise ValidationError(
                "Payroll can only be run for a completed month.",
                details={"field": "month"},
            )

        # A company's country decides which payroll rules apply; a country whose statutory
        # tables are not ready is refused before any run row exists (5.2).
        country = self.statutory_service.company_country(company_id)
        if not is_payroll_ready(country):
            raise ConflictError(f"Payroll rules for {country_name(country)} are not available yet")

        # 8.1: the run gate. Every blocking check must be clear.
        PayrollReadinessService(self.db).require_ready(
            company_id, data.month, data.year, data.run_type
        )
        # 8.7 / 8.8: the lines the system works out are made before the run takes them in.
        self.work_out_auto_lines(company_id, data.year, data.month, write=True)

        # 3. Check regular run uniqueness per company/month/year
        regular_message = f"A regular payroll run for {data.month}/{data.year} already exists."
        if data.run_type == "regular":
            if self.repo.get_regular_run(company_id, data.month, data.year) is not None:
                raise ConflictError(regular_message)

        # The company's statutory config is created lazily and that commits, so it must exist
        # before the run row does: a commit after the insert would save a half-built run.
        statutory_config = self.statutory_service.get_or_create(company_id)

        # The rates in force on the first day of the payroll month. A row that is missing
        # stops the run here, before any run row exists, with a clear 409.
        month_rates = self._rates_for_month(statutory_config, data, country)

        # 4. Create Draft Run with Idempotency Key (Spec 11.9 Step 3 & 4). The unique indexes
        # decide a race between two simultaneous creates: the loser gets the same answer as
        # the sequential case instead of a 500.
        run_type_enum = (
            PayrollRunType.off_cycle if data.run_type == "off_cycle" else PayrollRunType.regular
        )
        try:
            run = self.repo.create(
                company_id=company_id,
                month=data.month,
                year=data.year,
                status=PayrollRunStatus.processing,
                run_type=run_type_enum,
                idempotency_key=idempotency_key,
                run_by=actor.id,
                pay_date=self._pay_date(company_id, data.year, data.month),
            )
            PayrollValidationService(self.db).attach_run(
                company_id, data.year, data.month, data.run_type, run.id
            )
        except IntegrityError:
            self.db.rollback()
            retry_existing = self.repo.get_by_idempotency_key(company_id, idempotency_key)
            if retry_existing is not None:
                return retry_existing
            if data.run_type == "regular":
                raise ConflictError(regular_message) from None
            raise

        try:
            return self._generate_run(company_id, data, run, actor, statutory_config, month_rates)
        except Exception:
            # Nothing of a half-built run may stay: no run row, no item, no locked claim.
            self.db.rollback()
            raise

    def _lop_cutoff(self, company_id: uuid.UUID, year: int, month: int) -> date | None:
        """WP40: the attendance cut-off date of the month (setting
        `payroll.attendance_cutoff_day`), None when it is 0 (the month end)."""
        from app.modules.identity.service import SettingsService

        day = int(SettingsService(self.db).value(company_id, "payroll.attendance_cutoff_day"))
        return date(year, month, day) if day else None

    def _pay_date(self, company_id: uuid.UUID, year: int, month: int) -> date:
        """WP40: the run's pay date from the settings `payroll.pay_day_rule` and
        `payroll.pay_day_of_month`; working days are the company's (weekend and holidays)."""
        from app.modules.identity.service import SettingsService

        settings_service = SettingsService(self.db)
        rule = str(settings_service.value(company_id, "payroll.pay_day_rule"))
        day = int(settings_service.value(company_id, "payroll.pay_day_of_month"))
        working: list[date] = []
        if rule == "last_working_day":
            start = date(year, month, 1)
            end = date(year, month, monthrange(year, month)[1])
            working = self.leave_service.working_dates(company_id, None, start, end)
        return pay_date_for(year, month, rule, day, working)

    @staticmethod
    def _component_specs(structure: SalaryStructure) -> list[ComponentSpec]:
        return [
            ComponentSpec(
                code=c.code,
                name=c.name,
                type=c.type.value,
                calculation_type=c.calculation_type.value,
                value=c.value,
                percentage_of=c.percentage_of.value if c.percentage_of else None,
                is_taxable=c.is_taxable,
                is_statutory=c.is_statutory,
                display_order=c.display_order,
                in_pf_wage=c.in_pf_wage,
                in_esi_wage=c.in_esi_wage,
                is_prorated=c.is_prorated,
                rounding=c.rounding,
                hide_when_zero=c.hide_when_zero,
                payslip_name=c.payslip_name,
                pf_below_ceiling_only=c.pf_below_ceiling_only,
            )
            for c in structure.components
        ]

    def _salary_segments(
        self,
        company_id: uuid.UUID,
        rows: list[EmployeeSalary],
        month_end_components: list[ComponentSpec],
        month_start: date,
        month_end: date,
        lop_by_date: tuple[tuple[date, Decimal], ...],
    ) -> list[SalarySegment] | None:
        """Split the month by calendar days over the salary rows that overlap it: each row's
        days are the overlap of its dates with the month, and each loss-of-pay day belongs to
        the row that contains it. `[]` when no row overlaps (the plain whole-month path);
        None when a row's structure is missing."""
        segments: list[SalarySegment] = []
        for index, row in enumerate(rows):
            start = max(row.effective_from, month_start)
            end = min(row.effective_to or month_end, month_end)
            if end < start:
                continue
            if index == len(rows) - 1:
                components = month_end_components
            else:
                structure = self.structure_repo.get_by_id(row.structure_id, company_id)
                if structure is None:
                    return None
                components = self._component_specs(structure)
            lop = sum((amount for day, amount in lop_by_date if start <= day <= end), _ZERO)
            segments.append(
                SalarySegment(
                    salary_id=str(row.id),
                    from_date=start,
                    to_date=end,
                    days=(end - start).days + 1,
                    ctc_annual=row.ctc,
                    components=components,
                    lop_days=lop,
                )
            )
        return segments

    def _rates_for_month(
        self, statutory_config: StatutoryConfig, data: PayrollRunCreateRequest, country: str
    ) -> "MonthRates":
        """PF, ESI, professional-tax and income-tax rows of the company's country in force on
        the FIRST day of the payroll month (a change effective mid-month applies from the next
        month). An item that is switched on and has no row in force stops the run with a 409;
        nothing is guessed, and there is no default state."""
        first_day = date(data.year, data.month, 1)
        when = f"{first_day}; ask the platform administrator to add it"
        pt_on = scheme_on(statutory_config, "pt_enabled", country)
        tds_on = scheme_on(statutory_config, "tds_enabled", country)
        pack = pack_for(country)

        # WP33: every engine-shaped scheme of the country that the company switched on, looked
        # up by the pack's own key in the company's own country; no scheme is named here.
        pf_spec: PfRateSpec | None = None
        esi_spec: EsiRateSpec | None = None
        esi_periods: tuple[int, ...] = ()
        for scheme, rated in rated_schemes(country).items():
            if not bool(getattr(statutory_config, rated.switch)):
                continue
            row = self.rate_repo.get_in_force(country, scheme, first_day)
            if row is None:
                raise MissingRateError(f"No {rated.label} rate is in force on {when}.")
            in_ctc = pack is not None and scheme in pack.ctc_includes_employer_share
            if rated.shape == "provident_fund":
                # WP45: the company's own choice beats the country's convention.
                if statutory_config.pf_employer_in_ctc is not None:
                    in_ctc = bool(statutory_config.pf_employer_in_ctc)
                pf_spec = PfRateSpec(
                    row.employee_rate,
                    row.employer_rate,
                    row.wage_ceiling,
                    code=scheme.upper(),
                    line_label=rated.line_label,
                    employer_share_in_ctc=in_ctc,
                    edli_rate=row.edli_rate,
                )
            else:
                esi_periods = tuple(row.contribution_period_starts or ())
                esi_spec = EsiRateSpec(
                    row.employee_rate,
                    row.employer_rate,
                    row.wage_ceiling,
                    row.employee_exempt_daily_wage,
                    code=scheme.upper(),
                    line_label=rated.line_label,
                )

        pt_state = statutory_config.pt_state
        # WP40: by work location each employee's state is resolved in the run; the company
        # state is then only a fallback and its slabs are loaded only when someone needs them.
        by_location = statutory_config.pt_state_source == PT_SOURCE_WORK_LOCATION
        if pt_on and not pt_state and not by_location:
            raise MissingRateError(
                "Professional tax is switched on but no professional-tax state is set; choose "
                "the state in the company's statutory settings or switch professional tax off."
            )
        pt_rows = (
            self.pt_repo.list_for_state(country, pt_state, on_date=first_day)
            if pt_on and pt_state and not by_location
            else []
        )
        if pt_on and not pt_rows and not by_location:
            raise MissingRateError(
                f"No professional-tax slabs for {pt_state} are in force on {when}."
            )

        # WP33: the income-tax year comes from the country's pack. A country with no
        # income tax has none, and income tax is never on there.
        start_month = fiscal_year_start_month(country)
        fy_str = fiscal_year_label(start_month, data.year, data.month)
        if tds_on and fy_str is None:
            raise MissingRateError(
                f"Income tax is switched on, but {country_name(country)} has no income-tax year."
            )
        tax_rows = (
            self.tax_repo.list_in_force(
                country, fy_str, statutory_config.default_tax_regime, first_day
            )
            if tds_on and fy_str is not None
            else []
        )
        if tds_on and not tax_rows:
            raise MissingRateError(
                f"No income-tax slabs for the {statutory_config.default_tax_regime.value} "
                f"regime, financial year {fy_str}, are in force on {when}."
            )
        # WP32: every percentage scheme of the country the company switched on, looked up by
        # its own key in its own country; none is named here.
        contribution_rates: dict[str, ContributionSpec] = {}
        for scheme, rule in contributions(country).items():
            if not contribution_on(statutory_config.scheme_switches, scheme, country):
                continue
            row = self.rate_repo.get_in_force(country, scheme, first_day)
            if row is None:
                raise MissingRateError(f"No {rule.label} rate is in force on {when}.")
            contribution_rates[scheme] = ContributionSpec(
                code=scheme.upper(),
                label=rule.label,
                employee_rate=row.employee_rate,
                employer_rate=row.employer_rate,
                wage_ceiling=row.wage_ceiling,
                wage_base=rule.wage_base,
                employer_share_in_ctc=pack is not None
                and scheme in pack.ctc_includes_employer_share,
            )
        return MonthRates(
            pf_spec,
            esi_spec,
            pt_rows,
            tax_rows,
            fy_str,
            contribution_rates,
            start_month,
            esi_period_starts=esi_periods,
        )

    def _esi_continuing(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        year: int,
        month: int,
        month_rates: "MonthRates",
    ) -> bool:
        """WP45: was the employee covered by state insurance earlier in the current
        contribution period (an approved or paid run of a month of it carries their
        employee share)? Then it continues to the period's end even over the ceiling."""
        esi = month_rates.esi
        starts = sorted(month_rates.esi_period_starts)
        if esi is None or not starts:
            return False
        earlier = [s for s in starts if s <= month]
        start_year, start_month = (year, earlier[-1]) if earlier else (year - 1, starts[-1])
        if (start_year, start_month) == (year, month):
            return False
        code = f"{esi.code}_EE"
        for y, m, item in self.item_repo.released_items_from(
            employee_id, company_id, start_year, start_month
        ):
            if (y, m) >= (year, month):
                break
            if any(line.get("code") == code for line in (item.deductions_json or [])):
                return True
        return False

    @staticmethod
    def _covered_contributions(
        month_rates: "MonthRates", country: str, emp: Employee, missing: list[str]
    ) -> list[ContributionSpec]:
        """WP32: the switched-on percentage schemes that cover this employee. The pack
        answers who is covered; an answer that needs a nationality not recorded adds the
        employee's code to `missing` instead of guessing."""
        pack = pack_for(country)
        if pack is None or not month_rates.contributions:
            return []
        covered: list[ContributionSpec] = []
        for scheme, spec in month_rates.contributions.items():
            answer = pack.covers(scheme, emp.nationality)
            if answer is None:
                if emp.employee_code not in missing:
                    missing.append(emp.employee_code)
            elif answer:
                covered.append(spec)
        return covered

    def _generate_run(
        self,
        company_id: uuid.UUID,
        data: PayrollRunCreateRequest,
        run: PayrollRun,
        actor: User,
        statutory_config: StatutoryConfig,
        month_rates: "MonthRates",
        audit_action: str = "PAYROLL_RUN_CREATED",
    ) -> PayrollRun:
        name_of = company_name_formatter(self.db, company_id)
        # 5. Generate Payroll Items
        # Statutory config (made before the run row), PT slabs, Tax slabs
        country = self.statutory_service.company_country(company_id)
        statutory_spec = StatutoryConfigSpec(
            # WP33: the engine's provident-fund and state-insurance shapes are on exactly
            # when the month's rates found the country's scheme switched on.
            pf_enabled=month_rates.pf is not None,
            pf_restrict_to_ceiling=statutory_config.pf_restrict_to_ceiling,
            pf_prorate_ceiling=statutory_config.pf_prorate_ceiling,
            pf_edli_in_ctc=statutory_config.pf_edli_in_ctc,
            esi_enabled=month_rates.esi is not None,
            pt_enabled=scheme_on(statutory_config, "pt_enabled", country),
            pt_state=statutory_config.pt_state,
            lwf_enabled=scheme_on(statutory_config, "lwf_enabled", country),
            lwf_employee_amount=statutory_config.lwf_employee_amount,
            lwf_months=tuple(statutory_config.lwf_months or []),
            tds_enabled=scheme_on(statutory_config, "tds_enabled", country),
            default_tax_regime=statutory_config.default_tax_regime.value,
        )

        run_date = date(data.year, data.month, 1)
        fy_str = month_rates.financial_year
        pt_spec_list = [
            PTSlabSpec(
                state=s.state,
                income_min=s.income_min,
                income_max=s.income_max,
                monthly_amount=s.monthly_amount,
                special_month=s.special_month,
                special_month_amount=s.special_month_amount,
                leaver_rule=s.leaver_rule,
            )
            for s in month_rates.pt_slabs
        ]
        pt_by_state: dict[str, list[PTSlabSpec]] = {}

        tax_spec_list = [
            TaxSlabSpec(
                country=s.country,
                financial_year=s.financial_year,
                regime=s.regime.value,
                min_income=s.min_income,
                max_income=s.max_income,
                rate_percent=s.rate_percent,
                cess_percent=s.cess_percent,
                surcharge_rules=s.surcharge_rules,
            )
            for s in month_rates.tax_slabs
        ]

        _, last_day = monthrange(data.year, data.month)
        month_start = date(data.year, data.month, 1)
        month_end = date(data.year, data.month, last_day)
        lop_cutoff = self._lop_cutoff(company_id, data.year, data.month)

        skipped: list[dict[str, str]] = []
        employees = self._select_employees(company_id, data, skipped)
        pf_settings = EmployeePfSettingsRepository(self.db).by_employee(company_id)

        total_gross = Decimal("0.00")
        total_deductions = Decimal("0.00")
        total_net = Decimal("0.00")
        total_employer_cost = Decimal("0.00")
        processed_count = 0
        missing_nationality: list[str] = []

        for emp in employees:
            # Not employed at all in this month: nothing to pay.
            last_working_date = self._approved_last_working_date(emp)
            if emp.hire_date > month_end or (
                last_working_date is not None and last_working_date < month_start
            ):
                skipped.append({"employee_id": str(emp.id), "reason": "not_employed_in_month"})
                continue
            # 8.2: a leaver whose settled full and final already paid this month's salary.
            snapshot = emp.fnf_snapshot or {}
            if (
                emp.fnf_settled_at is not None
                and Decimal(str(snapshot.get("unpaid_salary_amount", "0") or "0")) > 0
            ):
                skipped.append({"employee_id": str(emp.id), "reason": "paid_in_fnf"})
                continue

            # Every salary row that overlaps the month (a raise that starts mid-month gives
            # two or more). The last one is the salary at the month end. With none, fall back to
            # the earlier lookups so that nothing changes for an employee without a row in the
            # month.
            month_salaries = self.salary_repo.list_overlapping_month(
                emp.id, company_id, month_start, month_end
            )
            salary_record: EmployeeSalary | None
            if month_salaries:
                salary_record = month_salaries[-1]
            else:
                salary_record = self.salary_repo.get_in_force(emp.id, company_id, month_end)
                if salary_record is None:
                    # Fallback to run_date (month_start) or latest open-ended salary
                    salary_record = self.salary_repo.get_in_force(emp.id, company_id, run_date)
                if salary_record is None:
                    salary_record = self.salary_repo.get_open_ended(emp.id, company_id)
            if salary_record is None:
                skipped.append({"employee_id": str(emp.id), "reason": "no_salary"})
                continue

            structure = self.structure_repo.get_by_id(salary_record.structure_id, company_id)
            if structure is None:
                skipped.append({"employee_id": str(emp.id), "reason": "no_structure"})
                continue

            component_specs = self._component_specs(structure)

            # ── Attendance and loss of pay (one helper: the run and the 8.7 corrections) ──
            settings = self.settings_repo.get_by_company(company_id)
            month_att = self._month_attendance(
                company_id, emp, settings, month_start, month_end, last_working_date, lop_cutoff
            )
            working_days = month_att.working_days
            summary = month_att.summary
            lop_days = month_att.lop_days
            paid_leave_days = summary.paid_leave_days
            absent_days = summary.absent_days
            lop_by_date = month_att.lop_by_date
            present_days = max(Decimal("0.0"), working_days - lop_days - paid_leave_days)

            # ── Reimbursements: approved, not yet locked to any run ───────────
            # IMPORTANT: reimbursements are tax-free expense paybacks. They are
            # NEVER added to earnings_json (which would inflate taxable gross and
            # distort TDS/ESI calculations). They live only in reimbursement_amount
            # and are added to net_pay after statutory deductions.
            reimbursements = self.reimbursement_repo.list_unpaid_approved(company_id, emp.id)
            reimbursement_amount = sum((r.amount for r in reimbursements), Decimal("0.00"))

            # ── Timesheet hours: only billable for contract/hourly employees ──
            # Salaried employees (full_time, part_time, intern) use project
            # timesheet hours for project-cost tracking and client billing only —
            # their paycheck is their fixed monthly CTC regardless of hours logged.
            is_hourly = emp.employment_type in (EmploymentType.contract, EmploymentType.freelancer)

            approved_time_entries = self.project_repo.list_time_entries(
                company_id=company_id,
                employee_id=emp.id,
                status="approved",
                start_date=month_start,
                end_date=month_end,
            )

            # Project hours calculation with multi-tier rate resolution
            project_hours_pay = Decimal("0.00")
            hourly_lines: list[dict] = []

            if is_hourly and approved_time_entries:
                # Group approved time entries by project and resolve rate per entry date
                # Key: (project_id, resolved_rate, is_fallback) -> total_hours
                project_rate_hours: dict[tuple[uuid.UUID, Decimal, bool], Decimal] = {}
                project_cache: dict[uuid.UUID, Any] = {}

                for te in approved_time_entries:
                    te_hours = Decimal(str(te.hours))
                    if te_hours <= Decimal("0.00"):
                        continue

                    # Rate resolution hierarchy:
                    # 1. ProjectMemberRate in effect for that project, employee, and date
                    resolved_rate = self.project_repo.get_effective_member_rate(
                        company_id=company_id,
                        project_id=te.project_id,
                        employee_id=emp.id,
                        target_date=te.date,
                    )
                    is_fallback = False

                    # 2. salary_record.hourly_rate
                    if resolved_rate is None and salary_record.hourly_rate is not None:
                        resolved_rate = salary_record.hourly_rate

                    # 3. For contract only, (CTC / 12) / 160 fallback
                    if resolved_rate is None and emp.employment_type == EmploymentType.contract:
                        monthly_ctc = _round(salary_record.ctc / Decimal("12"))
                        resolved_rate = _round(monthly_ctc / Decimal("160.00"))
                        is_fallback = True

                    # 4. For freelancer with no rate at either level: refuse the run
                    if resolved_rate is None:
                        emp_name = name_of(emp)
                        raise ConflictError(
                            f"Payroll run cannot be processed: Freelancer '{emp_name}' "
                            f"({emp.employee_code}) has no hourly rate configured at project "
                            "or salary level."
                        )

                    key = (te.project_id, resolved_rate, is_fallback)
                    project_rate_hours[key] = (
                        project_rate_hours.get(key, Decimal("0.00")) + te_hours
                    )

                # Calculate pay per (project, rate, fallback) bucket and construct payslip lines
                for (p_id, r_rate, is_fb), p_hours in project_rate_hours.items():
                    if p_id not in project_cache:
                        project_cache[p_id] = self.project_repo.get_project_by_id(company_id, p_id)
                    p_obj = project_cache[p_id]
                    p_name = p_obj.name if p_obj else "Project"

                    line_amount = _round(p_hours * r_rate)
                    project_hours_pay += line_amount

                    fallback_note = " [Fallback Rate Used]" if is_fb else ""
                    line_name = (
                        f"Hourly Pay — {p_name}: {p_hours} hrs @ "
                        f"{currency_symbol(country)}{r_rate}/hr{fallback_note}"
                    )
                    hourly_lines.append(
                        {
                            "code": "PROJECT_HOURS",
                            "name": line_name,
                            "amount": str(line_amount),
                            "project_id": str(p_id),
                            "project_name": p_name,
                            "hours": str(p_hours),
                            "rate": str(r_rate),
                            "is_fallback": is_fb,
                        }
                    )

            # ── Year-to-date gross & TDS in the financial year so far ─────────
            # Computed from approved/paid runs in the same FY, excluding the current run
            # to prevent double-counting on draft rebuilds.
            # WP33: the year is the country's income-tax year; a country with none has no
            # year-to-date figures (they only feed the income-tax projection).
            gross_earned_ytd = Decimal("0.00")
            tds_paid_ytd = Decimal("0.00")
            fy_start_month = month_rates.fiscal_year_start_month
            if fy_start_month is not None:
                fy_start_year = fiscal_year_start_year(fy_start_month, data.year, data.month)
                gross_earned_ytd = self.item_repo.get_ytd_gross_for_employee(
                    company_id=company_id,
                    employee_id=emp.id,
                    start_year=fy_start_year,
                    start_month=fy_start_month,
                    exclude_run_id=run.id,
                )
                tds_paid_ytd = self.item_repo.get_ytd_tds_for_employee(
                    company_id=company_id,
                    employee_id=emp.id,
                    start_year=fy_start_year,
                    start_month=fy_start_month,
                    exclude_run_id=run.id,
                )

            # ── Engine: compute earned_gross and statutory deductions ──────────
            # The engine applies the LOP ratio (paid_days/working_days) to scale
            # earned_gross down. Statutory deductions (EPF, ESI, PT) are then
            # computed on earned_gross — not full gross — satisfying Indian law.
            segments = (
                self._salary_segments(
                    company_id,
                    month_salaries,
                    component_specs,
                    month_start,
                    month_end,
                    lop_by_date,
                )
                if len(month_salaries) > 1
                else None
            )
            if segments is None and len(month_salaries) > 1:
                skipped.append({"employee_id": str(emp.id), "reason": "no_structure"})
                continue

            emp_statutory, emp_tax_slabs = self._employee_statutory(
                company_id, emp.id, statutory_spec, tax_spec_list, fy_str, month_start
            )
            emp_pt_slabs = pt_spec_list
            if (
                emp_statutory.pt_enabled
                and statutory_config.pt_state_source == PT_SOURCE_WORK_LOCATION
            ):
                emp_statutory, emp_pt_slabs = self._work_location_pt(
                    company_id,
                    emp,
                    country,
                    statutory_config,
                    emp_statutory,
                    pt_by_state,
                    month_start,
                    name_of(emp),
                )
            one_off_earnings, one_off_deductions = self._one_off_lines(
                company_id, emp, run, month_start, salary_record, component_specs, data
            )
            payslip_in = PayslipInput(
                ctc_annual=salary_record.ctc,
                components=component_specs,
                segments=segments or None,
                last_working_date=self._approved_last_working_date(emp),
                statutory=emp_statutory,
                pt_slabs=emp_pt_slabs,
                tax_slabs=emp_tax_slabs,
                month=data.month,
                year=data.year,
                financial_year=fy_str,
                pf_rate=month_rates.pf,
                esi_rate=month_rates.esi,
                working_days=working_days,
                present_days=present_days,
                paid_leave_days=paid_leave_days,
                lop_days=lop_days,
                gross_earned_ytd=gross_earned_ytd,
                tds_paid_ytd=tds_paid_ytd,
                # reimbursement_amount fed to engine so net_salary is correct.
                # Engine formula: net = earned_gross - deductions + reimbursement_amount
                reimbursement_amount=reimbursement_amount,
                # 8.3: the month's one-off lines, and year-end encashed leave to pay.
                one_off_earnings=one_off_earnings,
                one_off_deductions=one_off_deductions,
                contributions=self._covered_contributions(
                    month_rates, country, emp, missing_nationality
                ),
                fiscal_year_start_month=month_rates.fiscal_year_start_month,
                pf_exempt=bool(pf_settings[emp.id].pf_exempt) if emp.id in pf_settings else False,
                pf_restrict_override=_wage_rule_override(pf_settings.get(emp.id)),
                esi_continuing=self._esi_continuing(
                    company_id, emp.id, data.year, data.month, month_rates
                ),
            )

            payslip_out = calculate_payslip(payslip_in)
            if payslip_out.net_salary < 0:
                name = name_of(emp)
                raise ConflictError(
                    f"The one-off deductions for {name} are more than the month's pay. "
                    "Reduce them and run again.",
                    details={"employee_id": str(emp.id)},
                )

            # B9 (package 8b): each open recovery plan takes this month's instalment,
            # capped at the company's net-pay floor, as one payroll_adjustments line in
            # this run's transaction; the payslip is worked out again with it.
            from app.modules.payroll.payrun_steps_service import PayrunStepsService

            instalments = PayrunStepsService(self.db).take_run_instalments(
                company_id,
                emp.id,
                payslip_out.net_salary + project_hours_pay,
                month_start,
                run.id,
                run.run_by,
            )
            if instalments:
                payslip_in = dataclasses.replace(
                    payslip_in,
                    one_off_deductions=[
                        *one_off_deductions,
                        *(
                            OneOffLine(
                                code="ADJ_RECOVERY", name=label, amount=amount, taxable=False
                            )
                            for label, amount in instalments
                        ),
                    ],
                )
                payslip_out = calculate_payslip(payslip_in)

            # ── Build snapshot JSON ──────────────────────────────────────────
            # earnings_json: only salary components from the structure.
            # For hourly employees, add the PROJECT_HOURS line as a base-pay
            # replacement (their gross IS the hours pay).
            earnings_json = [
                {"code": e.code, "name": e.name, "amount": str(e.amount)}
                for e in payslip_out.earnings
            ]
            if is_hourly and hourly_lines:
                earnings_json.extend(hourly_lines)

            # deductions_json: statutory lines only (EPF, ESI, PT, TDS, LWF).
            # LOP is NOT a subtracted deduction line — it is already reflected in
            # the lower earned_gross produced by the engine. Adding it again here
            # would cause a double-deduction. The frontend displays it as an
            # informational attendance note using payroll_item.lop_days.
            deductions_json = [
                {"code": d.code, "name": d.name, "amount": str(d.amount)}
                for d in payslip_out.deductions
            ]
            employer_json = [
                {"code": er.code, "name": er.name, "amount": str(er.amount)}
                for er in payslip_out.employer_contributions
            ]

            # For hourly employees their project_hours_pay IS their gross;
            # for salaried employees the engine's earned_gross is the gross.
            final_gross = payslip_out.gross_salary + project_hours_pay
            final_net = payslip_out.net_salary + project_hours_pay
            final_employer_cost = payslip_out.employer_cost + project_hours_pay

            self.item_repo.create(
                company_id=company_id,
                payroll_run_id=run.id,
                employee_id=emp.id,
                ctc_snapshot=salary_record.ctc,
                gross_salary=final_gross,
                taxable_gross=payslip_out.taxable_gross + project_hours_pay,
                total_deductions=payslip_out.total_deductions,
                net_salary=final_net,
                employer_cost=final_employer_cost,
                earnings_json=earnings_json,
                deductions_json=deductions_json,
                employer_contributions_json=employer_json,
                working_days=working_days,
                present_days=present_days,
                absent_days=absent_days,
                half_days=summary.half_days,
                paid_leave_days=paid_leave_days,
                lop_days=lop_days,
                reimbursement_amount=reimbursement_amount,
                on_hold=self._held(company_id, emp.id, month_start),
                salary_segments_json=[
                    {
                        "salary_id": s.salary_id,
                        "from_date": s.from_date.isoformat(),
                        "to_date": s.to_date.isoformat(),
                        "days": s.days,
                        "ctc": str(s.ctc_annual),
                    }
                    for s in segments
                ]
                if segments
                else [
                    {
                        "salary_id": str(salary_record.id),
                        "from_date": month_start.isoformat(),
                        "to_date": month_end.isoformat(),
                        "days": last_day,
                        "ctc": str(salary_record.ctc),
                    }
                ],
            )

            # ── Reimbursement lifecycle: lock into this run ─────────────────
            # Phase 1 of 3: mark added_to_payroll_run_id so the claim cannot be
            # included in another run. Status stays APPROVED until approve_run
            # finalises the pay run (Phase 2). If the run is deleted before
            # approval, delete_run clears added_to_payroll_run_id back to NULL
            # (Phase 3), releasing the claim for the next cycle.
            for r in reimbursements:
                self.reimbursement_repo.update(r, added_to_payroll_run_id=run.id)

            total_gross += final_gross
            total_deductions += payslip_out.total_deductions
            total_net += final_net
            total_employer_cost += final_employer_cost
            processed_count += 1

        if missing_nationality:
            # WP32, Part B.5: a scheme that covers nationals only is never guessed for an
            # employee whose nationality is not recorded. The whole run stops (the caller
            # rolls everything back) and names every such employee, so HR fixes them at once.
            labels = " and ".join(
                sorted({spec.label for spec in month_rates.contributions.values()})
            )
            raise ValidationError(
                f"{labels} applies by nationality, and these employees have no nationality "
                f"recorded: {', '.join(sorted(missing_nationality))}. Record it on each "
                "employee's profile, then run payroll again.",
                details={"field": "nationality", "employee_codes": sorted(missing_nationality)},
            )

        self.repo.update(
            run,
            status=PayrollRunStatus.pending_approval
            if processed_count > 0
            else PayrollRunStatus.draft,
            total_employees=processed_count,
            total_gross=total_gross,
            total_deductions=total_deductions,
            total_net=total_net,
            total_employer_cost=total_employer_cost,
            skipped_json=skipped,
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=audit_action,
            entity_type="payroll_run",
            entity_id=run.id,
            details={
                "month": data.month,
                "year": data.year,
                "run_type": data.run_type,
                "status": run.status.value,
                "total_employees": processed_count,
                "skipped_count": len(skipped),
            },
        )
        self.db.commit()
        return run

    def _work_location_pt(
        self,
        company_id: uuid.UUID,
        emp: Employee,
        country: str,
        config: StatutoryConfig,
        spec: StatutoryConfigSpec,
        cache: dict[str, list[PTSlabSpec]],
        month_start: date,
        name: str,
    ) -> tuple[StatutoryConfigSpec, list[PTSlabSpec]]:
        """WP40: professional tax by the state of the employee's work location (the company
        state when the location has none). A state the company marked as having no
        professional tax charges none; any other state without slabs in force stops the run,
        naming the state and the employee, so nobody is quietly left out."""
        from app.modules.identity.repository import CompanyLocationRepository

        state: str | None = None
        if emp.location_id is not None:
            location = CompanyLocationRepository(self.db).get_by_id(emp.location_id, company_id)
            if location is not None and location.state:
                state = canonical_state(country, location.state)
                if state is None:
                    raise MissingRateError(
                        f"The work location of {name} has the state '{location.state}', which "
                        f"is not one of the states of {country_name(country)}. Correct the "
                        "location's state."
                    )
        state = state or config.pt_state
        if state is None:
            raise MissingRateError(
                f"Professional tax is charged by work location, but {name} has no work "
                "location with a state and the company has no fallback state. Set one of them."
            )
        if state in (config.pt_exempt_states or []):
            return dataclasses.replace(spec, pt_enabled=False, pt_state=state), []
        if state not in cache:
            cache[state] = [
                PTSlabSpec(
                    state=s.state,
                    income_min=s.income_min,
                    income_max=s.income_max,
                    monthly_amount=s.monthly_amount,
                    special_month=s.special_month,
                    special_month_amount=s.special_month_amount,
                    leaver_rule=s.leaver_rule,
                )
                for s in self.pt_repo.list_for_state(country, state, on_date=month_start)
            ]
        if not cache[state]:
            raise MissingRateError(
                f"No professional-tax slabs for {state} are in force on {month_start} "
                f"({name} works there). Ask the platform administrator to add them, or mark "
                f"{state} as a state with no professional tax in the statutory settings."
            )
        return dataclasses.replace(spec, pt_state=state), cache[state]

    def _employee_statutory(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        company_spec: StatutoryConfigSpec,
        company_slabs: list[TaxSlabSpec],
        fy_str: str | None,
        month_start: date,
    ) -> tuple[StatutoryConfigSpec, list[TaxSlabSpec]]:
        """8.5: the company's statutory switches with this employee's overrides applied, and
        the tax slabs of their regime (loaded when it is not the company's)."""
        from dataclasses import replace

        from app.modules.payroll.repository import StatutoryOverrideRepository

        override = StatutoryOverrideRepository(self.db).for_employee(company_id, employee_id)
        if override is None:
            return company_spec, company_slabs
        country = self.statutory_service.company_country(company_id)
        spec = replace(
            company_spec,
            # An override never switches on a scheme the company's country does not have.
            pf_enabled=(
                company_spec.pf_enabled if override.pf_enabled is None else override.pf_enabled
            )
            and not excluded(country, SWITCH_SCHEMES["pf_enabled"]),
            esi_enabled=(
                company_spec.esi_enabled if override.esi_enabled is None else override.esi_enabled
            )
            and not excluded(country, SWITCH_SCHEMES["esi_enabled"]),
            pt_enabled=(
                company_spec.pt_enabled if override.pt_enabled is None else override.pt_enabled
            )
            and not excluded(country, SWITCH_SCHEMES["pt_enabled"]),
            default_tax_regime=override.tax_regime or company_spec.default_tax_regime,
        )
        slabs = company_slabs
        if (
            spec.tds_enabled
            and fy_str is not None
            and spec.default_tax_regime is not None
            and spec.default_tax_regime != company_spec.default_tax_regime
        ):
            rows = self.tax_repo.list_in_force(
                country, fy_str, TaxRegime(spec.default_tax_regime), month_start
            )
            if not rows:
                raise MissingRateError(
                    f"No income-tax slabs for the {spec.default_tax_regime} regime, financial "
                    f"year {fy_str}, are in force on {month_start}."
                )
            slabs = [
                TaxSlabSpec(
                    country=s.country,
                    financial_year=s.financial_year,
                    regime=s.regime.value,
                    min_income=s.min_income,
                    max_income=s.max_income,
                    rate_percent=s.rate_percent,
                    cess_percent=s.cess_percent,
                    surcharge_rules=s.surcharge_rules,
                )
                for s in rows
            ]
        return spec, slabs

    def _month_attendance(
        self,
        company_id: uuid.UUID,
        emp: Employee,
        settings: Any,
        month_start: date,
        month_end: date,
        last_working_date: date | None,
        lop_cutoff: date | None = None,
    ) -> "MonthAttendance":
        """One employee's working days and loss of pay for a month, as a run computes them:
        attendance, approved leave, joining and leaving, and settled penalties (8.2).
        WP40: `lop_cutoff` (the run only) leaves out unpaid days after the cut-off day."""
        last_day = month_end.day
        emp_working_dates = self.leave_service.working_dates(
            company_id, emp.department_id, month_start, month_end, emp
        )
        basis = (
            getattr(settings, "payroll_working_days_basis", None)
            or PayrollWorkingDaysBasis.calendar_days
        )
        if basis == PayrollWorkingDaysBasis.calendar_days:
            working_days = Decimal(str(last_day))
        elif basis == PayrollWorkingDaysBasis.working_days:
            working_days = Decimal(str(len(emp_working_dates)))
        elif basis == PayrollWorkingDaysBasis.fixed_30:
            working_days = Decimal("30.0")
        else:
            raise ValueError(f"Unsupported payroll working days basis: {basis}")

        summary = summarise_attendance(
            month_start=month_start,
            month_end=month_end,
            working_dates=emp_working_dates,
            joined_on=emp.hire_date,
            last_working_date=self._approved_last_working_date(emp),
            attendance=self.attendance_repo.status_by_date(
                company_id, emp.id, month_start, month_end
            ),
            leaves=self.leave_repo.list_approved_overlapping(
                company_id, emp.id, month_start, month_end
            ),
            attendance_exempt=emp.is_attendance_exempt,
            pay_mode=(
                AttendancePayMode(emp.attendance_pay_mode)
                if getattr(emp, "attendance_pay_mode", None) is not None
                else AttendancePayMode(
                    str(SettingsService(self.db).value_for(company_id, "attendance.pay_mode", emp))
                )
            ),
            worked_hours_basis=WorkedHoursBasis(
                str(
                    SettingsService(self.db).value_for(
                        company_id, "attendance.worked_hours_basis", emp
                    )
                )
            ),
            full_day_hours=Decimal(
                str(
                    SettingsService(self.db).value_for(company_id, "attendance.full_day_hours", emp)
                )
            ),
            attendance_hours=self.attendance_repo.hours_by_date(
                company_id, emp.id, month_start, month_end
            ),
            lop_cutoff=lop_cutoff,
        )
        lop_days = summary.lop_days
        lop_by_date = summary.lop_by_date
        # 8.2: loss of pay from the month's settled attendance penalties (7.1), never
        # more than the days still paid. It is charged on the last day employed.
        penalty_lop = min(
            self.penalty_repo.lop_days_for(company_id, emp.id, month_start),
            max(_ZERO, working_days - lop_days - summary.paid_leave_days),
        )
        if penalty_lop > 0:
            lop_days += penalty_lop
            charged_on = min(last_working_date or month_end, month_end)
            lop_by_date = (*lop_by_date, (charged_on, penalty_lop))
        return MonthAttendance(working_days, emp_working_dates, summary, lop_days, lop_by_date)

    def _held(self, company_id: uuid.UUID, employee_id: uuid.UUID, month_start: date) -> bool:
        """8.4: an unreleased hold on this employee's salary for the month."""
        from app.modules.payroll.repository import PayrollHoldRepository

        hold = PayrollHoldRepository(self.db).find(company_id, employee_id, month_start)
        return hold is not None and hold.released_at is None

    def work_out_auto_lines(
        self, company_id: uuid.UUID, year: int, month: int, *, write: bool
    ) -> list[dict[str, Any]]:
        """8.7 and 8.8: the lines the system works out for a month's run, shown in the run
        gate (write=False) and made as pending one-off lines before a run (write=True), where
        HR may overwrite the amount or dismiss the line."""
        return (
            self._lop_corrections(company_id, year, month, write=write)
            + self._overtime_lines(company_id, year, month, write=write)
            + self._shift_pay_lines(company_id, year, month, write=write)
        )

    def _shift_pay_lines(
        self, company_id: uuid.UUID, year: int, month: int, *, write: bool
    ) -> list[dict[str, Any]]:
        """WP37: each shift's shift and night allowance x the days worked on it (present 1,
        half day 0.5), as one automatic one-off earning per employee. HR may overwrite or
        dismiss it like overtime. Nobody on an allowance-bearing shift gets no line."""
        from app.modules.payroll.models import PayrollAdjustment
        from app.modules.time_leave.models import AttendanceStatus
        from app.modules.time_leave.service import ShiftResolver

        resolver = ShiftResolver(self.db, company_id)
        if not any(
            (s.shift_allowance or 0) > 0 or (s.night_allowance or 0) > 0
            for s in resolver._shift_map().values()
        ):
            return []
        name_of = company_name_formatter(self.db, company_id)
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
        weights = {
            AttendanceStatus.present: Decimal("1"),
            AttendanceStatus.half_day: Decimal("0.5"),
        }
        out: list[dict[str, Any]] = []
        for employee_id in self.attendance_repo.employee_ids_worked_between(company_id, start, end):
            emp = self.employee_repo.get_by_id_any_status(employee_id, company_id)
            if emp is None:
                continue
            if self.adjustment_repo.dismissed_auto(company_id, "shift_pay", emp.id, start):
                continue
            statuses = self.attendance_repo.status_by_date(company_id, emp.id, start, end)
            days_by_shift: dict[uuid.UUID, Decimal] = {}
            shift_by_id: dict[uuid.UUID, Any] = {}
            for day, status in statuses.items():
                weight = weights.get(status)
                if weight is None:
                    continue
                shift = resolver.shift_on(emp, day)
                if shift is None:
                    continue
                days_by_shift[shift.id] = days_by_shift.get(shift.id, Decimal("0")) + weight
                shift_by_id[shift.id] = shift
            amount = Decimal("0")
            parts: list[str] = []
            for shift_id, days in days_by_shift.items():
                shift = shift_by_id[shift_id]
                per_day = (shift.shift_allowance or Decimal("0")) + (
                    shift.night_allowance or Decimal("0")
                )
                if per_day <= 0:
                    continue
                amount += per_day * days
                parts.append(f"{shift.name} {days.normalize()} d")
            amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if amount <= 0:
                continue
            label = f"Shift pay: {', '.join(parts)}"[:100]
            if write:
                row = self.adjustment_repo.pending_auto(
                    company_id, "shift_pay", employee_id=emp.id, month=start
                )
                if row is None:
                    row = PayrollAdjustment(
                        company_id=company_id,
                        employee_id=emp.id,
                        month=start,
                        kind="earning",
                        category="shift_pay",
                        auto_source="shift_pay",
                        status="pending",
                        taxable=True,
                        label=label,
                        amount=amount,
                    )
                    self.adjustment_repo.add(row)
                row.label = label
                if not row.amount_overridden:
                    row.amount = amount
            out.append(
                {
                    "employee_id": emp.id,
                    "employee_name": name_of(emp),
                    "detail": f"{label}: {amount}",
                }
            )
        if write:
            self.db.flush()
        return out

    def _wage_bases(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, year: int, month: int, on: date
    ) -> dict[str, Decimal] | None:
        """8.8: a full month's basic, DA (component code DA), retaining allowance (code RA)
        and gross at the salary in force, with the company's PF and ESI as a run sees them."""
        salary = self.salary_repo.get_in_force(employee_id, company_id, on)
        if salary is None:
            return None
        structure = self.structure_repo.get_by_id(salary.structure_id, company_id)
        if structure is None:
            return None
        config = self.statutory_service.get_or_create(company_id)
        country = self.statutory_service.company_country(company_id)
        rates = self._rates_for_month(
            config, PayrollRunCreateRequest(month=month, year=year), country
        )
        out = calculate_payslip(
            PayslipInput(
                ctc_annual=salary.ctc,
                components=self._component_specs(structure),
                statutory=StatutoryConfigSpec(
                    pf_enabled=rates.pf is not None,
                    pf_restrict_to_ceiling=config.pf_restrict_to_ceiling,
                    pf_edli_in_ctc=config.pf_edli_in_ctc,
                    esi_enabled=rates.esi is not None,
                    pt_enabled=False,
                    tds_enabled=False,
                ),
                pt_slabs=[],
                tax_slabs=[],
                month=month,
                year=year,
                financial_year=rates.financial_year,
                pf_rate=rates.pf,
                esi_rate=rates.esi,
                working_days=Decimal("30"),
                present_days=Decimal("30"),
                paid_leave_days=Decimal("0"),
                lop_days=Decimal("0"),
            )
        )
        parts = {e.code: e.amount for e in out.earnings}
        basic = parts.get("BASIC", _ZERO)
        da = parts.get("DA", _ZERO)
        return {
            "basic": basic,
            "basic_da": basic + da,
            "basic_da_retaining": basic + da + parts.get("RA", _ZERO),
            "gross": out.gross_salary,
        }

    def _overtime_lines(
        self, company_id: uuid.UUID, year: int, month: int, *, write: bool
    ) -> list[dict[str, Any]]:
        """8.8: overtime pay for the month's approved overtime hours, by each employee's
        overtime policy: wage base / working days / full-day hours x multiplier x hours."""
        name_of = company_name_formatter(self.db, company_id)
        from app.modules.payroll.models import PayrollAdjustment
        from app.modules.payroll.repository import OvertimePolicyRepository

        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
        hours_by_employee = OvertimePolicyRepository(self.db).overtime_hours(company_id, start, end)
        if not hours_by_employee:
            return []
        policies = OvertimePolicyService(self.db)
        settings_svc = SettingsService(self.db)
        out: list[dict[str, Any]] = []
        for employee_id, hours in hours_by_employee.items():
            emp = self.employee_repo.get_by_id_any_status(employee_id, company_id)
            if emp is None:
                continue
            full_day = Decimal(
                str(settings_svc.value_for(company_id, "attendance.full_day_hours", emp))
            )
            policy = policies.policy_for(company_id, emp)
            if policy is None or full_day <= 0:
                continue
            if self.adjustment_repo.dismissed_auto(company_id, "overtime", emp.id, start):
                continue  # dismissed by HR, or already taken into a run
            bases = self._wage_bases(company_id, emp.id, year, month, end)
            if bases is None:
                continue
            att = self._month_attendance(
                company_id, emp, settings, start, end, self._approved_last_working_date(emp)
            )
            if att.working_days <= 0:
                continue
            rate = bases[policy.wage_base] / att.working_days / full_day
            amount = (rate * policy.multiplier * hours).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if amount <= 0:
                continue
            label = f"Overtime: {hours} h at {policy.multiplier}x ({policy.name})"
            if write:
                row = self.adjustment_repo.pending_auto(
                    company_id, "overtime", employee_id=emp.id, month=start
                )
                if row is None:
                    row = PayrollAdjustment(
                        company_id=company_id,
                        employee_id=emp.id,
                        month=start,
                        kind="earning",
                        category="overtime",
                        auto_source="overtime",
                        status="pending",
                        taxable=True,
                        label=label,
                        amount=amount,
                    )
                    self.adjustment_repo.add(row)
                row.label = label
                if not row.amount_overridden:
                    row.amount = amount
            out.append(
                {
                    "employee_id": emp.id,
                    "employee_name": name_of(emp),
                    "detail": f"{label}: {amount}",
                }
            )
        if write:
            self.db.flush()
        return out

    def _lop_corrections(
        self, company_id: uuid.UUID, year: int, month: int, *, write: bool
    ) -> list[dict[str, Any]]:
        """8.7: loss of pay recomputed for the last paid months (setting
        `payroll.lop_correction_months`). Where attendance or leave changed after payment, the
        difference becomes an arrears line (fewer loss-of-pay days now) or a recovery line
        (more), at a full month's gross / working days per day, on the next run. The paid
        month itself is never recalculated."""
        name_of = company_name_formatter(self.db, company_id)
        from app.modules.identity.service import SettingsService
        from app.modules.payroll.models import PayrollAdjustment

        months_back = int(
            SettingsService(self.db).value(company_id, "payroll.lop_correction_months")
        )
        # WP40: with an attendance cut-off the days after it are only ever settled here, so
        # last month is always looked at, whatever this setting says.
        if int(SettingsService(self.db).value(company_id, "payroll.attendance_cutoff_day")):
            months_back = max(months_back, 1)
        target = date(year, month, 1)
        settings = self.settings_repo.get_by_company(company_id)
        out: list[dict[str, Any]] = []
        for back in range(1, months_back + 1):
            index = year * 12 + (month - 1) - back
            m_year, m_month = divmod(index, 12)
            m_month += 1
            run = self.repo.get_regular_run(company_id, m_month, m_year)
            if run is None or run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
                continue
            m_start = date(m_year, m_month, 1)
            m_end = date(m_year, m_month, monthrange(m_year, m_month)[1])
            for item in self.item_repo.list_by_run_id(run.id, company_id):
                emp = self.employee_repo.get_by_id_any_status(item.employee_id, company_id)
                if emp is None or emp.employment_type in (
                    EmploymentType.contract,
                    EmploymentType.freelancer,
                ):
                    continue  # paid by the hour, not by days
                att = self._month_attendance(
                    company_id, emp, settings, m_start, m_end, self._approved_last_working_date(emp)
                )
                baseline = item.lop_days + self.adjustment_repo.settled_lop_delta(item.id)
                delta = att.lop_days - baseline
                pending = self.adjustment_repo.pending_auto(
                    company_id, "lop_correction", source_item_id=item.id
                )
                if delta == 0 or att.working_days <= 0:
                    if pending is not None and write:
                        self.adjustment_repo.delete(pending)
                    continue
                # A day's pay as that month paid it: the salary earnings paid (one-off lines
                # left out) over the days paid.
                paid_days = item.working_days - item.lop_days
                salary_paid = sum(
                    (
                        Decimal(str(e["amount"]))
                        for e in item.earnings_json
                        if not str(e["code"]).startswith("ADJ_") and e["code"] != "PROJECT_HOURS"
                    ),
                    _ZERO,
                )
                if paid_days <= 0 or salary_paid <= 0:
                    continue
                amount = (abs(delta) * salary_paid / paid_days).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if amount <= 0:
                    continue
                sign = "+" if delta > 0 else ""
                label = f"Loss-of-pay correction {m_month:02d}/{m_year}: {sign}{delta} days"
                kind, category = ("deduction", "recovery") if delta > 0 else ("earning", "arrears")
                if write:
                    if pending is None:
                        pending = PayrollAdjustment(
                            company_id=company_id,
                            employee_id=emp.id,
                            auto_source="lop_correction",
                            source_item_id=item.id,
                            status="pending",
                            amount=amount,
                        )
                        is_new = True
                    else:
                        is_new = False
                    pending.month = target
                    pending.kind = kind
                    pending.category = category
                    pending.label = label
                    pending.lop_delta = delta
                    pending.taxable = kind == "earning"
                    if not pending.amount_overridden:
                        pending.amount = amount
                    if is_new:
                        self.adjustment_repo.add(pending)
                out.append(
                    {
                        "employee_id": emp.id,
                        "employee_name": name_of(emp),
                        "detail": f"{label}: {'-' if kind == 'deduction' else ''}{amount}",
                    }
                )
        if write:
            self.db.flush()
        return out

    def _full_month_basic(
        self,
        salary_record: EmployeeSalary,
        components: list[ComponentSpec],
        data: Any,
        country: str,
    ) -> Decimal:
        """A full month's basic at this salary, as the full and final works it out: the
        engine on a whole month with no statutory deductions; without a BASIC component the
        country's fallback share of gross (its pack, WP33), or refused where it has none."""
        out = calculate_payslip(
            PayslipInput(
                ctc_annual=salary_record.ctc,
                components=components,
                statutory=StatutoryConfigSpec(
                    pf_enabled=False, esi_enabled=False, pt_enabled=False, tds_enabled=False
                ),
                pt_slabs=[],
                tax_slabs=[],
                month=data.month,
                year=data.year,
                # No income tax here: the tax year is not needed.
                financial_year=None,
                working_days=Decimal("30"),
                present_days=Decimal("30"),
                paid_leave_days=Decimal("0"),
                lop_days=Decimal("0"),
            )
        )
        basic = next((e.amount for e in out.earnings if e.code == "BASIC"), None)
        return basic_or_fallback(country, basic, out.gross_salary)

    def _one_off_lines(
        self,
        company_id: uuid.UUID,
        emp: Employee,
        run: PayrollRun,
        month_start: date,
        salary_record: EmployeeSalary,
        components: list[ComponentSpec],
        data: Any,
    ) -> tuple[list[OneOffLine], list[OneOffLine]]:
        """8.3: the employee's pending one-off lines for the month, taken into this run, and
        a leave-encashment line for year-end encashed days not paid yet (days x a full
        month's basic / 30, the full-and-final convention)."""
        from app.modules.payroll.models import PayrollAdjustment

        rows = self.adjustment_repo.pending_for(company_id, emp.id, month_start)
        for balance, days in self.adjustment_repo.unpaid_encashments(company_id, emp.id):
            per_day = self._full_month_basic(
                salary_record,
                components,
                data,
                self.statutory_service.company_country(company_id),
            ) / Decimal("30")
            amount = (days * per_day).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if amount <= 0:
                continue
            row = PayrollAdjustment(
                company_id=company_id,
                employee_id=emp.id,
                month=month_start,
                kind="earning",
                category="leave_encashment",
                label=f"Leave encashment ({days} days)",
                amount=amount,
                taxable=True,
                status="pending",
                leave_balance_id=balance.id,
                days=days,
            )
            self.adjustment_repo.add(row)
            rows.append(row)
        earnings: list[OneOffLine] = []
        deductions: list[OneOffLine] = []
        for row in rows:
            row.status = "included"
            row.payroll_run_id = run.id
            line = OneOffLine(
                code=f"ADJ_{row.category.upper()}",
                name=row.label,
                amount=row.amount,
                taxable=row.taxable,
            )
            (earnings if row.kind == "earning" else deductions).append(line)
        return earnings, deductions

    def _select_employees(
        self,
        company_id: uuid.UUID,
        data: PayrollRunCreateRequest,
        skipped: list[dict[str, str]],
    ) -> list[Employee]:
        if data.employee_ids:
            employees: list[Employee] = []
            for eid in dict.fromkeys(data.employee_ids):  # one item per employee, in order
                found = self.employee_repo.get_by_id(eid, company_id) or self._leaver_in_month(
                    company_id, eid, data
                )
                if found is None:
                    skipped.append({"employee_id": str(eid), "reason": "employee_not_found"})
                else:
                    employees.append(found)
            return employees

        employees = []
        page = 1
        while True:
            batch, _, pages = self.employee_repo.list_employees(
                company_id=company_id,
                q=None,
                department_id=None,
                is_active=True,
                level=None,
                employment_type=None,
                reporting_manager_id=None,
                sort=None,
                page_params=PageParams(page=page, limit=1000),
            )
            employees.extend(batch)
            if page >= pages:
                # 8.2: people who left during the month are inactive by now, but their final
                # month is still paid by this run.
                start = date(data.year, data.month, 1)
                end = date(data.year, data.month, monthrange(data.year, data.month)[1])
                seen = {e.id for e in employees}
                employees.extend(
                    e
                    for e in self.repo.leavers_in_month(company_id, start, end)
                    if e.id not in seen
                )
                return employees
            page += 1

    def _leaver_in_month(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, data: PayrollRunCreateRequest
    ) -> Employee | None:
        """An inactive employee named in the run, whose approved last day is in the month."""
        emp = self.employee_repo.get_by_id_any_status(employee_id, company_id)
        if emp is None or emp.last_working_date is None:
            return None
        if emp.resignation_status != ResignationStatus.approved:
            return None
        if (emp.last_working_date.year, emp.last_working_date.month) != (data.year, data.month):
            return None
        return emp

    @staticmethod
    def _approved_last_working_date(emp: Employee) -> date | None:
        if emp.resignation_status == ResignationStatus.approved:
            return emp.last_working_date
        return None

    def list_runs(
        self, company_id: uuid.UUID, page_params: PageParams, status: PayrollRunStatus | None = None
    ) -> tuple[list[PayrollRun], int, int]:
        return self.repo.list_runs(company_id, page_params, status)

    def get_run_detail(
        self, company_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[PayrollRun, list[PayrollItem], list[tuple[uuid.UUID, str]] | None]:
        """The run, its items and, once its payment lines exist, who was left out of the
        payment file and why (employee id and reason only). None when there are no lines."""
        run = self.repo.get_by_id(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        items = self.item_repo.list_by_run_id(run.id, company_id)
        lines = self.payment_repo.list_for_run(run.id, company_id)
        exclusions = (
            [(line.employee_id, line.excluded_reason) for line in lines if line.excluded_reason]
            if lines
            else None
        )
        company = self.company_repo.get_by_id(company_id)
        attach_money(
            company.country if company else None, company.currency if company else None, items
        )
        return run, items, exclusions

    def _snapshot_payments(self, run: PayrollRun, company_id: uuid.UUID) -> None:
        """Save the payment lines of an approved run: the bank details as they are at this
        moment, so a later change never alters the run's file. A missing or unreadable bank
        detail or a net pay of 0 or less leaves the employee out with a reason; it never stops
        the approval."""
        items = self.item_repo.list_by_run_id(run.id, company_id)
        employee_ids = [item.employee_id for item in items]
        codes = self.payment_repo.employee_codes(company_id, employee_ids)
        banks = self.bank_repo.active_by_employee(company_id, employee_ids)
        for item in items:
            self._payment_line(run, company_id, item, codes, banks)

    def _freeze_templates(self, run: PayrollRun, company_id: uuid.UUID) -> None:
        """Record on every payslip of an approved run the payslip template it is issued
        with (name, version, layout, every option), so a payslip drawn later looks exactly
        as issued whatever the template becomes. The employee's own template is used: a
        location, department or employment type may have one (package 11 overrides)."""
        from app.modules.payroll.template_freeze import snapshot

        templates = DocumentTemplateService(self.db)
        issued_at = utcnow()
        for item in self.item_repo.list_by_run_id(run.id, company_id):
            if item.issued_template is not None:
                continue
            employee = self.employee_repo.get_by_id_any_status(item.employee_id, company_id)
            found = templates.resolve_template(company_id, "payslip", employee)
            item.issued_template = snapshot(
                name=found["name"],
                version=found["version"],
                layout=found["layout"],
                options=found["options"],
                issued_at=issued_at,
            )

    def _payment_line(
        self,
        run: PayrollRun,
        company_id: uuid.UUID,
        item: PayrollItem,
        codes: dict[uuid.UUID, str],
        banks: dict[uuid.UUID, Any],
    ) -> None:
        """One employee's payment line of an approved run (see `_snapshot_payments`)."""
        amount = item.net_salary.quantize(_ONE_PAISA, rounding=ROUND_HALF_UP)
        fields: dict[str, object] = {}
        reason: str | None = None
        bank = banks.get(item.employee_id)
        if item.on_hold:
            reason = PAYMENT_EXCLUDED_ON_HOLD
        elif bank is None:
            reason = PAYMENT_EXCLUDED_NO_BANK
        elif amount <= 0:
            reason = PAYMENT_EXCLUDED_NET_PAY
        else:
            try:
                number = decrypt_field(
                    bank.account_number_enc,
                    company_id=company_id,
                    column=BANK_ACCOUNT_COLUMN,
                )
                fields = {
                    "account_holder": bank.account_holder,
                    "bank_name": bank.bank_name,
                    "account_number_enc": encrypt_field(
                        number, company_id=company_id, column=PAYMENT_ACCOUNT_COLUMN
                    ),
                    "account_last4": bank.account_last4,
                    "ifsc_code": bank.ifsc_code,
                }
            except AppError:
                reason = PAYMENT_EXCLUDED_UNREADABLE
        self.payment_repo.create(
            company_id=company_id,
            payroll_run_id=run.id,
            employee_id=item.employee_id,
            employee_code=codes[item.employee_id],
            amount=amount,
            excluded_reason=reason,
            **fields,
        )

    def approve_run(self, company_id: uuid.UUID, run_id: uuid.UUID, actor: User) -> PayrollRun:

        run = self.repo.get_by_id_for_update(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")

        if run.status == PayrollRunStatus.approved:
            return run
        if run.status != PayrollRunStatus.pending_approval:
            raise ConflictError(
                f"A payroll run with status '{run.status.value}' cannot be approved; "
                "only a run in 'pending_approval' can."
            )
        # Maker-checker: the person who created the run does not approve it (an owner may,
        # so a company with one HR person and an owner still works).
        if run.run_by == actor.id and actor.role != UserRole.owner:
            raise ForbiddenError(CANNOT_APPROVE_OWN_RUN)

        self.repo.update(
            run,
            status=PayrollRunStatus.approved,
            approved_by=actor.id,
            approved_at=utcnow(),
        )

        # Phase 2 of 3: Bulk-transition all claims locked into this run from
        # APPROVED → PAID now that the pay run is formally finalised.
        # This is the only place status becomes PAID for reimbursements.
        self.db.execute(
            update(Reimbursement)
            .where(
                Reimbursement.company_id == company_id,
                Reimbursement.added_to_payroll_run_id == run.id,
                Reimbursement.status == ReimbursementStatus.approved,
            )
            .values(status=ReimbursementStatus.paid)
        )

        # The payment lines are saved in this same commit (5.8).
        self._snapshot_payments(run, company_id)
        # Package 19 (S58): each payslip records the template it is issued with.
        self._freeze_templates(run, company_id)
        # 8.3: leave encashment paid by this run counts as paid on its balance.
        for row in self.adjustment_repo.for_run(run.id):
            if row.leave_balance_id is not None and row.days:
                balance = self.adjustment_repo.leave_balance(row.leave_balance_id)
                if balance is not None:
                    balance.encashed_paid += row.days

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYROLL_RUN_APPROVED",
            entity_type="payroll_run",
            entity_id=run.id,
            details={
                "month": run.month,
                "year": run.year,
                "status": run.status.value,
                "total_employees": run.total_employees,
            },
        )
        self.db.commit()
        return run

    def record_payments(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
        data: PayrollPaymentRecordRequest,
        actor: User,
    ) -> PayrollRun:
        """Mark items in an approved run as paid or failed (5.10).
        If all items are paid, run status transitions to 'paid'."""
        run = self.repo.get_by_id_for_update(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")

        if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError(
                f"Cannot record payments for a run with status '{run.status.value}'. "
                "Only an approved run can have payments recorded."
            )

        items = self.item_repo.list_by_run_id_for_update(run.id, company_id)
        item_map = {item.id: item for item in items}

        tz = company_timezone(self.db, company_id)
        today = local_date(utcnow(), tz)
        approved_date = local_date(run.approved_at, tz) if run.approved_at else today
        updated_item_ids: list[str] = []
        paid_employees: list[uuid.UUID] = []

        for p in data.payments:
            if p.item_id not in item_map:
                raise NotFoundError(f"Payroll item {p.item_id} not found in this run.")
            item = item_map[p.item_id]

            if item.payment_status == "paid":
                raise ConflictError(
                    f"Payroll item {item.id} has already been paid and cannot be modified."
                )

            if p.status == "paid" and item.on_hold:
                raise ConflictError(
                    "This salary is on hold; release the hold before marking it paid.",
                    details={"payroll_item_id": str(item.id)},
                )
            if p.status == "paid":
                paid_on = p.paid_on or today
                if paid_on > today:
                    raise ValidationError(
                        "Payment date cannot be in the future.",
                        details={"field": "paid_on"},
                    )
                if paid_on < approved_date:
                    raise ValidationError(
                        "Payment date cannot be before the payroll run approval date.",
                        details={"field": "paid_on"},
                    )
                item.payment_status = "paid"
                item.paid_on = paid_on
                item.bank_reference = p.bank_reference
                paid_employees.append(item.employee_id)
            else:
                item.payment_status = "failed"
                item.paid_on = None
                item.bank_reference = p.bank_reference

            updated_item_ids.append(str(item.id))

        # Check if all items in the run are paid
        if all(it.payment_status == "paid" for it in items):
            run.status = PayrollRunStatus.paid
            self.repo.update(run, status=PayrollRunStatus.paid)

        # Notify employees who were marked paid (after commit or during transaction via notify)
        emp_users: dict[uuid.UUID, uuid.UUID] = {}
        if paid_employees:
            emp_rows = list(
                self.db.scalars(
                    select(Employee).where(
                        Employee.company_id == company_id,
                        Employee.id.in_(paid_employees),
                    )
                ).all()
            )
            emp_users = {emp.id: emp.user_id for emp in emp_rows if emp.user_id is not None}
        for emp_id in paid_employees:
            u_id = emp_users.get(emp_id)
            if u_id:
                self.notification_service.notify(
                    company_id=company_id,
                    user_id=u_id,
                    type="PAYROLL_PAID",
                    title="Salary Disbursed",
                    message=f"Your salary for {run.month}/{run.year} has been marked as paid.",
                    action_url="/payroll/payslip",
                    entity_type="payroll_run",
                    entity_id=run.id,
                )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYROLL_PAYMENT_RECORDED",
            entity_type="payroll_run",
            entity_id=run.id,
            details={
                "run_id": str(run.id),
                "item_ids": updated_item_ids,
                "fields_changed": ["payment_status", "paid_on", "bank_reference"],
            },
        )
        self.db.commit()
        return run

    def list_run_payments(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
    ) -> list[dict[str, Any]]:
        """Return payment rows for run: employee, amount, status, bank reference, date."""
        run = self.repo.get_by_id(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")

        items = self.item_repo.list_by_run_id(run.id, company_id)
        if not items:
            return []

        employee_ids = [item.employee_id for item in items]
        emp_rows = list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.id.in_(employee_ids),
                )
            ).all()
        )
        emp_map = {emp.id: emp for emp in emp_rows}

        def _sort_key(it: PayrollItem) -> str:
            emp = emp_map.get(it.employee_id)
            return emp.employee_code if emp else ""

        results: list[dict[str, Any]] = []
        for item in sorted(items, key=_sort_key):
            emp = emp_map.get(item.employee_id)
            code = emp.employee_code if emp else ""
            first = emp.first_name if emp else ""
            last = emp.last_name if emp and emp.last_name else ""
            name = f"{first} {last}".strip() or "Unknown"
            results.append(
                {
                    "id": item.id,
                    "employee_id": item.employee_id,
                    "employee_name": name,
                    "employee_code": code,
                    "amount": item.net_salary,
                    "status": item.payment_status or "pending",
                    "bank_reference": item.bank_reference,
                    "paid_on": item.paid_on,
                }
            )
        return results

    def unlock_attendance(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
        data: PayrollRunAttendanceUnlockRequest,
        actor: User,
    ) -> PayrollRun:
        run = self.repo.get_by_id(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status != PayrollRunStatus.paid:
            raise ConflictError("Only a paid payroll run can be unlocked for attendance.")

        reason = (data.reason or "").strip()
        if not reason or len(reason) > 500:
            raise ValidationError("Reason must be between 1 and 500 characters.")

        now = utcnow()
        run.is_attendance_unlocked = True
        run.attendance_unlocked_at = now
        run.attendance_unlocked_by = actor.id
        run.attendance_unlock_reason = reason

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYROLL_RUN_ATTENDANCE_UNLOCKED",
            entity_type="payroll_run",
            entity_id=run.id,
            details={
                "run_id": str(run.id),
                "month": run.month,
                "year": run.year,
                "reason": reason,
                "unlocked_at": now.isoformat(),
            },
        )
        self.db.commit()
        return run

    def relock_attendance(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
        data: PayrollRunAttendanceRelockRequest,
        actor: User,
    ) -> PayrollRun:
        run = self.repo.get_by_id(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status != PayrollRunStatus.paid:
            raise ConflictError("Only a paid payroll run can be relocked for attendance.")

        reason = (data.reason or "").strip()
        if not reason or len(reason) > 500:
            raise ValidationError("Reason must be between 1 and 500 characters.")

        now = utcnow()
        run.is_attendance_unlocked = False
        run.attendance_unlocked_at = None
        run.attendance_unlocked_by = None
        run.attendance_unlock_reason = reason

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYROLL_RUN_ATTENDANCE_RELOCKED",
            entity_type="payroll_run",
            entity_id=run.id,
            details={
                "run_id": str(run.id),
                "month": run.month,
                "year": run.year,
                "reason": reason,
                "relocked_at": now.isoformat(),
            },
        )
        self.db.commit()
        return run

    def send_payslips(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
        employee_ids: list[uuid.UUID],
        actor: User,
    ) -> SendPayslipsResponse:
        """Send payslip emails for an approved or paid payroll run (B2, B3, B5)."""
        run = self.repo.get_by_id(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")

        if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError(
                f"Payslips can only be sent for approved or paid payroll runs; "
                f"this run is '{run.status.value}'."
            )

        items = self.item_repo.list_by_run_id(run.id, company_id)
        item_by_emp_id = {item.employee_id: item for item in items}

        if employee_ids:
            target_ids = list(employee_ids)
        else:
            target_ids = [item.employee_id for item in items]

        recipients: list[SendPayslipsRecipientResult] = []
        queued_ids: list[uuid.UUID] = []

        # Month and year details for the email
        month_dt = date(run.year, run.month, 1)
        month_name = month_dt.strftime("%B")
        num_days = monthrange(run.year, run.month)[1]
        fmt_date = company_date_formatter(self.db, company_id)
        start_date = fmt_date(date(run.year, run.month, 1))
        end_date = fmt_date(date(run.year, run.month, num_days))
        pay_period = pay_period_text(start_date, end_date)

        pay_dt = run.pay_date or local_date(
            run.approved_at or run.updated_at, company_timezone(self.db, company_id)
        )
        pay_date = fmt_date(pay_dt)

        company = self.company_repo.get_by_id(company_id)
        currency = company.currency if company is not None else ""
        base_url = settings.FRONTEND_BASE_URL.rstrip("/")
        payslip_url = f"{base_url}/payroll/payslip"

        for emp_id in target_ids:
            # 1. Check if employee exists in this company (a relieved one included, so
            # the reason given is the true one).
            emp = self.employee_repo.get_by_id_any_status(emp_id, company_id)
            if emp is None:
                recipients.append(
                    SendPayslipsRecipientResult(
                        employee_id=emp_id,
                        status="skipped",
                        reason="Employee not in this company",
                    )
                )
                continue

            # 2. Check if employee is in this payroll run
            item = item_by_emp_id.get(emp_id)
            if item is None:
                recipients.append(
                    SendPayslipsRecipientResult(
                        employee_id=emp_id,
                        status="skipped",
                        reason="Employee not in this run",
                    )
                )
                continue

            # Package 9 Part C: a relieved employee does not receive payslips, and a
            # payslip held back is not sent until it is released.
            if not emp.is_active:
                recipients.append(
                    SendPayslipsRecipientResult(
                        employee_id=emp_id,
                        status="skipped",
                        reason="Relieved employees do not receive payslips",
                    )
                )
                continue
            if item.payslip_state == "held":
                recipients.append(
                    SendPayslipsRecipientResult(
                        employee_id=emp_id,
                        status="skipped",
                        reason="Payslip is held back",
                    )
                )
                continue

            # 3. Check if employee has an email address on file
            if not emp.email or not emp.email.strip():
                recipients.append(
                    SendPayslipsRecipientResult(
                        employee_id=emp_id,
                        status="skipped",
                        reason="No email address on file",
                    )
                )
                continue

            # Format email figures and queue
            from app.modules.platform.service import NotificationRegistry, TemplateService

            if not NotificationRegistry(self.db).enabled(
                run.company_id, "payslip_ready", "employee", "email"
            ):
                recipients.append(
                    SendPayslipsRecipientResult(
                        employee_id=emp_id,
                        status="skipped",
                        reason="Payslip emails are switched off for this company",
                    )
                )
                continue

            gross = Decimal(str(item.gross_salary))
            deductions = Decimal(str(item.total_deductions))
            net = Decimal(str(item.net_salary))
            subject, text_body, html_body = TemplateService(self.db).render(
                run.company_id,
                "payroll.payslip_ready",
                {
                    "employee.first_name": emp.first_name,
                    "payslip.month": month_name,
                    "payslip.year": str(run.year),
                    "payslip.pay_period": pay_period,
                    "payslip.pay_date": pay_date,
                    "payslip.gross_pay": money_with_code(gross, currency),
                    "payslip.deductions": money_with_code(deductions, currency),
                    "payslip.net_pay": money_with_code(net, currency),
                    "payslip.link": payslip_url,
                },
                fallback=functools.partial(
                    payslip_email,
                    first_name=emp.first_name,
                    month_name=month_name,
                    year=run.year,
                    pay_period=pay_period,
                    pay_date=pay_date,
                    gross_pay=gross,
                    deductions=deductions,
                    net_pay=net,
                    currency=currency,
                    payslip_url=payslip_url,
                ),
            )

            send_email_task.delay(
                to=emp.email.strip(),
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )

            item.payslip_emailed_at = utcnow()
            queued_ids.append(emp_id)
            recipients.append(
                SendPayslipsRecipientResult(
                    employee_id=emp_id,
                    status="queued",
                    reason=None,
                )
            )

        delivery: Literal["console", "queued"] = (
            "console" if settings.EMAIL_BACKEND == "console" else "queued"
        )

        if queued_ids:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="PAYSLIPS_EMAILED",
                entity_type="payroll_run",
                entity_id=run.id,
                details={
                    "run_id": str(run.id),
                    "count": len(queued_ids),
                    "recipient_employee_ids": [str(i) for i in queued_ids],
                },
            )

        self.db.commit()

        return SendPayslipsResponse(
            run_id=run.id,
            delivery=delivery,
            total_selected=len(target_ids),
            queued_count=len(queued_ids),
            skipped_count=len(recipients) - len(queued_ids),
            recipients=recipients,
        )

    def _release_run_effects(self, company_id: uuid.UUID, run: PayrollRun) -> None:
        """Give back everything a not-yet-approved run took in, so the month can be worked
        out again (preview) or the run removed (delete). No commit."""
        from app.modules.payroll.payrun_steps_service import PayrunStepsService

        # Reimbursements locked into this run but never finalised (still APPROVED, not
        # PAID) lose the run reference and roll forward into the next working-out.
        self.db.execute(
            update(Reimbursement)
            .where(
                Reimbursement.company_id == company_id,
                Reimbursement.added_to_payroll_run_id == run.id,
                Reimbursement.status == ReimbursementStatus.approved,
            )
            .values(added_to_payroll_run_id=None)
        )

        # 8.3: one-off lines go back to pending; encashment lines the run made are removed;
        # B9: a recovery instalment the run took goes back to its plan.
        steps = PayrunStepsService(self.db)
        for row in self.adjustment_repo.for_run(run.id):
            if row.leave_balance_id is not None:
                self.adjustment_repo.delete(row)
            elif row.recovery_id is not None:
                steps.give_back_instalment(row)
            else:
                row.status = "pending"
                row.payroll_run_id = None
        self.db.flush()

    def preview_run(self, company_id: uuid.UUID, run_id: uuid.UUID, actor: User) -> PayrollRun:
        """8.11 / P40: Preview Run Payroll works a draft regular run out again in place.
        Everything saved since the run was made (one-off lines, step-3 bonuses, leave and
        attendance) reaches its figures; the run keeps its id and its completed steps.
        An approved or paid run is never worked out again (409)."""
        run = self.repo.get_by_id_for_update(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError(
                f"A payroll run with status '{run.status.value}' cannot be worked out again."
            )
        if run.run_type != PayrollRunType.regular:
            raise ConflictError("Only a regular payroll run can be previewed.")

        data = PayrollRunCreateRequest(month=run.month, year=run.year, run_type="regular")
        country = self.statutory_service.company_country(company_id)
        # Made (and committed) before anything is released, as in create_run.
        statutory_config = self.statutory_service.get_or_create(company_id)
        month_rates = self._rates_for_month(statutory_config, data, country)
        try:
            self._release_run_effects(company_id, run)
            self.item_repo.delete_for_run(run)
            self.work_out_auto_lines(company_id, run.year, run.month, write=True)
            return self._generate_run(
                company_id,
                data,
                run,
                actor,
                statutory_config,
                month_rates,
                audit_action="PAYROLL_RUN_PREVIEWED",
            )
        except Exception:
            self.db.rollback()
            raise

    def delete_run(self, company_id: uuid.UUID, run_id: uuid.UUID, actor: User) -> None:
        """Delete/cancel a payroll run. Allowed only if status in
        ('draft', 'processing', 'pending_approval') and not 'approved'/'paid'.
        """
        run = self.repo.get_by_id_for_update(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")

        if run.status in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError(
                f"Cannot delete a payroll run with status '{run.status.value}'. "
                "Only draft/unapproved runs can be deleted."
            )

        self._release_run_effects(company_id, run)

        # Delete the run (cascade deletes payroll items)
        self.repo.delete(run)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYROLL_RUN_DELETED",
            entity_type="payroll_run",
            entity_id=run_id,
            details={
                "month": run.month,
                "year": run.year,
                "status": run.status.value,
                "total_employees": run.total_employees,
            },
        )
        self.db.commit()


class PayslipService:
    """Routes 95-96 (Spec 10.6). A payslip is the stored item of its run, read as it was
    issued; an employee sees it only once the run is approved or paid."""

    def __init__(self, db: Session):
        self.db = db
        self.item_repo = PayrollItemRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.bank_repo = EmployeeBankAccountRepository(db)
        self.company_repo = CompanyRepository(db)
        self.company_settings_repo = CompanySettingsRepository(db)
        self.department_repo = DepartmentRepository(db)
        self.audit = AuditService(db)

    def _attach_accounts(
        self, company_id: uuid.UUID, items: list[PayrollItem], *, mask: bool
    ) -> list[PayrollItem]:
        """Attach payout_account_number, month and year to each item without touching the ORM model.
        Self-service payslips attach the full decrypted number; HR/manager views attach the masked
        number. If mask=True, decrypt is never called and plaintext is never loaded."""
        if not items:
            return items
        company = self.company_repo.get_by_id(company_id)
        attach_money(
            company.country if company else None, company.currency if company else None, items
        )
        employee_ids = list({i.employee_id for i in items})
        bank_map = self.bank_repo.active_by_employee(company_id, employee_ids)
        for item in items:
            bank = bank_map.get(item.employee_id)
            if bank is None:
                number = None
            elif mask:
                number = mask_payout_account_number(bank.account_last4)
            else:
                try:
                    number = decrypt_field(
                        bank.account_number_enc,
                        company_id=company_id,
                        column=BANK_ACCOUNT_COLUMN,
                    )
                except DecryptionFailedError:
                    number = mask_payout_account_number(bank.account_last4)
            object.__setattr__(item, "payout_account_number", number)
            # Attach month and year from associated payroll_run
            run = getattr(item, "payroll_run", None)
            if run is not None:
                object.__setattr__(item, "month", run.month)
                object.__setattr__(item, "year", run.year)
        return items

    def list_own(
        self, actor: User, page_params: PageParams, year: int | None, month: int | None
    ) -> tuple[list[PayrollItem], int, int]:
        employee = self.employee_repo.get_by_user_id(actor.company_id, actor.id)
        if employee is None:
            return [], 0, 0
        cfg = StatutoryConfigRepository(self.db).get_by_company(actor.company_id)
        items, total, pages = self.item_repo.list_payslips(
            actor.company_id,
            employee.id,
            page_params,
            released_only=True,
            auto_release=(cfg.payslip_release if cfg else "on_finalize") == "on_finalize",
            year=year,
            month=month,
        )
        self._attach_accounts(actor.company_id, items, mask=False)
        return items, total, pages

    def list_for_employee(
        self,
        actor: User,
        employee_id: uuid.UUID,
        page_params: PageParams,
        year: int | None,
        month: int | None,
    ) -> tuple[list[PayrollItem], int, int]:
        company_id = actor.company_id
        employee = self.employee_repo.get_by_id(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")

        items, total, pages = self.item_repo.list_payslips(
            company_id,
            employee.id,
            page_params,
            released_only=False,
            year=year,
            month=month,
        )
        if employee.user_id != actor.id:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="PAYSLIP_VIEWED_BY_HR",
                entity_type="employee",
                entity_id=employee.id,
                details={"employee_id": str(employee.id), "run_count": total},
            )
            self.db.commit()
        self._attach_accounts(company_id, items, mask=True)
        return items, total, pages

    def _payslip_template(
        self, company_id: uuid.UUID, item: PayrollItem, employee: Employee
    ) -> tuple[str, dict[str, Any]]:
        """What a payslip is drawn with: the template frozen on it at issue (S58), or,
        for one issued before the freeze, the employee's template today."""
        from app.core.document_layouts import DOCUMENT_KINDS, default_options, layout_keys
        from app.modules.payroll.template_freeze import is_usable, layout_and_options

        spec = DOCUMENT_KINDS["payslip"]
        layouts = layout_keys(spec)
        current: tuple[str, dict[str, Any]] = ("", {})
        if not is_usable(item.issued_template, layouts):
            found = DocumentTemplateService(self.db).resolve_template(
                company_id, "payslip", employee
            )
            current = (found["layout"], found["options"])
        return layout_and_options(item.issued_template, layouts, default_options(spec), current)

    def export_payslip_pdf(
        self, actor: User, payroll_item_id: uuid.UUID, employee_id: uuid.UUID | None = None
    ) -> tuple[bytes, str]:
        """The payslip PDF in the company's default payslip template. The tax number and
        bank account are only ever printed masked; YTD sums this fiscal year's approved
        and paid runs up to and including this one."""
        name_of = company_name_formatter(self.db, actor.company_id)
        from app.modules.payroll.pdf_export import generate_payslip_pdf
        from app.modules.payroll.repository import year_to_date_items

        company_id = actor.company_id
        item = self.item_repo.get_by_id(payroll_item_id, company_id)
        if item is None:
            raise NotFoundError("Payslip not found.")

        # Permissions: employee can only download their own payslip
        if employee_id is None:
            own = self.employee_repo.get_by_user_id(company_id, actor.id)
            if own is None or item.employee_id != own.id:
                raise ForbiddenError("You may only download your own payslip.")
            # Package 9 Part C: only a payslip the employee may see (finalized run, not held
            # back, released when the company releases by hand); otherwise as if absent.
            from app.modules.payroll.payslip_release_service import payslip_visible

            cfg = StatutoryConfigRepository(self.db).get_by_company(company_id)
            if not payslip_visible(item, cfg.payslip_release if cfg else "on_finalize"):
                raise NotFoundError("Payslip not found.")
            employee = own
        else:
            if actor.role not in (UserRole.hr_admin, UserRole.owner):
                raise ForbiddenError(
                    "Only HR administrators and owners can download employee payslips."
                )
            # HR may still produce a relieved employee's payslip (full and final).
            target_emp = self.employee_repo.get_by_id_any_status(employee_id, company_id)
            if target_emp is None or item.employee_id != target_emp.id:
                raise NotFoundError("Employee payslip not found.")
            employee = target_emp

        self._attach_accounts(company_id, [item], mask=True)
        layout, options = self._payslip_template(company_id, item, employee)

        company = self.company_repo.get_by_id(company_id)
        co_name, address_lines = _company_letterhead(company)
        run = item.payroll_run
        month = run.month if run is not None else getattr(item, "month", 1)
        year = run.year if run is not None else getattr(item, "year", None)
        if year is None:
            raise NotFoundError("Payslip not found.")
        m_name = _MONTH_NAMES[month - 1] if 1 <= month <= 12 else f"Month {month}"
        period_title = f"{m_name} {year}"

        fmt_date = company_date_formatter(self.db, company_id)
        emp_name = name_of(employee)
        dept_name = None
        if employee.department_id:
            dept = self.department_repo.get_by_id(employee.department_id, company_id)
            dept_name = dept.name if dept else None
        location_name = None
        if employee.location_id:
            from app.modules.identity.models import CompanyLocation

            loc = self.db.get(CompanyLocation, employee.location_id)
            if loc is not None and loc.company_id == company_id:
                location_name = loc.name

        # WP27: the company's country decides the currency, the tax identifier row and how
        # the net pay is worded.
        country = company.country if company else None
        pack = pack_for(country) or pack_for(DEFAULT_COUNTRY)
        assert pack is not None
        sym = pack.currency_symbol
        tax_masked = f"•••••••{employee.tax_id_last3}" if employee.tax_id_last3 else None
        emp_details = _payslip_details(
            options,
            name=emp_name,
            code=employee.employee_code,
            designation=employee.position,
            department=dept_name,
            location=location_name or (company.city if company else None),
            joined=fmt_date(employee.hire_date),
            pay_date=fmt_date(run.pay_date) if run is not None and run.pay_date else None,
            tax_label=pack.tax_id_label,
            tax_masked=tax_masked,
            bank_masked=getattr(item, "payout_account_number", None),
            period=period_title,
            statutory_ids=StatutoryIdsService(self.db).values(company_id, employee.id),
        )

        def money(value: Decimal) -> str:
            return f"{sym}{value:,.2f}"

        from app.core.document_layouts import shown_rows

        # S56: a component the template leaves off is not printed; totals stay the run's.
        earning_rows = shown_rows(list(item.earnings_json or []), options)
        deduction_rows = shown_rows(list(item.deductions_json or []), options)
        earnings_list = [
            (
                e.get("name") or e.get("code") or "Earning",
                money(Decimal(str(e.get("amount") or "0"))),
            )
            for e in earning_rows
        ]
        deductions_list = [
            (
                d.get("name") or d.get("code") or "Deduction",
                money(Decimal(str(d.get("amount") or "0"))),
            )
            for d in deduction_rows
        ]

        ytd_kwargs: dict[str, Any] = {}
        start_month = fiscal_year_start_month(country) or 1
        if options.get("show_ytd"):
            start_year = fiscal_year_start_year(start_month, year, month)
            items = year_to_date_items(
                self.db,
                company_id,
                employee.id,
                (start_year, start_month),
                (year, month),
                item.payroll_run_id,
            )
            e_sum: dict[str, Decimal] = {}
            d_sum: dict[str, Decimal] = {}
            for it in items:
                for r in it.earnings_json or []:
                    e_sum[_line_key(r)] = e_sum.get(_line_key(r), Decimal("0")) + Decimal(
                        str(r.get("amount") or "0")
                    )
                for r in it.deductions_json or []:
                    d_sum[_line_key(r)] = d_sum.get(_line_key(r), Decimal("0")) + Decimal(
                        str(r.get("amount") or "0")
                    )
            ytd_kwargs = {
                "earnings_ytd": [
                    money(e_sum.get(_line_key(r), Decimal("0"))) for r in earning_rows
                ],
                "deductions_ytd": [
                    money(d_sum.get(_line_key(r), Decimal("0"))) for r in deduction_rows
                ],
                "gross_ytd": money(sum((it.gross_salary for it in items), Decimal("0.00"))),
                "deductions_ytd_total": money(
                    sum((it.total_deductions for it in items), Decimal("0.00"))
                ),
            }

        contributions = [
            (
                c.get("name") or c.get("code") or "Contribution",
                money(Decimal(str(c.get("amount") or "0"))),
            )
            for c in item.employer_contributions_json or []
            if Decimal(str(c.get("amount") or "0")) != 0
        ]

        pdf_bytes = generate_payslip_pdf(
            company_name=co_name,
            company_address=address_lines[0] if address_lines else "",
            company_city_pin=address_lines[1] if len(address_lines) > 1 else "",
            period_title=period_title,
            employee_details=emp_details,
            net_payable=money(item.net_salary),
            paid_days=str(item.present_days + item.paid_leave_days),
            lop_days=str(item.lop_days),
            earnings=earnings_list,
            deductions=deductions_list,
            reimbursements=money(item.reimbursement_amount),
            currency_symbol=sym,
            # WP34: the net pay in words, the country's way (one shared formatter).
            net_pay_words=amount_in_words(item.net_salary, country),
            layout=layout,
            options=options,
            logo=_company_logo(company),
            gross_total=money(item.gross_salary),
            deductions_total=money(item.total_deductions),
            employer_contributions=contributions,
            has_reimbursements=item.reimbursement_amount > 0,
            **ytd_kwargs,
        )

        clean_emp = emp_name.replace(" ", "_")
        filename = f"Payslip_{clean_emp}_{m_name}_{year}.pdf"
        return pdf_bytes, filename


class EmployeeBankAccountService:
    """An employee's bank details (5.8). The employee keeps their own; owner and HR admin keep
    anyone's. The account number is encrypted, shown masked, and revealed in full only to
    owner and HR admin, with an audit row every time."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = EmployeeBankAccountRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.company_repo = CompanyRepository(db)
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)
        self.notify = NotificationService(db)

    def _target(self, actor: User, employee_id: uuid.UUID | None, *, write: bool) -> Employee:
        """The employee whose details are meant: the caller's own when `employee_id` is None."""
        own = self.employee_repo.get_by_user_id(actor.company_id, actor.id)
        if employee_id is None:
            if own is None:
                raise NotFoundError("Employee profile not found for current user.")
            target = own
        else:
            if actor.role not in BANK_ROLES and (own is None or own.id != employee_id):
                raise ForbiddenError(BANK_FORBIDDEN_MESSAGE)
            found = self.employee_repo.get_by_id_any_status(employee_id, actor.company_id)
            if found is None:
                raise NotFoundError(BANK_EMPLOYEE_NOT_FOUND_MESSAGE)
            target = found
        if write and not target.is_active:
            raise ConflictError(BANK_INACTIVE_MESSAGE)
        return target

    @staticmethod
    def _response(account: EmployeeBankAccount, number: str | None = None) -> BankAccountResponse:
        shown = number or mask_payout_account_number(account.account_last4)
        return BankAccountResponse(
            employee_id=account.employee_id,
            account_holder=account.account_holder,
            bank_name=account.bank_name,
            account_number=shown or "",
            ifsc_code=account.ifsc_code,
            updated_at=account.updated_at,
        )

    def view(self, actor: User, employee_id: uuid.UUID | None) -> BankAccountResponse:
        employee = self._target(actor, employee_id, write=False)
        account = self.repo.get_active(employee.id, actor.company_id)
        if account is None:
            raise NotFoundError(BANK_NOT_FOUND_MESSAGE)
        return self._response(account)

    def reveal(self, actor: User, employee_id: uuid.UUID | None) -> BankAccountResponse:
        """Reveal the full decrypted account number.

        Who may call:
        - Any company employee for their OWN account (employee_id=None).
        - hr_admin or owner for ANY employee in their company.
        super_admin is refused by the BANK_ROLES check and by _target returning 404.
        A request for another company's employee surfaces as 404 via _target.
        The last four digits are recorded in the audit row; the full number is
        never written to any log, audit row, or error message.
        """
        # An employee resolving a specific employee_id must own that record.
        # hr_admin / owner may target any employee_id.
        if employee_id is not None and actor.role not in BANK_ROLES:
            # Non-admin trying to reveal someone else — 404, not 403.
            raise NotFoundError(BANK_EMPLOYEE_NOT_FOUND_MESSAGE)

        employee = self._target(actor, employee_id, write=False)
        account = self.repo.get_active(employee.id, actor.company_id)
        if account is None:
            raise NotFoundError(BANK_NOT_FOUND_MESSAGE)
        number = decrypt_field(
            account.account_number_enc,
            company_id=actor.company_id,
            column=BANK_ACCOUNT_COLUMN,
        )
        # Audit records the last four only — never the full account number.
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="BANK_ACCOUNT_REVEALED",
            entity_type="employee_bank_account",
            entity_id=account.id,
            details={
                "employee_id": str(employee.id),
                "last_four": account.account_last4,
            },
        )
        self.db.commit()
        return self._response(account, number)

    @staticmethod
    def _check_bank_format(country: str, data: BankAccountRequest) -> None:
        check_bank_identifier(country, data.account_number, data.ifsc_code)

    def save(
        self, actor: User, employee_id: uuid.UUID | None, data: BankAccountRequest
    ) -> BankAccountResponse:
        company_id = actor.company_id
        employee = self._target(actor, employee_id, write=True)
        company = self.company_repo.get_by_id(company_id)
        if company is None or not is_payroll_ready(company.country):
            name = country_name(company.country) if company is not None else "this country"
            raise ConflictError(f"Payroll rules for {name} are not available yet")
        self._check_bank_format(company.country, data)

        current = self.repo.get_active(employee.id, company_id, lock=True)
        blob, number_changed = self._number(current, data.account_number, company_id)
        changed = [
            name
            for name, differs in (
                (
                    "account_holder",
                    current is None or current.account_holder != data.account_holder,
                ),
                ("bank_name", current is None or current.bank_name != data.bank_name),
                ("ifsc_code", current is None or current.ifsc_code != data.ifsc_code),
                ("account_number", number_changed),
            )
            if differs
        ]
        if current is not None and not changed:
            return self._response(current)

        if current is not None:
            self.repo.deactivate(current, utcnow())
        account = self.repo.create(
            company_id=company_id,
            employee_id=employee.id,
            account_holder=data.account_holder,
            bank_name=data.bank_name,
            account_number_enc=blob,
            account_last4=(
                current.account_last4
                if not number_changed and current is not None
                else data.account_number[-4:]
            ),
            ifsc_code=data.ifsc_code,
            is_active=True,
            created_by=actor.id,
        )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="BANK_ACCOUNT_SAVED",
            entity_type="employee_bank_account",
            entity_id=account.id,
            details={
                "employee_id": str(employee.id),
                "fields": changed,
                "first_save": current is None,
            },
        )
        self.db.commit()
        self._notify_change(actor, employee)
        return self._response(account)

    def _number(
        self, current: EmployeeBankAccount | None, submitted: str, company_id: uuid.UUID
    ) -> tuple[bytes, bool]:
        """The blob to store and whether the number differs from the stored one. The mask (or
        the stored number itself) keeps the stored blob; a new number is encrypted afresh."""
        if is_masked_account_number(submitted):
            if current is None:
                raise ValidationError(
                    "No account number is stored yet; enter the full number.",
                    details={"field": "account_number"},
                )
            if submitted.lstrip("*") not in ("", current.account_last4):
                raise ValidationError(
                    "The masked account number does not match the stored one.",
                    details={"field": "account_number"},
                )
            return current.account_number_enc, False
        if current is not None and current.account_last4 == submitted[-4:]:
            try:
                stored = decrypt_field(
                    current.account_number_enc,
                    company_id=company_id,
                    column=BANK_ACCOUNT_COLUMN,
                )
            except DecryptionFailedError:
                stored = None  # a damaged stored value is replaced by the number just entered
            if stored == submitted:
                return current.account_number_enc, False
        return encrypt_field(submitted, company_id=company_id, column=BANK_ACCOUNT_COLUMN), True

    def _notify_change(self, actor: User, employee: Employee) -> None:
        """Tell the other side, after the save is committed: the employee when someone else
        changed their details, HR-level users when the employee did. No number in the text."""
        company_id = actor.company_id
        if employee.user_id == actor.id:
            recipients = [
                user.id
                for user in self.user_repo.list_active_by_roles(company_id, BANK_ROLES)
                if user.id != actor.id
            ]
            title = "Employee bank details changed"
            message = f"Employee {employee.employee_code} changed their bank details."
        else:
            recipients = [employee.user_id] if employee.user_id is not None else []
            title = "Your bank details were changed"
            message = "Your bank details were updated by HR. Check them on the payroll page."
        try:
            for user_id in recipients:
                self.notify.notify(
                    company_id=company_id,
                    user_id=user_id,
                    type=BANK_NOTIFICATION_TYPE,
                    title=title,
                    message=message,
                    action_url=BANK_PAGE_URL,
                    entity_type="employee",
                    entity_id=employee.id,
                )
            self.db.commit()
        except Exception:  # noqa: BLE001 - the save is already committed; a notice must not undo it
            self.db.rollback()
            logger.warning("bank_details_notification_failed", exc_info=True)


class PaymentFileService:
    """`GET /payroll/runs/{id}/payment-file` (5.8): the file is built from the payment lines
    saved when the run was approved, never from today's bank details."""

    def __init__(self, db: Session):
        self.db = db
        self.run_repo = PayrollRunRepository(db)
        self.payment_repo = PayrollRunPaymentRepository(db)
        self.company_repo = CompanyRepository(db)
        self.audit = AuditService(db)

    def export(
        self, actor: User, run_id: uuid.UUID, format_name: str
    ) -> tuple[bytes, str, str, int]:
        """The file bytes, its name, its content type and how many employees were left out."""
        company_id = actor.company_id
        file_format = PAYMENT_FILE_FORMATS.get(format_name)
        if file_format is None:
            known = ", ".join(sorted(PAYMENT_FILE_FORMATS))
            raise ValidationError(
                f"Unknown payment file format '{format_name}'. Known formats: {known}.",
                details={"field": "format", "allowed": sorted(PAYMENT_FILE_FORMATS)},
            )
        run = self.run_repo.get_by_id(run_id, company_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError(
                f"A payment file can be made only for an approved or paid run; this run is "
                f"'{run.status.value}'."
            )
        lines = self.payment_repo.list_for_run(run.id, company_id)
        if not lines:
            raise ConflictError(NO_PAYMENT_LINES_MESSAGE)
        payable = [line for line in lines if line.excluded_reason is None]
        if not payable:
            raise ConflictError(NOBODY_PAYABLE_MESSAGE)
        company = self.company_repo.get_by_id(company_id)
        currency = company.currency if company is not None else ""
        paid_on = (run.pay_date or (run.approved_at or run.updated_at).date()).isoformat()
        rows = [
            PaymentLine(
                payment_reference=f"PAY-{run.year}{run.month:02d}-{line.employee_code}",
                employee_code=line.employee_code,
                account_holder=line.account_holder or "",
                bank_name=line.bank_name or "",
                account_number=decrypt_field(
                    line.account_number_enc or b"",
                    company_id=company_id,
                    column=PAYMENT_ACCOUNT_COLUMN,
                ),
                bank_code=line.ifsc_code or "",
                amount=f"{line.amount:.2f}",
                currency=currency,
                payment_date=paid_on,
                narration=f"Salary {run.year}-{run.month:02d}",
            )
            for line in payable
        ]
        content = file_format.build(rows)
        excluded = len(lines) - len(payable)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYMENT_FILE_EXPORTED",
            entity_type="payroll_run",
            entity_id=run.id,
            details={
                "format": file_format.name,
                "row_count": len(rows),
                "excluded_count": excluded,
            },
        )
        self.db.commit()
        return (
            content,
            file_format.filename(run.year, run.month),
            file_format.content_type,
            excluded,
        )


class ReimbursementService:
    """Routes 97-99 (Spec 10.6)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = ReimbursementRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.audit = AuditService(db)
        self.notify = NotificationService(db)

    # --- submit -------------------------------------------------------------

    def submit_claim(
        self, company_id: uuid.UUID, data: ReimbursementCreateRequest, actor: User
    ) -> Reimbursement:
        name_of = company_name_formatter(self.db, company_id)
        emp = self.employee_repo.get_by_user_id(company_id, actor.id)
        if emp is None:
            raise NotFoundError("Employee profile not found for current user.")

        today = company_today(self.db, company_id, now=utcnow())
        if data.expense_date > today:
            raise ValidationError("The expense date cannot be in the future.")
        if data.expense_date < today - timedelta(days=MAX_EXPENSE_AGE_DAYS):
            raise ValidationError(
                f"The expense date cannot be older than {MAX_EXPENSE_AGE_DAYS} days."
            )

        self._check_receipt(company_id, data.file_object_id, actor)
        if self.repo.receipt_in_use(company_id, data.file_object_id):
            raise ConflictError(RECEIPT_IN_USE_MESSAGE)
        if self.repo.open_duplicate_exists(
            company_id, emp.id, data.expense_date, data.type, data.amount
        ):
            raise ConflictError(DUPLICATE_CLAIM_MESSAGE)

        try:
            claim = self.repo.create(
                company_id=company_id,
                employee_id=emp.id,
                type=data.type,
                amount=data.amount,
                expense_date=data.expense_date,
                description=data.description,
                file_object_id=data.file_object_id,
                status=ReimbursementStatus.pending,
            )
        except IntegrityError as exc:
            # Two requests passed the checks above together; the unique indexes decide.
            self.db.rollback()
            if "uq_reimbursements_open_receipt" in str(exc.orig):
                raise ConflictError(RECEIPT_IN_USE_MESSAGE) from None
            raise ConflictError(DUPLICATE_CLAIM_MESSAGE) from None

        self._audit(company_id, actor, "REIMBURSEMENT_SUBMITTED", claim)
        name = name_of(emp)
        for user_id in self._chain_user_ids(company_id, emp):
            self._tell(
                company_id,
                user_id,
                "reimbursement_submitted",
                "New reimbursement claim",
                f"{name} submitted a reimbursement claim for review.",
                claim,
            )
        self.db.commit()
        return claim

    def _check_receipt(self, company_id: uuid.UUID, file_id: uuid.UUID, actor: User) -> None:
        """The receipt must be a file of this company that the claimant uploaded. Someone
        else's file, another company's file and a missing file all give the same answer."""
        receipt = self.repo.get_receipt_file(company_id, file_id)
        if receipt is None or receipt.uploaded_by != actor.id:
            raise NotFoundError(RECEIPT_NOT_FOUND_MESSAGE)
        if receipt.file_type not in RECEIPT_FILE_TYPES:
            raise ValidationError("The receipt must be a PDF, PNG or JPG file.")

    # --- list ---------------------------------------------------------------

    def list_claims(
        self,
        company_id: uuid.UUID,
        actor: User,
        page_params: PageParams,
        status: ReimbursementStatus | None = None,
        employee_id: uuid.UUID | None = None,
        month: int | None = None,
        year: int | None = None,
    ) -> tuple[list[Reimbursement], int, int]:
        if actor.role in HR_LEVEL_ROLES:
            return self.repo.list_claims(
                company_id,
                page_params,
                employee_id=employee_id,
                status=status,
                month=month,
                year=year,
            )
        own = self.employee_repo.get_by_user_id(company_id, actor.id)
        if own is None:
            return [], 0, 0
        visible = [own.id]
        if actor.role == UserRole.manager:
            visible += self.employee_repo.list_direct_report_ids(company_id, own.id)
        if employee_id is not None:
            # A filter can only narrow what the caller may already see.
            visible = [employee_id] if employee_id in visible else []
        return self.repo.list_claims(
            company_id, page_params, employee_ids=visible, status=status, month=month, year=year
        )

    # --- decide -------------------------------------------------------------

    def review_claim(
        self,
        company_id: uuid.UUID,
        reimbursement_id: uuid.UUID,
        data: ReimbursementReviewRequest,
        actor: User,
    ) -> Reimbursement:
        # A plain employee role never decides; refused before any lookup, with the message a
        # manager outside the reporting chain gets.
        require_deciding_role(actor)
        claim = self.repo.get_by_id_for_update(reimbursement_id, company_id)
        if claim is None:
            raise NotFoundError(CLAIM_NOT_FOUND_MESSAGE)
        target_emp = self.employee_repo.get_by_id_any_status(claim.employee_id, company_id)
        if target_emp is None:
            raise ForbiddenError(DEFAULT_FORBIDDEN_MESSAGE)
        verify_approval_authority(self.db, actor, target_emp)

        if claim.status != ReimbursementStatus.pending:
            raise ConflictError(
                f"Reimbursement claim is not pending (current status: {claim.status.value})."
            )

        # Block anyone from approving a claim already locked into a pay run
        if claim.added_to_payroll_run_id is not None:
            raise ConflictError(
                "This claim is already locked into a payroll run and cannot be modified."
            )

        approving = data.action == "approve"
        new_status = ReimbursementStatus.approved if approving else ReimbursementStatus.rejected
        self.repo.update(
            claim,
            status=new_status,
            approved_by=actor.id,
            approved_at=utcnow() if approving else None,
            rejection_reason=None if approving else data.rejection_reason,
        )
        self._audit(
            company_id,
            actor,
            "REIMBURSEMENT_APPROVED" if approving else "REIMBURSEMENT_REJECTED",
            claim,
        )
        if target_emp.user_id is not None:
            self._tell(
                company_id,
                target_emp.user_id,
                f"reimbursement_{new_status.value}",
                f"Reimbursement claim {new_status.value}",
                f"Your reimbursement claim was {new_status.value}.",
                claim,
            )
        self.db.commit()
        return claim

    # --- withdraw -----------------------------------------------------------

    def withdraw_claim(
        self, company_id: uuid.UUID, reimbursement_id: uuid.UUID, actor: User
    ) -> Reimbursement:
        claim = self.repo.get_by_id_for_update(reimbursement_id, company_id)
        if claim is None:
            raise NotFoundError(CLAIM_NOT_FOUND_MESSAGE)
        own = self.employee_repo.get_by_user_id(company_id, actor.id)
        if own is None or own.id != claim.employee_id:
            raise ForbiddenError("Only the person who made the claim can withdraw it.")
        if claim.status != ReimbursementStatus.pending or claim.added_to_payroll_run_id:
            raise ConflictError("Only a pending claim can be withdrawn.")

        self.repo.update(claim, status=ReimbursementStatus.withdrawn)
        self._audit(company_id, actor, "REIMBURSEMENT_WITHDRAWN", claim)
        self.db.commit()
        return claim

    # --- receipt view -------------------------------------------------------

    def open_receipt(
        self, company_id: uuid.UUID, reimbursement_id: uuid.UUID, actor: User
    ) -> tuple[Path, str, str]:
        """The stored receipt of a claim: (path on disk, file name, content type). Allowed
        for the claimant, anyone who may approve the claim (reporting chain, HR-level) and
        HR-level; everyone else gets one refusal. A view by anyone but the claimant is
        audited, in the same save, only when a file is really served."""
        claim = self.repo.get_by_id(reimbursement_id, company_id)
        if claim is None:
            raise NotFoundError(CLAIM_NOT_FOUND_MESSAGE)

        own = self.employee_repo.get_by_user_id(company_id, actor.id)
        is_claimant = own is not None and own.id == claim.employee_id
        if not is_claimant and actor.role not in HR_LEVEL_ROLES:
            target = self.employee_repo.get_by_id_any_status(claim.employee_id, company_id)
            try:
                can_approve_for(self.db, actor, target)
            except ForbiddenError:
                raise ForbiddenError(RECEIPT_FORBIDDEN_MESSAGE) from None

        receipt = (
            self.repo.get_receipt_file(company_id, claim.file_object_id)
            if claim.file_object_id is not None
            else None
        )
        if receipt is None:
            raise NotFoundError(RECEIPT_NOT_FOUND_MESSAGE)
        # The same containment and disk checks the platform file download makes.
        path = Path(receipt.storage_path).resolve()
        if not path.is_relative_to(Path(settings.UPLOAD_DIR).resolve()) or not path.is_file():
            raise NotFoundError(RECEIPT_NOT_FOUND_MESSAGE)

        if not is_claimant:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="REIMBURSEMENT_RECEIPT_VIEWED",
                entity_type="reimbursement",
                entity_id=claim.id,
                details={
                    "employee_id": str(claim.employee_id),
                    "file_object_id": str(receipt.id),
                },
            )
            self.db.commit()
        return path, receipt.file_name, receipt.file_type

    # --- shared -------------------------------------------------------------

    def _audit(self, company_id: uuid.UUID, actor: User, action: str, claim: Reimbursement) -> None:
        """Ids, type and status only: never the description, the reason or the file name."""
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=action,
            entity_type="reimbursement",
            entity_id=claim.id,
            details={
                "employee_id": str(claim.employee_id),
                "type": claim.type.value,
                "status": claim.status.value,
            },
        )

    def _tell(
        self,
        company_id: uuid.UUID,
        user_id: uuid.UUID,
        kind: str,
        title: str,
        message: str,
        claim: Reimbursement,
    ) -> None:
        self.notify.notify(
            company_id=company_id,
            user_id=user_id,
            type=kind,
            title=title,
            message=message,
            action_url=CLAIMS_PAGE_URL,
            entity_type="reimbursement",
            entity_id=claim.id,
        )

    def _chain_user_ids(self, company_id: uuid.UUID, employee: Employee) -> list[uuid.UUID]:
        """Users of the active managers above the employee: the people who can approve."""
        users: list[uuid.UUID] = []
        seen = {employee.id}
        current = employee.reporting_manager_id
        for _ in range(MAX_CHAIN_DEPTH):
            if current is None or current in seen:
                break
            seen.add(current)
            manager = self.employee_repo.get_by_id_any_status(current, company_id)
            if manager is None:
                break
            if manager.is_active and manager.user_id is not None:
                users.append(manager.user_id)
            current = manager.reporting_manager_id
        return users


# =========================================================================
# Spec 1A: Tax Worksheet Service
# =========================================================================


class TaxWorksheetService:
    def __init__(self, db: Session):
        self.db = db
        self.employee_repo = EmployeeRepository(db)
        self.salary_repo = EmployeeSalaryRepository(db)
        self.structure_repo = SalaryStructureRepository(db)
        self.statutory_repo = StatutoryConfigRepository(db)
        self.tax_repo = TaxSlabRepository(db)
        self.item_repo = PayrollItemRepository(db)
        self.company_repo = CompanyRepository(db)
        self.company_settings_repo = CompanySettingsRepository(db)
        self.user_repo = UserRepository(db)

    def _resolve_target_employee(self, actor: User, employee_id: uuid.UUID | None) -> Employee:
        company_id = actor.company_id
        if employee_id is None:
            emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if emp is None:
                raise NotFoundError("Employee profile not found.")
            return emp

        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            emp_self = self.employee_repo.get_by_user_id(company_id, actor.id)
            if emp_self is None or emp_self.id != employee_id:
                raise ForbiddenError(
                    "Only HR admin and Owner can view another employee's worksheet."
                )

        emp = self.employee_repo.get_by_id(employee_id, company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    def get_worksheet(
        self, actor: User, employee_id: uuid.UUID | None, month: int, year: int
    ) -> TaxWorksheetResponse:
        name_of = company_name_formatter(self.db, actor.company_id)
        company_id = actor.company_id
        employee = self._resolve_target_employee(actor, employee_id)

        # WP35: the country is the company's, never a guess. A missing statutory config used
        # to mean India's slabs for any company; a country whose pack has no income tax is
        # now refused instead of computed.
        company = self.company_repo.get_by_id(company_id)
        country = company.country if company is not None else None
        pack = pack_for(country)
        start_month = pack.fiscal_year_start_month if pack is not None else None
        if pack is None or start_month is None or not pack.offers("income_tax"):
            raise ConflictError(
                f"Income tax is not worked out for companies in {country_name(country or '')}."
            )
        fy_start_year = fiscal_year_start_year(start_month, year, month)
        fy_str = f"{fy_start_year}-{fy_start_year + 1}"

        statutory_config = self.statutory_repo.get_by_company(company_id)
        regime = (
            statutory_config.default_tax_regime
            if statutory_config
            else TaxRegime(pack.default_tax_regime or TaxRegime.new.value)
        )

        tax_slabs = self.tax_repo.list_for(pack.country, fy_str, regime)
        if not tax_slabs:
            msg = (
                f"No income-tax slabs for the {regime.value} regime, "
                f"financial year {fy_str}, are on file."
            )
            raise ConflictError(msg)

        # 1. Released runs for the FY
        stmt = (
            select(PayrollItem, PayrollRun)
            .join(PayrollRun, PayrollItem.payroll_run_id == PayrollRun.id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee.id,
                PayrollRun.company_id == company_id,
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollItem.deleted_at.is_(None),
                PayrollRun.deleted_at.is_(None),
                or_(
                    and_(PayrollRun.year == fy_start_year, PayrollRun.month >= 4),
                    and_(PayrollRun.year == fy_start_year + 1, PayrollRun.month <= 3),
                ),
            )
            .order_by(PayrollRun.year.asc(), PayrollRun.month.asc())
        )
        released_rows = self.db.execute(stmt).all()
        released_by_month: dict[int, PayrollItem] = {run.month: item for item, run in released_rows}

        emp_full_name = name_of(employee)
        pan_num = None
        pan_warn = None
        if employee.tax_id_enc:
            try:
                pan_num = decrypt_field(
                    employee.tax_id_enc, company_id=company_id, column=TAX_ID_AAD_COLUMN
                )
            except Exception:
                pan_num = f"•••••••{employee.tax_id_last3}" if employee.tax_id_last3 else None
        elif employee.tax_id_last3:
            pan_num = f"•••••••{employee.tax_id_last3}"

        if not pan_num:
            pan_warn = (
                "No PAN on record. Under Section 206AA of the Income Tax Act, tax may be "
                "deductible at higher rates. Please ensure HR updates your PAN."
            )

        # Check if the requested month itself has a released run
        if month not in released_by_month:
            zero_col = TaxWorksheetColumnItem(
                code="NONE", name="", actual="0.00", projection="0.00", total="0.00"
            )
            return TaxWorksheetResponse(
                status="no_payroll",
                message=f"No released payroll run exists for {month:02d}/{year}.",
                month=month,
                year=year,
                financial_year=fy_str,
                regime=regime.value,
                employee_id=employee.id,
                employee_name=emp_full_name,
                employee_code=employee.employee_code,
                designation=employee.position,
                pan_number=pan_num,
                pan_warning=pan_warn,
                gross_earnings=[],
                total_gross=zero_col,
                allowances_exempt=zero_col,
                previous_employment_taxable_income=zero_col,
                standard_deduction=zero_col,
                section_deductions=[],
                income_chargeable_salaries=zero_col,
                other_income=zero_col,
                chapter_via_deductions_qualifying=zero_col,
                chapter_via_deductions_deductible=zero_col,
                total_taxable_income="0.00",
                slab_breakdowns=[],
                gross_tax_liability="0.00",
                rebate_87a="0.00",
                marginal_relief="0.00",
                tax_after_rebate="0.00",
                surcharge="0.00",
                health_education_cess="0.00",
                total_tax_payable="0.00",
                tds_till_last_month="0.00",
                tds_this_month="0.00",
                tds_previous_employer="0.00",
                total_tds_paid="0.00",
                tax_payable_or_refundable="0.00",
                remaining_months_count=0,
                monthly_tds_remaining="0.00",
            )

        # 2. Sequence of 12 months for the FY: (month, year)
        fy_months = [
            (4, fy_start_year),
            (5, fy_start_year),
            (6, fy_start_year),
            (7, fy_start_year),
            (8, fy_start_year),
            (9, fy_start_year),
            (10, fy_start_year),
            (11, fy_start_year),
            (12, fy_start_year),
            (1, fy_start_year + 1),
            (2, fy_start_year + 1),
            (3, fy_start_year + 1),
        ]
        target_idx = next(i for i, (m, y) in enumerate(fy_months) if m == month and y == year)
        actual_months = fy_months[: target_idx + 1]
        projection_months = fy_months[target_idx + 1 :]

        # 3. Sum ACTUAL earnings by component from released runs up to requested month
        actual_components: dict[str, dict[str, Any]] = {}
        actual_total_gross = Decimal("0.00")
        actual_tds_till_last = Decimal("0.00")
        actual_tds_this_month = Decimal("0.00")

        for m, y in actual_months:
            item = released_by_month.get(m)
            if item is None:
                continue
            actual_total_gross += item.gross_salary
            earnings_json = item.earnings_json or []
            for e in earnings_json:
                code = e.get("code", "EARNING")
                name = e.get("name", code)
                amount = Decimal(str(e.get("amount", "0.00")))
                if code not in actual_components:
                    actual_components[code] = {
                        "code": code,
                        "name": name,
                        "amount": Decimal("0.00"),
                    }
                actual_components[code]["amount"] += amount

            # TDS tracking
            deductions_json = item.deductions_json or []
            m_tds = Decimal("0.00")
            for d in deductions_json:
                if d.get("code") == TAX_LINE_CODE:
                    m_tds += Decimal(str(d.get("amount", "0.00")))
            if m == month and y == year:
                actual_tds_this_month += m_tds
            else:
                actual_tds_till_last += m_tds

        # 4. Compute PROJECTION from current salary structure for remaining months
        proj_components: dict[str, dict[str, Any]] = {}
        proj_total_gross = Decimal("0.00")
        rem_months_count = len(projection_months)

        latest_salary = self.salary_repo.get_latest(employee.id, company_id)
        if latest_salary is not None and rem_months_count > 0:
            structure = self.structure_repo.get_by_id_including_deleted(
                latest_salary.structure_id, company_id
            )
            if structure is not None:
                earning_amounts, _, monthly_gross = resolve_monthly_earning_breakdown(
                    structure.components, latest_salary.ctc
                )
                proj_total_gross = monthly_gross * Decimal(str(rem_months_count))
                for ea in earning_amounts:
                    amt = (ea.amount or Decimal("0.00")) * Decimal(str(rem_months_count))
                    proj_components[ea.code] = {
                        "code": ea.code,
                        "name": ea.name,
                        "amount": amt,
                    }

        # Combine component rows
        all_codes = list(actual_components.keys())
        for c in proj_components.keys():
            if c not in all_codes:
                all_codes.append(c)

        gross_earnings_items: list[TaxWorksheetColumnItem] = []
        for code in all_codes:
            name = (
                actual_components.get(code, {}).get("name")
                or proj_components.get(code, {}).get("name")
                or code
            )
            act_amt = actual_components.get(code, {}).get("amount", Decimal("0.00"))
            proj_amt = proj_components.get(code, {}).get("amount", Decimal("0.00"))
            tot_amt = act_amt + proj_amt
            gross_earnings_items.append(
                TaxWorksheetColumnItem(
                    code=code,
                    name=name,
                    actual=f"{act_amt:.2f}",
                    projection=f"{proj_amt:.2f}",
                    total=f"{tot_amt:.2f}",
                )
            )

        tot_gross_total = actual_total_gross + proj_total_gross
        total_gross_col = TaxWorksheetColumnItem(
            code="TOTAL_GROSS",
            name="Gross Salary",
            actual=f"{actual_total_gross:.2f}",
            projection=f"{proj_total_gross:.2f}",
            total=f"{tot_gross_total:.2f}",
        )

        rules = tax_slabs[0].surcharge_rules or {}
        std_deduction_val = Decimal(str(rules.get("standard_deduction", "0.00")))

        # Rule for annual-only items (Sec 16(ia) standard deduction and net chargeable salaries):
        # Apportion proportionally across passed months and remaining projection months of the FY
        # so that every single row strictly satisfies: actual + projection == total.
        elapsed_months_count = len(actual_months)  # e.g. 7 for October
        total_fy_months = 12
        if total_fy_months > 0 and std_deduction_val > Decimal("0.00"):
            act_std_ded = _round(
                std_deduction_val
                * Decimal(str(elapsed_months_count))
                / Decimal(str(total_fy_months))
            )
            proj_std_ded = std_deduction_val - act_std_ded
        else:
            act_std_ded = Decimal("0.00")
            proj_std_ded = Decimal("0.00")

        std_deduction_col = TaxWorksheetColumnItem(
            code="STD_DED",
            name="Standard Deduction under Section 16(ia)",
            actual=f"{act_std_ded:.2f}",
            projection=f"{proj_std_ded:.2f}",
            total=f"{std_deduction_val:.2f}",
        )

        taxable_salaries = max(Decimal("0.00"), tot_gross_total - std_deduction_val)
        act_taxable_salaries = max(Decimal("0.00"), actual_total_gross - act_std_ded)
        proj_taxable_salaries = max(Decimal("0.00"), proj_total_gross - proj_std_ded)
        # Ensure exact actual + projection == total for net taxable salaries
        proj_taxable_salaries = taxable_salaries - act_taxable_salaries

        salaries_col = TaxWorksheetColumnItem(
            code="INC_SALARIES",
            name="Income Chargeable Under the Head Salaries",
            actual=f"{act_taxable_salaries:.2f}",
            projection=f"{proj_taxable_salaries:.2f}",
            total=f"{taxable_salaries:.2f}",
        )

        zero_col = TaxWorksheetColumnItem(
            code="NONE", name="", actual="0.00", projection="0.00", total="0.00"
        )

        total_taxable_income = taxable_salaries

        # 5. Tax liability computation on total_taxable_income
        slab_rows: list[TaxWorksheetSlabRow] = []
        gross_tax = Decimal("0.00")
        for slab in sorted(tax_slabs, key=lambda s: s.min_income):
            rate_pct = slab.rate_percent
            min_inc = slab.min_income
            max_inc = slab.max_income
            if total_taxable_income > min_inc:
                top = (
                    total_taxable_income if max_inc is None else min(total_taxable_income, max_inc)
                )
                # Slabs are seeded with min_inc like 400000.01; normalize to boundary base
                # for accurate width
                base_min = (
                    min_inc.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                    if min_inc > 0
                    else min_inc
                )
                taxable_bracket = max(Decimal("0.00"), top - base_min)
                bracket_tax = (taxable_bracket * rate_pct / Decimal("100")).quantize(
                    TWO_PLACES, rounding=ROUND_HALF_UP
                )
                gross_tax += bracket_tax
            else:
                taxable_bracket = Decimal("0.00")
                bracket_tax = Decimal("0.00")

            slab_label = (
                f"{format_money(min_inc, country)} - {format_money(max_inc, country)}"
                if max_inc is not None
                else f"Above {format_money(min_inc, country)}"
            )
            slab_rows.append(
                TaxWorksheetSlabRow(
                    slab_range=slab_label,
                    rate_percent=f"{rate_pct:.1f}%",
                    taxable_amount=f"{taxable_bracket:.2f}",
                    tax_amount=f"{bracket_tax:.2f}",
                )
            )

        rebate = rules.get("rebate_87a") or {}
        rebate_limit = Decimal(str(rebate.get("income_limit", "0.00")))
        rebate_max = Decimal(str(rebate.get("max_rebate", "0.00")))
        cess_percent = tax_slabs[0].cess_percent

        computed_rebate = Decimal("0.00")
        marginal_relief = Decimal("0.00")
        tax_after_rebate = gross_tax

        if total_taxable_income <= rebate_limit:
            computed_rebate = min(gross_tax, rebate_max)
            tax_after_rebate = gross_tax - computed_rebate
        elif regime == TaxRegime.new and total_taxable_income > rebate_limit:
            capped_tax = total_taxable_income - rebate_limit
            if gross_tax > capped_tax:
                marginal_relief = gross_tax - capped_tax
                tax_after_rebate = capped_tax

        cess_amount = (tax_after_rebate * cess_percent / Decimal("100")).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )
        total_tax_payable = tax_after_rebate + cess_amount

        total_tds_paid = actual_tds_till_last + actual_tds_this_month
        tax_rem = max(Decimal("0.00"), total_tax_payable - total_tds_paid)
        monthly_tds_rem = (
            (tax_rem / Decimal(str(rem_months_count))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            if rem_months_count > 0
            else Decimal("0.00")
        )

        return TaxWorksheetResponse(
            status="available",
            message=None,
            month=month,
            year=year,
            financial_year=fy_str,
            regime=regime.value,
            employee_id=employee.id,
            employee_name=emp_full_name,
            employee_code=employee.employee_code,
            designation=employee.position,
            pan_number=pan_num,
            pan_warning=pan_warn,
            gross_earnings=gross_earnings_items,
            total_gross=total_gross_col,
            allowances_exempt=zero_col,
            previous_employment_taxable_income=zero_col,
            standard_deduction=std_deduction_col,
            section_deductions=[],
            income_chargeable_salaries=salaries_col,
            other_income=zero_col,
            chapter_via_deductions_qualifying=zero_col,
            chapter_via_deductions_deductible=zero_col,
            total_taxable_income=f"{total_taxable_income:.2f}",
            slab_breakdowns=slab_rows,
            gross_tax_liability=f"{gross_tax:.2f}",
            rebate_87a=f"{computed_rebate:.2f}",
            marginal_relief=f"{marginal_relief:.2f}",
            tax_after_rebate=f"{tax_after_rebate:.2f}",
            surcharge="0.00",
            health_education_cess=f"{cess_amount:.2f}",
            total_tax_payable=f"{total_tax_payable:.2f}",
            tds_till_last_month=f"{actual_tds_till_last:.2f}",
            tds_this_month=f"{actual_tds_this_month:.2f}",
            tds_previous_employer="0.00",
            total_tds_paid=f"{total_tds_paid:.2f}",
            tax_payable_or_refundable=f"{tax_rem:.2f}",
            remaining_months_count=rem_months_count,
            monthly_tds_remaining=f"{monthly_tds_rem:.2f}",
        )

    def export_tax_worksheet_pdf(
        self, actor: User, employee_id: uuid.UUID | None, month: int, year: int
    ) -> tuple[bytes, str]:
        from app.modules.payroll.pdf_export import generate_tax_worksheet_pdf

        worksheet = self.get_worksheet(actor, employee_id, month, year)
        company = self.company_repo.get_by_id(actor.company_id)
        co_name = company.name if company else "Company"
        addr_line = company.address or "" if company else ""
        city_pin = f"{company.city or ''} {company.pincode or ''}".strip() if company else ""
        ws_country = company.country if company else None
        ws_pack = pack_for(ws_country)
        # Package 23 (box 1): amounts follow the company's number format.
        from app.core.locale import company_number_locale

        _money = functools.partial(
            format_money,
            number_locale=company_number_locale(self.db, actor.company_id, ws_country),
        )

        month_names = [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ]
        m_name = month_names[month - 1] if 1 <= month <= 12 else f"Month {month}"
        period_title = f"{m_name} {year}"

        gross_rows = [
            ("Monthly Gross Salary", _money(worksheet.total_gross.actual, ws_country)),
            (
                "Gross Salary (Annualized: 12 Months)",
                _money(worksheet.total_gross.total, ws_country),
            ),
            ("Income from Other Sources", _money(0, ws_country)),
            ("Gross Total Income", _money(worksheet.total_gross.total, ws_country)),
            (
                "Less: Standard Deduction under Section 16(ia)",
                _money(worksheet.standard_deduction.total, ws_country, signed_prefix="- "),
            ),
        ]

        tax_rows = [
            (
                f"Tax as per Slabs ({worksheet.regime})",
                _money(worksheet.gross_tax_liability, ws_country),
            ),
            (
                "Less: Tax Rebate under Section 87A",
                _money(worksheet.rebate_87a, ws_country, signed_prefix="- "),
            ),
            ("Net Tax before Cess", _money(worksheet.tax_after_rebate, ws_country)),
            (
                "Health & Education Cess (4%)",
                _money(worksheet.health_education_cess, ws_country),
            ),
        ]

        monthly_tds_val = (
            worksheet.monthly_tds_remaining
            if worksheet.monthly_tds_remaining
            else worksheet.tds_this_month
        )

        pdf_bytes = generate_tax_worksheet_pdf(
            company_name=co_name,
            company_address=addr_line,
            company_city_pin=city_pin,
            period_title=period_title,
            financial_year=worksheet.financial_year,
            regime=worksheet.regime,
            employee_name=worksheet.employee_name,
            designation=worksheet.designation or "—",
            pan=worksheet.pan_number or "—",
            gross_income_rows=gross_rows,
            net_taxable_income=_money(worksheet.total_taxable_income, ws_country),
            tax_liability_rows=tax_rows,
            total_tax_payable=_money(worksheet.total_tax_payable, ws_country),
            monthly_tds=_money(monthly_tds_val, ws_country),
            tax_id_label=(ws_pack.tax_id_label if ws_pack else None) or "Tax ID",
        )

        clean_emp = worksheet.employee_name.replace(" ", "_")
        filename = f"Tax_Worksheet_{clean_emp}_{m_name}_{year}.pdf"
        return pdf_bytes, filename


# =========================================================================
# Spec 1B & 1C: Annual Earnings Service & Excel Export
# =========================================================================


class AnnualEarningsService:
    def __init__(self, db: Session):
        self.db = db
        self.employee_repo = EmployeeRepository(db)
        self.item_repo = PayrollItemRepository(db)
        self.company_repo = CompanyRepository(db)
        self.statutory_repo = StatutoryConfigRepository(db)

    def _resolve_target_employee(self, actor: User, employee_id: uuid.UUID | None) -> Employee:
        company_id = actor.company_id
        if employee_id is None:
            emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if emp is None:
                raise NotFoundError("Employee profile not found.")
            return emp

        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            emp_self = self.employee_repo.get_by_user_id(company_id, actor.id)
            if emp_self is None or emp_self.id != employee_id:
                raise ForbiddenError(
                    "Only HR admin and Owner can view another employee's annual earnings."
                )

        emp = self.employee_repo.get_by_id(employee_id, company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    def get_annual_earnings(
        self, actor: User, employee_id: uuid.UUID | None, financial_year: str
    ) -> AnnualEarningsResponse:
        name_of = company_name_formatter(self.db, actor.company_id)
        company_id = actor.company_id
        employee = self._resolve_target_employee(actor, employee_id)

        try:
            parts = financial_year.split("-")
            start_year = int(parts[0])
        except (ValueError, IndexError) as err:
            raise ValidationError(
                "financial_year must be in format YYYY-YYYY (e.g. 2026-2027)."
            ) from err

        month_defs = [
            (4, start_year, "Apr"),
            (5, start_year, "May"),
            (6, start_year, "Jun"),
            (7, start_year, "Jul"),
            (8, start_year, "Aug"),
            (9, start_year, "Sep"),
            (10, start_year, "Oct"),
            (11, start_year, "Nov"),
            (12, start_year, "Dec"),
            (1, start_year + 1, "Jan"),
            (2, start_year + 1, "Feb"),
            (3, start_year + 1, "Mar"),
        ]

        stmt = (
            select(PayrollItem, PayrollRun)
            .join(PayrollRun, PayrollItem.payroll_run_id == PayrollRun.id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee.id,
                PayrollRun.company_id == company_id,
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollItem.deleted_at.is_(None),
                PayrollRun.deleted_at.is_(None),
                or_(
                    and_(PayrollRun.year == start_year, PayrollRun.month >= 4),
                    and_(PayrollRun.year == start_year + 1, PayrollRun.month <= 3),
                ),
            )
            .order_by(PayrollRun.year.asc(), PayrollRun.month.asc())
        )
        released_rows = self.db.execute(stmt).all()
        released_by_month: dict[int, PayrollItem] = {run.month: item for item, run in released_rows}

        months_info: list[AnnualEarningsMonthInfo] = []
        for m, y, lbl in month_defs:
            item = released_by_month.get(m)
            has_p = item is not None
            net_val = f"{item.net_salary:.2f}" if item is not None else None
            months_info.append(
                AnnualEarningsMonthInfo(
                    month=m,
                    year=y,
                    label=f"{lbl} {y}",
                    has_payroll=has_p,
                    net_salary=net_val,
                )
            )

        # Build component maps across all 12 months
        earning_comps: dict[str, dict[str, Any]] = {}
        deduction_comps: dict[str, dict[str, Any]] = {}
        tax_comps: dict[str, dict[str, Any]] = {}
        statutory_comps: dict[str, dict[str, Any]] = {}
        reimbursement_vals: list[Decimal | None] = [None] * 12
        net_pay_vals: list[Decimal | None] = [None] * 12

        company = self.company_repo.get_by_id(company_id)
        statutory_codes = statutory_deduction_codes(company.country if company else None)

        for idx, (m, _y, _) in enumerate(month_defs):
            item = released_by_month.get(m)
            if item is None:
                continue

            net_pay_vals[idx] = item.net_salary
            reimbursement_vals[idx] = item.reimbursement_amount

            # Earnings
            for e in item.earnings_json or []:
                code = e.get("code", "EARNING")
                name = e.get("name", code)
                amt = Decimal(str(e.get("amount", "0.00")))
                if code not in earning_comps:
                    earning_comps[code] = {"name": name, "amounts": [None] * 12}
                earning_comps[code]["amounts"][idx] = amt

            # Deductions, Statutories, Taxes
            # WP35: the engine says which of its codes are statutory and which is income tax;
            # the report used to look for "EPF" and "ESI", which the engine never wrote, so
            # PF and ESI were filed under other deductions.
            for d in item.deductions_json or []:
                code = d.get("code", "DED")
                name = d.get("name", code)
                amt = Decimal(str(d.get("amount", "0.00")))
                if code == TAX_LINE_CODE:
                    if code not in tax_comps:
                        tax_comps[code] = {"name": name, "amounts": [None] * 12}
                    tax_comps[code]["amounts"][idx] = amt
                elif code in statutory_codes:
                    if code not in statutory_comps:
                        statutory_comps[code] = {"name": name, "amounts": [None] * 12}
                    statutory_comps[code]["amounts"][idx] = amt
                else:
                    if code not in deduction_comps:
                        deduction_comps[code] = {"name": name, "amounts": [None] * 12}
                    deduction_comps[code]["amounts"][idx] = amt

        result_rows: list[AnnualEarningsRowItem] = []

        # 1. Earnings
        for code, data in earning_comps.items():
            amts = data["amounts"]
            ytd = sum((a for a in amts if a is not None), Decimal("0.00"))
            result_rows.append(
                AnnualEarningsRowItem(
                    group="earnings",
                    code=code,
                    name=data["name"],
                    monthly_amounts=[f"{a:.2f}" if a is not None else None for a in amts],
                    total_ytd=f"{ytd:.2f}",
                )
            )

        # 2. Reimbursements
        reimb_ytd = sum((a for a in reimbursement_vals if a is not None), Decimal("0.00"))
        result_rows.append(
            AnnualEarningsRowItem(
                group="reimbursements",
                code="REIMB",
                name="Reimbursements",
                monthly_amounts=[f"{a:.2f}" if a is not None else None for a in reimbursement_vals],
                total_ytd=f"{reimb_ytd:.2f}",
            )
        )

        # 3. Statutories
        for code, data in statutory_comps.items():
            amts = data["amounts"]
            ytd = sum((a for a in amts if a is not None), Decimal("0.00"))
            result_rows.append(
                AnnualEarningsRowItem(
                    group="statutories",
                    code=code,
                    name=data["name"],
                    monthly_amounts=[f"{a:.2f}" if a is not None else None for a in amts],
                    total_ytd=f"{ytd:.2f}",
                )
            )

        # 4. Taxes
        for code, data in tax_comps.items():
            amts = data["amounts"]
            ytd = sum((a for a in amts if a is not None), Decimal("0.00"))
            result_rows.append(
                AnnualEarningsRowItem(
                    group="taxes",
                    code=code,
                    name=data["name"],
                    monthly_amounts=[f"{a:.2f}" if a is not None else None for a in amts],
                    total_ytd=f"{ytd:.2f}",
                )
            )

        # 5. Deductions
        for code, data in deduction_comps.items():
            amts = data["amounts"]
            ytd = sum((a for a in amts if a is not None), Decimal("0.00"))
            result_rows.append(
                AnnualEarningsRowItem(
                    group="deductions",
                    code=code,
                    name=data["name"],
                    monthly_amounts=[f"{a:.2f}" if a is not None else None for a in amts],
                    total_ytd=f"{ytd:.2f}",
                )
            )

        # 6. Net Pay
        net_ytd = sum((a for a in net_pay_vals if a is not None), Decimal("0.00"))
        result_rows.append(
            AnnualEarningsRowItem(
                group="net_pay",
                code="NET_PAY",
                name="Net Pay",
                monthly_amounts=[f"{a:.2f}" if a is not None else None for a in net_pay_vals],
                total_ytd=f"{net_ytd:.2f}",
            )
        )

        emp_full_name = name_of(employee)
        return AnnualEarningsResponse(
            financial_year=financial_year,
            employee_id=employee.id,
            employee_name=emp_full_name,
            employee_code=employee.employee_code,
            months=months_info,
            rows=result_rows,
        )

    def export_annual_earnings_xlsx(
        self, actor: User, employee_id: uuid.UUID | None, financial_year: str
    ) -> tuple[bytes, str]:
        response = self.get_annual_earnings(actor, employee_id, financial_year)
        company = self.company_repo.get_by_id(actor.company_id)
        company_name = company.name if company else "Company"
        sym = currency_symbol(company.country if company else None)

        month_labels = [m.label for m in response.months]
        export_rows = []
        for r in response.rows:
            group_label = {
                "earnings": "Earnings",
                "reimbursements": "Reimbursements",
                "statutories": "Statutory Deductions",
                "taxes": "Taxes",
                "deductions": "Other Deductions",
                "net_pay": "Net Pay",
            }.get(r.group, r.group.capitalize())
            export_rows.append(
                {
                    "group": group_label,
                    "name": r.name,
                    "values": [f"{sym}{v}" if v is not None else "" for v in r.monthly_amounts],
                    "total": f"{sym}{r.total_ytd}",
                }
            )

        xlsx_bytes = generate_annual_earnings_xlsx(
            company_name=company_name,
            employee_name=response.employee_name,
            employee_code=response.employee_code,
            financial_year=financial_year,
            months=month_labels,
            rows=export_rows,
        )
        safe_name = "".join(
            c for c in response.employee_name if c.isalnum() or c in (" ", "_", "-")
        ).strip()
        filename = f"Annual_Earnings_{safe_name}_{financial_year}.xlsx"
        return xlsx_bytes, filename


# =========================================================================
# Spec 1D: Salary Certificate Service
# =========================================================================


class SalaryCertificateService:
    def __init__(self, db: Session):
        self.db = db
        self.employee_repo = EmployeeRepository(db)
        self.salary_repo = EmployeeSalaryRepository(db)
        self.structure_repo = SalaryStructureRepository(db)
        self.company_repo = CompanyRepository(db)
        self.company_settings_repo = CompanySettingsRepository(db)
        self.section_repo = EmployeeSectionRepository(db)
        self.user_repo = UserRepository(db)

    def _resolve_target_employee(self, actor: User, employee_id: uuid.UUID | None) -> Employee:
        company_id = actor.company_id
        if employee_id is None:
            emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if emp is None:
                raise NotFoundError("Employee profile not found.")
            return emp

        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            emp_self = self.employee_repo.get_by_user_id(company_id, actor.id)
            if emp_self is None or emp_self.id != employee_id:
                raise ForbiddenError(
                    "Only HR admin and Owner can view another employee's salary certificate."
                )

        emp = self.employee_repo.get_by_id(employee_id, company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    def get_certificate(
        self, actor: User, employee_id: uuid.UUID | None = None
    ) -> SalaryCertificateResponse:
        name_of = company_name_formatter(self.db, actor.company_id)
        company_id = actor.company_id
        employee = self._resolve_target_employee(actor, employee_id)

        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")

        # Address resolution
        company_addr_parts = [
            company.address,
            company.city,
            company.state,
            company.pincode,
            company.country,
        ]
        registered_address = ", ".join(p for p in company_addr_parts if p)

        # Residential address of employee
        addr_record = self.section_repo.find_address_by_kind(employee.id, company_id, "current")
        if addr_record is None:
            addr_record = self.section_repo.find_address_by_kind(
                employee.id, company_id, "permanent"
            )
        res_addr = None
        if addr_record is not None:
            res_parts = [
                addr_record.line1,
                addr_record.line2,
                addr_record.city,
                addr_record.state,
                addr_record.postal_code,
                addr_record.country,
            ]
            res_addr = ", ".join(p for p in res_parts if p)

        # Salary & Structure
        from app.core.timezone import company_today

        salary = self.salary_repo.get_in_force(
            employee.id, company_id, company_today(self.db, company_id)
        )
        if salary is None:
            salary = self.salary_repo.get_latest(employee.id, company_id)
        if salary is None:
            raise NotFoundError("No salary structure on file for employee.")

        structure = self.structure_repo.get_by_id_including_deleted(salary.structure_id, company_id)
        if structure is None:
            raise NotFoundError("Salary structure not found.")

        earning_amounts, _, monthly_gross = resolve_monthly_earning_breakdown(
            structure.components, salary.ctc
        )

        components: list[SalaryCertificateComponent] = []
        monthly_total = Decimal("0.00")
        annual_total = Decimal("0.00")
        annual_earnings, _, _ = resolve_earning_breakdown(structure.components, salary.ctc)
        annual_map = {ea.code: ea.amount or Decimal("0.00") for ea in annual_earnings}

        for ea in earning_amounts:
            m_amt = ea.amount or Decimal("0.00")
            a_amt = annual_map.get(ea.code, Decimal("0.00"))
            monthly_total += m_amt
            annual_total += a_amt
            components.append(
                SalaryCertificateComponent(
                    code=ea.code,
                    name=ea.name,
                    type="earning",
                    monthly_amount=f"{m_amt:.2f}",
                    annual_amount=f"{a_amt:.2f}",
                )
            )

        # Signatory resolution: issuing HR user if requested by HR, else company owner
        if actor.role == UserRole.hr_admin:
            hr_emp = self.employee_repo.get_by_user_id(company_id, actor.id)
            if hr_emp is not None:
                signatory_name = name_of(hr_emp)
                signatory_title = hr_emp.position or "Human Resources Manager"
            else:
                signatory_name = actor.username or "HR Administrator"
                signatory_title = "Human Resources Manager"
        else:
            owners = self.user_repo.list_active_owners(company_id)
            if owners:
                owner = owners[0]
                owner_emp = self.employee_repo.get_by_user_id(company_id, owner.id)
                if owner_emp is not None:
                    signatory_name = name_of(owner_emp)
                else:
                    signatory_name = owner.username or "Company Owner"
            else:
                signatory_name = "Authorized Signatory"
            signatory_title = "CEO / Director"

        emp_full_name = name_of(employee)
        fmt_date = company_date_formatter(self.db, company_id)
        doj_str = fmt_date(employee.hire_date)
        today_str = fmt_date(company_today(self.db, company_id, now=utcnow()))

        return SalaryCertificateResponse(
            company_name=company.name,
            company_registered_address=registered_address,
            company_logo_url=company.logo_url,
            employee_id=employee.id,
            employee_code=employee.employee_code,
            employee_name=emp_full_name,
            designation=employee.position,
            date_of_joining=doj_str,
            residential_address=res_addr,
            annual_ctc=f"{salary.ctc:.2f}",
            monthly_gross=f"{monthly_total:.2f}",
            components=components,
            signatory_name=signatory_name,
            signatory_title=signatory_title,
            issued_date=today_str,
        )

    def export_certificate_pdf(
        self, actor: User, employee_id: uuid.UUID | None
    ) -> tuple[bytes, str]:
        """The salary certificate in the company's salary certificate template. An
        employee downloads their own only when the company allows it (their salary
        break-up itself stays visible to them on the payslips page)."""
        if employee_id is None:
            PayrollLetterService(self.db).require_portal_document(
                actor.company_id, "salary_certificate"
            )
        cert = self.get_certificate(actor, employee_id)
        company = self.company_repo.get_by_id(actor.company_id)
        country = company.country if company else None
        currency = company.currency if company else None

        def money(value: str) -> str:
            return format_money(Decimal(value), country, currency)

        values = {
            "salary.annual_ctc": money(cert.annual_ctc),
            "salary.monthly_gross": money(cert.monthly_gross),
        }
        rows = [(c.name, money(c.monthly_amount), money(c.annual_amount)) for c in cert.components]
        total = (
            "Total",
            money(cert.monthly_gross),
            money(
                str(
                    sum(
                        (Decimal(c.annual_amount) for c in cert.components),
                        Decimal("0.00"),
                    )
                )
            ),
        )
        employee = self._resolve_target_employee(actor, employee_id)
        pdf_bytes = PayrollLetterService(self.db).render_breakup_letter(
            actor.company_id,
            "salary_certificate",
            employee,
            values,
            rows,
            total,
            cert.signatory_name,
            cert.signatory_title,
        )
        clean_emp = cert.employee_name.replace(" ", "_")
        return pdf_bytes, f"Salary_Certificate_{clean_emp}.pdf"


# --- One-off pay lines (phase 8, package 8.3) ---


class PayrollAdjustmentService:
    """HR adds one-off earnings (bonus, arrears, other) and deductions (recovery, other)
    for an employee's pay in a month; the month's next run takes them in."""

    def __init__(self, db: Session):
        from app.modules.payroll.repository import PayrollAdjustmentRepository

        self.db = db
        self.repo = PayrollAdjustmentRepository(db)
        self.runs = PayrollRunRepository(db)
        self.employees = EmployeeRepository(db)
        self.audit = AuditService(db)

    def list_month(
        self, company_id: uuid.UUID, year: int, month: int, employee_id: uuid.UUID | None
    ) -> list[Any]:
        return self.repo.list_month(company_id, date(year, month, 1), employee_id)

    def create(self, actor: User, data: Any) -> Any:
        from app.modules.payroll.models import PayrollAdjustment

        if self.employees.get_by_id_any_status(data.employee_id, actor.company_id) is None:
            raise NotFoundError("Employee not found.")
        regular = self.runs.get_regular_run(actor.company_id, data.month, data.year)
        if regular is not None and regular.status in (
            PayrollRunStatus.approved,
            PayrollRunStatus.paid,
        ):
            raise ConflictError(
                "The regular payroll for that month is already approved; add it to a later month."
            )
        row = PayrollAdjustment(
            company_id=actor.company_id,
            employee_id=data.employee_id,
            month=date(data.year, data.month, 1),
            kind=data.kind,
            category=data.category,
            label=data.label,
            amount=data.amount,
            taxable=data.taxable if data.kind == "earning" else False,
            status="pending",
            created_by=actor.id,
        )
        self.repo.add(row)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="PAYROLL_ADJUSTMENT_ADDED",
            entity_type="payroll_adjustment",
            entity_id=row.id,
            details={"kind": row.kind, "category": row.category, "month": row.month},
        )
        self.db.commit()
        return row

    def work_out(self, actor: User, year: int, month: int) -> list[Any]:
        """8.7 / 8.8: make the month's automatic lines now, so HR can check them."""
        PayrollRunService(self.db).work_out_auto_lines(actor.company_id, year, month, write=True)
        self.db.commit()
        return [
            r
            for r in self.repo.list_month(actor.company_id, date(year, month, 1))
            if r.auto_source is not None
        ]

    def overwrite_amount(self, actor: User, adjustment_id: uuid.UUID, amount: Decimal) -> Any:
        row = self.repo.get(actor.company_id, adjustment_id)
        if row is None:
            raise NotFoundError("Adjustment not found.")
        if row.status != "pending":
            raise ConflictError("Only a pending line can be changed.")
        before = row.amount
        row.amount = amount
        row.amount_overridden = True
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="PAYROLL_ADJUSTMENT_OVERWRITTEN",
            entity_type="payroll_adjustment",
            entity_id=row.id,
            details={"category": row.category, "from": before, "to": amount},
        )
        self.db.commit()
        return row

    def delete(self, actor: User, adjustment_id: uuid.UUID) -> None:
        row = self.repo.get(actor.company_id, adjustment_id)
        if row is None:
            raise NotFoundError("Adjustment not found.")
        if row.status != "pending" or row.leave_balance_id is not None:
            raise ConflictError("Only a pending line you added can be removed.")
        if row.auto_source is not None:
            # 8.7 / 8.8: a line the system worked out is dismissed, never made again.
            row.status = "dismissed"
        else:
            self.repo.delete(row)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="PAYROLL_ADJUSTMENT_REMOVED",
            entity_type="payroll_adjustment",
            entity_id=row.id,
            details={"kind": row.kind, "category": row.category},
        )
        self.db.commit()


# --- Salary holds (phase 8, package 8.4) ---


class PayrollHoldService:
    """Hold one employee's salary for a month: before the run (the item is made on hold)
    or after approval (until it is paid). A held item is left out of the payment file
    and cannot be marked paid; releasing the hold puts it back."""

    def __init__(self, db: Session):
        from app.modules.payroll.repository import PayrollHoldRepository

        self.db = db
        self.repo = PayrollHoldRepository(db)
        self.runs = PayrollRunService(db)
        self.employees = EmployeeRepository(db)
        self.audit = AuditService(db)

    def list_month(self, company_id: uuid.UUID, year: int, month: int) -> list[Any]:
        return self.repo.list_month(company_id, date(year, month, 1))

    def _refresh_payment_lines(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, items: list[tuple]
    ) -> None:
        for item, run in items:
            if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
                continue
            line = self.runs.payment_repo.for_employee(run.id, employee_id)
            if line is not None and line.account_number_enc is not None:
                # Package 9 F5: a written line keeps the bank details it was written with;
                # a hold only switches it out of the file and a release back in. A later
                # bank change never reaches an approved run.
                if item.on_hold:
                    line.excluded_reason = PAYMENT_EXCLUDED_ON_HOLD
                elif line.excluded_reason == PAYMENT_EXCLUDED_ON_HOLD:
                    line.excluded_reason = None
                continue
            # No bank details were ever written for this line (left out at approval):
            # build it now, from the account as it is at this moment.
            if line is not None:
                self.runs.payment_repo.delete(line)
            codes = self.runs.payment_repo.employee_codes(company_id, [employee_id])
            banks = self.runs.bank_repo.active_by_employee(company_id, [employee_id])
            self.runs._payment_line(run, company_id, item, codes, banks)

    def create(
        self, actor: User, employee_id: uuid.UUID, year: int, month: int, reason: str
    ) -> Any:
        from app.modules.payroll.models import PayrollHold

        company_id = actor.company_id
        if self.employees.get_by_id_any_status(employee_id, company_id) is None:
            raise NotFoundError("Employee not found.")
        start = date(year, month, 1)
        existing = self.repo.find(company_id, employee_id, start)
        if existing is not None:
            raise ConflictError("This salary already has a hold for that month.")
        items = self.repo.items_for(company_id, employee_id, year, month)
        if any(item.payment_status == "paid" for item, _ in items):
            raise ConflictError("That month's salary is already paid; it cannot be held.")
        row = PayrollHold(
            company_id=company_id,
            employee_id=employee_id,
            month=start,
            reason=reason,
            created_by=actor.id,
        )
        self.repo.add(row)
        for item, _ in items:
            item.on_hold = True
        self._refresh_payment_lines(company_id, employee_id, items)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SALARY_HELD",
            entity_type="payroll_hold",
            entity_id=row.id,
            details={"employee_id": str(employee_id), "month": start},
        )
        self.db.commit()
        return row

    def release(self, actor: User, hold_id: uuid.UUID) -> Any:
        company_id = actor.company_id
        row = self.repo.get(company_id, hold_id)
        if row is None:
            raise NotFoundError("Hold not found.")
        if row.released_at is not None:
            raise ConflictError("This hold is already released.")
        row.released_at = utcnow()
        row.released_by = actor.id
        items = self.repo.items_for(company_id, row.employee_id, row.month.year, row.month.month)
        for item, _ in items:
            item.on_hold = False
        self._refresh_payment_lines(company_id, row.employee_id, items)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="SALARY_HOLD_RELEASED",
            entity_type="payroll_hold",
            entity_id=row.id,
            details={"employee_id": str(row.employee_id), "month": row.month},
        )
        self.db.commit()
        return row


# --- Per-employee statutory overrides (phase 8, package 8.5) ---


class StatutoryOverrideService:
    def __init__(self, db: Session):
        from app.modules.payroll.repository import StatutoryOverrideRepository

        self.db = db
        self.repo = StatutoryOverrideRepository(db)
        self.employees = EmployeeRepository(db)
        self.audit = AuditService(db)

    def list_all(self, company_id: uuid.UUID) -> list[Any]:
        return self.repo.list_all(company_id)

    def put(self, actor: User, employee_id: uuid.UUID, data: Any) -> Any:
        from app.modules.payroll.models import EmployeeStatutoryOverride

        if self.employees.get_by_id_any_status(employee_id, actor.company_id) is None:
            raise NotFoundError("Employee not found.")
        row = self.repo.for_employee(actor.company_id, employee_id)
        if row is None:
            row = EmployeeStatutoryOverride(company_id=actor.company_id, employee_id=employee_id)
            self.repo.add(row)
        for field in ("pf_enabled", "esi_enabled", "pt_enabled", "tax_regime", "note"):
            setattr(row, field, getattr(data, field))
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="STATUTORY_OVERRIDE_SET",
            entity_type="employee",
            entity_id=employee_id,
            details={
                "pf_enabled": data.pf_enabled,
                "esi_enabled": data.esi_enabled,
                "pt_enabled": data.pt_enabled,
                "tax_regime": data.tax_regime,
            },
        )
        self.db.commit()
        return row

    def clear(self, actor: User, employee_id: uuid.UUID) -> None:
        row = self.repo.for_employee(actor.company_id, employee_id)
        if row is None:
            raise NotFoundError("No override for this employee.")
        self.repo.delete(row)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="STATUTORY_OVERRIDE_CLEARED",
            entity_type="employee",
            entity_id=employee_id,
            details={},
        )
        self.db.commit()


# --- Overtime policies (phase 8, package 8.8; ws_phase8_answers.md 2) ---

#: When a company has no overtime policy at all: twice the ordinary rate (Factories Act
#: 1948 s.59) on basic + DA (the Code on Wages "ordinary rate"), for hourly staff only.
#: UNVERIFIED like every statutory figure here: confirm against the bare Act before it
#: computes real pay.
DEFAULT_OVERTIME_MULTIPLIER = Decimal("2.0")
DEFAULT_OVERTIME_WAGE_BASE = "basic_da"


class OvertimePolicyService:
    def __init__(self, db: Session):
        from app.modules.payroll.repository import OvertimePolicyRepository

        self.db = db
        self.repo = OvertimePolicyRepository(db)
        self.audit = AuditService(db)
        self._members: dict[uuid.UUID, set[uuid.UUID]] = {}
        self._policies: dict[uuid.UUID, list[Any]] = {}

    def list_policies(self, company_id: uuid.UUID) -> list[Any]:
        return self.repo.list_policies(company_id)

    def policy_for(self, company_id: uuid.UUID, emp: Employee) -> Any | None:
        """The active policy with the lowest priority whose group the employee is in, else
        the company default, else (only when the company has no policy at all) the built-in
        default for hourly staff."""
        from types import SimpleNamespace

        from app.modules.hr.service import GroupService

        if company_id not in self._policies:
            self._policies[company_id] = self.repo.list_policies(company_id)
        policies = self._policies[company_id]
        if not policies:
            if emp.employment_type in (EmploymentType.contract, EmploymentType.freelancer):
                return SimpleNamespace(
                    name="Built-in default (unverified)",
                    multiplier=DEFAULT_OVERTIME_MULTIPLIER,
                    wage_base=DEFAULT_OVERTIME_WAGE_BASE,
                )
            return None
        default = None
        for policy in policies:
            if not policy.is_active:
                continue
            if policy.group_id is None:
                default = policy
                continue
            if policy.group_id not in self._members:
                self._members[policy.group_id] = GroupService(self.db).member_ids(
                    company_id, policy.group_id
                )
            if emp.id in self._members[policy.group_id]:
                return policy
        return default

    def _check(self, company_id: uuid.UUID, data: Any, exclude: uuid.UUID | None) -> None:
        from app.modules.hr.repository import GroupRepository

        for other in self.repo.list_policies(company_id):
            if other.id == exclude:
                continue
            if other.name.lower() == data.name.lower():
                raise ConflictError("An overtime policy with this name already exists.")
            if data.group_id is None and other.group_id is None:
                raise ConflictError("There is already a company default overtime policy.")
        if (
            data.group_id is not None
            and GroupRepository(self.db).get(company_id, data.group_id) is None
        ):
            raise ValidationError("No such group.", details={"field": "group_id"})

    def create(self, actor: User, data: Any) -> Any:
        from app.modules.payroll.models import OvertimePolicy

        self._check(actor.company_id, data, None)
        row = OvertimePolicy(company_id=actor.company_id, **data.model_dump())
        self.repo.add(row)
        self._audit(actor, "OVERTIME_POLICY_CREATED", row)
        self.db.commit()
        return row

    def update(self, actor: User, policy_id: uuid.UUID, data: Any) -> Any:
        row = self.repo.get(actor.company_id, policy_id)
        if row is None:
            raise NotFoundError("Overtime policy not found.")
        self._check(actor.company_id, data, row.id)
        for field, value in data.model_dump().items():
            setattr(row, field, value)
        self._audit(actor, "OVERTIME_POLICY_UPDATED", row)
        self.db.commit()
        return row

    def delete(self, actor: User, policy_id: uuid.UUID) -> None:
        row = self.repo.get(actor.company_id, policy_id)
        if row is None:
            raise NotFoundError("Overtime policy not found.")
        row.deleted_at = utcnow()
        self._audit(actor, "OVERTIME_POLICY_DELETED", row)
        self.db.commit()

    def _audit(self, actor: User, action: str, row: Any) -> None:
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action=action,
            entity_type="overtime_policy",
            entity_id=row.id,
            details={"name": row.name, "multiplier": row.multiplier, "wage_base": row.wage_base},
        )


# --- Raises (phase 9, package 9.1) ---


class RaiseService:
    """A raise goes through the approval engine (form ``salary_revision``) and, once
    approved, becomes a salary revision through ``EmployeeSalaryService.assign_salary``:
    same structure, the proposed CTC, from ``effective_from``. Existing money is never
    changed: a start in a month an approved or paid run already covers is refused when
    proposed, and again when approved (by assign_salary itself)."""

    def __init__(self, db: Session):
        from app.modules.payroll.repository import RaiseRepository

        self.db = db
        self.repo = RaiseRepository(db)
        self.salaries = EmployeeSalaryRepository(db)
        self.structures = SalaryStructureRepository(db)
        self.employees = EmployeeRepository(db)
        self.items = PayrollItemRepository(db)
        self.audit = AuditService(db)

    # -- who sees what ----------------------------------------------------------

    def _sees_amounts(self, user: User) -> bool:
        from app.core.permissions import has_permission
        from app.modules.identity.models import PermissionLevel, PermissionScope

        return has_permission(
            self.db,
            company_id=user.company_id,
            role=user.role,
            key="payroll.salary",
            required=PermissionLevel.view,
            scope=PermissionScope.company,
        )

    def _team_ids(self, user: User) -> list[uuid.UUID] | None:
        """None = the whole company (HR level); else the caller's direct reports."""
        if user.role in HR_LEVEL_ROLES:
            return None
        me = self.employees.get_by_user_id(user.company_id, user.id)
        if me is None:
            return []
        return self.repo.direct_report_ids(user.company_id, me.id)

    def _employee_in_reach(self, user: User, employee_id: uuid.UUID) -> Employee:
        employee = self.employees.get_by_id_any_status(employee_id, user.company_id)
        team = self._team_ids(user)
        if employee is None or (team is not None and employee.id not in team):
            raise NotFoundError("Employee not found.")
        return employee

    def _out(
        self,
        row: SalaryRevisionProposal,
        user: User,
        name_of: Callable[[Employee], str] | None = None,
    ) -> RaiseProposalOut:
        """``name_of``: the company's name formatter, passed in by the list so it is read
        once per request."""
        if name_of is None:
            name_of = company_name_formatter(self.db, row.company_id)
        employee = self.employees.get_by_id_any_status(row.employee_id, row.company_id)
        amounts = self._sees_amounts(user)
        return RaiseProposalOut(
            id=row.id,
            employee_id=row.employee_id,
            employee_name=name_of(employee) if employee else "",
            employee_code=employee.employee_code if employee else "",
            summary_id=row.summary_id,
            increment_percent=row.increment_percent,
            current_ctc=row.current_ctc if amounts else None,
            proposed_ctc=row.proposed_ctc if amounts else None,
            effective_from=row.effective_from,
            reason=row.reason,
            status=row.status,
            proposed_by=row.proposed_by,
            created_at=row.created_at,
            decided_at=row.decided_at,
            salary_id=row.salary_id,
        )

    # -- the amounts ------------------------------------------------------------

    def _round_to(self, company_id: uuid.UUID) -> Decimal:
        from app.modules.identity.service import SettingsService

        return Decimal(str(SettingsService(self.db).value(company_id, "payroll.raise_round_to")))

    def _amounts(
        self, company_id: uuid.UUID, current: Decimal, percent: Decimal | None, ctc: Decimal | None
    ) -> tuple[Decimal, Decimal]:
        cent = Decimal("0.01")
        if ctc is None:
            assert percent is not None
            step = self._round_to(company_id)
            raw = current * (Decimal(100) + percent) / Decimal(100)
            ctc = ((raw / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step).quantize(
                cent, rounding=ROUND_HALF_UP
            )
        else:
            ctc = ctc.quantize(cent, rounding=ROUND_HALF_UP)
        if ctc <= current:
            raise ValidationError("A raise must give a CTC above the current one.")
        percent = ((ctc - current) * Decimal(100) / current).quantize(cent, rounding=ROUND_HALF_UP)
        return ctc, percent

    # -- proposing --------------------------------------------------------------

    def propose(self, user: User, data: RaiseProposalCreate) -> RaiseProposalOut:
        from app.modules.platform.service import ApprovalEngine

        company_id = user.company_id
        employee = self._employee_in_reach(user, data.employee_id)
        if data.proposed_ctc is not None and not self._sees_amounts(user):
            # Someone who may not see salaries proposes in percent only: answers to CTC
            # guesses ("must be above the current one") would reveal the salary.
            raise ForbiddenError("Propose this raise in percent; you cannot see salaries.")
        if not employee.is_active:
            raise ConflictError("This employee is not active.")
        if self.repo.pending_for(company_id, employee.id) is not None:
            raise ConflictError("This employee already has a raise waiting for approval.")

        percent = data.increment_percent
        if data.summary_id is not None:
            summary = self.repo.summary(company_id, data.summary_id)
            if summary is None or summary.employee_id != employee.id:
                raise NotFoundError("Appraisal summary not found.")
            if percent is None and data.proposed_ctc is None:
                if (
                    not summary.salary_revision_recommended
                    or not summary.recommended_increment_percent
                ):
                    raise ValidationError(
                        "This appraisal recommends no raise; give a percent or a new CTC."
                    )
                percent = Decimal(summary.recommended_increment_percent)

        base = self.salaries.get_open_ended(employee.id, company_id)
        if base is None:
            raise ConflictError("This employee has no salary to raise. Assign one first.")
        if data.effective_from <= base.effective_from:
            raise ValidationError(
                f"A raise must start after the current salary's start ({base.effective_from})."
            )
        ctc, percent = self._amounts(company_id, base.ctc, percent, data.proposed_ctc)
        structure = self.structures.get_by_id(base.structure_id, company_id)
        if structure is None:
            raise ConflictError("The current salary structure no longer exists.")
        check_ctc_covers_earnings(
            [c for c in structure.components if c.type == SalaryComponentType.earning], ctc
        )

        row = SalaryRevisionProposal(
            company_id=company_id,
            employee_id=employee.id,
            base_salary_id=base.id,
            summary_id=data.summary_id,
            current_ctc=base.ctc,
            increment_percent=percent,
            proposed_ctc=ctc,
            effective_from=data.effective_from,
            reason=data.reason,
            status="pending",
            proposed_by=user.id,
        )
        self.repo.add(row)
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="RAISE_PROPOSED",
            entity_type="salary_revision_proposal",
            entity_id=row.id,
            details={
                "employee_id": str(employee.id),
                "increment_percent": str(percent),
                "effective_from": data.effective_from.isoformat(),
            },
        )
        ApprovalEngine(self.db).start(company_id, "salary_revision", row.id, employee)
        self.db.commit()
        return self._out(row, user)

    # -- reading ----------------------------------------------------------------

    def list(self, user: User, status: str | None) -> list[RaiseProposalOut]:
        rows = self.repo.list_proposals(
            user.company_id, employee_ids=self._team_ids(user), status=status
        )
        name_of = company_name_formatter(self.db, user.company_id)
        return [self._out(r, user, name_of) for r in rows]

    def get(self, user: User, proposal_id: uuid.UUID) -> RaiseProposalOut:
        row = self.repo.get(user.company_id, proposal_id)
        if row is None:
            raise NotFoundError("Raise proposal not found.")
        self._employee_in_reach(user, row.employee_id)
        return self._out(row, user)

    def summary_text(self, row: SalaryRevisionProposal) -> str:
        """For the approval inbox: never an amount, since an approver may not see salaries."""
        return f"Raise of {row.increment_percent}% from {row.effective_from.isoformat()}"

    # -- cancelling -------------------------------------------------------------

    def cancel(self, user: User, proposal_id: uuid.UUID) -> RaiseProposalOut:
        from app.modules.platform.repository import ApprovalRepository
        from app.modules.platform.service import ApprovalEngine

        row = self.repo.get(user.company_id, proposal_id, lock=True)
        if row is None:
            raise NotFoundError("Raise proposal not found.")
        self._employee_in_reach(user, row.employee_id)
        if row.proposed_by != user.id and user.role not in HR_LEVEL_ROLES:
            raise ForbiddenError("Only whoever proposed this raise, or HR, can cancel it.")
        if row.status != "pending":
            raise ConflictError(f"This raise is already {row.status}.")
        request = ApprovalRepository(self.db).get_for_entity(
            user.company_id, "salary_revision", row.id, lock=True
        )
        if request is not None:
            ApprovalEngine(self.db).cancel(request, user.id)
        row.status = "cancelled"
        row.decided_at = utcnow()
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="RAISE_CANCELLED",
            entity_type="salary_revision_proposal",
            entity_id=row.id,
            details={"employee_id": str(row.employee_id)},
        )
        self.db.commit()
        return self._out(row, user)

    # -- the approval engine's result -------------------------------------------

    def check_decider(self, user: User, proposal_id: uuid.UUID) -> None:
        """Whoever proposed a raise does not also approve it (the owner excepted)."""
        row = self.repo.get(user.company_id, proposal_id)
        if row is not None and row.proposed_by == user.id and user.role != UserRole.owner:
            raise ForbiddenError("You proposed this raise; someone else decides it.")

    def finish(
        self, company_id: uuid.UUID, proposal_id: uuid.UUID, approved: bool, actor: User
    ) -> None:
        """Called by the approval inbox once the request is settled. Approved: the salary
        revision is written now (the caller's commit is part of assign_salary's)."""
        row = self.repo.get(company_id, proposal_id, lock=True)
        if row is None or row.status != "pending":
            return
        row.decided_at = utcnow()
        if not approved:
            row.status = "rejected"
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="RAISE_REJECTED",
                entity_type="salary_revision_proposal",
                entity_id=row.id,
                details={"employee_id": str(row.employee_id)},
            )
            return
        base = self.salaries.get_open_ended(row.employee_id, company_id)
        if base is None or base.id != row.base_salary_id:
            raise ConflictError(
                "The employee's salary changed after this raise was proposed. "
                "Reject it and propose again from the current salary."
            )
        # 10.2 (Neha, 12 Dec): a raise may start in a month already paid. Paid payslips
        # never change: the new salary starts on the first month not yet paid, and the
        # difference for the paid months becomes arrears lines on that month's run.
        released = self.items.released_items_from(
            row.employee_id, company_id, row.effective_from.year, row.effective_from.month
        )
        apply_from = row.effective_from
        if released:
            last_year, last_month = released[-1][0], released[-1][1]
            nxt = last_year * 12 + last_month  # the month after, as an index
            apply_from = date(nxt // 12, nxt % 12 + 1, 1)
            self._raise_arrears(row, released, apply_from)
        row.status = "approved"
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="RAISE_APPROVED",
            entity_type="salary_revision_proposal",
            entity_id=row.id,
            details={
                "employee_id": str(row.employee_id),
                "increment_percent": str(row.increment_percent),
                "applied_from": apply_from.isoformat(),
                "arrears_months": len(released),
            },
        )
        salary, *_ = EmployeeSalaryService(self.db).assign_salary(
            company_id,
            row.employee_id,
            SalaryAssignRequest(
                structure_id=base.structure_id,
                ctc=row.proposed_ctc,
                hourly_rate=base.hourly_rate,
                effective_from=apply_from,
                revision_reason=f"Raise {row.increment_percent}%: {row.reason}",
            ),
            actor,
        )
        row.salary_id = salary.id

    def _raise_arrears(
        self,
        row: SalaryRevisionProposal,
        released: "Sequence[tuple[int, int, Any]]",
        target: date,
    ) -> None:
        """One pending arrears line per paid month, on `target`'s run: the salary paid that
        month (one-off lines left out, so loss of pay is already counted) times the raise,
        for the part of the month the raise covers. HR may overwrite or remove each line in
        the run checks, like the other automatic lines (8.7)."""
        from app.modules.payroll.models import PayrollAdjustment
        from app.modules.payroll.repository import PayrollAdjustmentRepository

        adjustments = PayrollAdjustmentRepository(self.db)
        rate = row.increment_percent / Decimal(100)
        for year, month, item in released:
            m_start = date(year, month, 1)
            days_in_month = monthrange(year, month)[1]
            covered_from = max(row.effective_from, m_start)
            covered = Decimal(days_in_month - covered_from.day + 1) / Decimal(days_in_month)
            salary_paid = sum(
                (
                    Decimal(str(e["amount"]))
                    for e in (item.earnings_json or [])
                    if not str(e["code"]).startswith("ADJ_") and e["code"] != "PROJECT_HOURS"
                ),
                _ZERO,
            )
            amount = (salary_paid * rate * covered).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if amount <= 0:
                continue
            adjustments.add(
                PayrollAdjustment(
                    company_id=row.company_id,
                    employee_id=row.employee_id,
                    month=target,
                    kind="earning",
                    category="arrears",
                    label=f"Raise arrears {month:02d}/{year}: {row.increment_percent}%",
                    amount=amount,
                    taxable=True,
                    status="pending",
                    auto_source="raise_arrears",
                    source_item_id=item.id,
                )
            )


# --- Payslip and payroll letter templates ----------------------------------------------

_MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _company_letterhead(company: Any) -> tuple[str, list[str]]:
    """The company's name and its address as printed lines (no country code noise)."""
    if company is None:
        return "Company", []
    city_line = " ".join(p for p in (company.city, company.state, company.pincode) if p)
    lines = [line for line in (company.address, city_line) if line]
    return company.name, lines


def _company_logo(company: Any) -> bytes | None:
    """The company logo's bytes when it is stored as an image (Settings, Company profile).
    A logo given as a web address is never fetched: it is left off the PDF."""
    from app.modules.payroll.document_render import decode_image

    return decode_image(getattr(company, "logo_url", None)) if company is not None else None


def _sum_lines(rows: list[dict] | None) -> Decimal:
    return sum((Decimal(str(r.get("amount") or "0")) for r in rows or []), Decimal("0.00"))


def _line_key(row: dict) -> str:
    return str(row.get("code") or row.get("name") or "")


def _option_json(value: Any) -> Any:
    """A setting's canonical value as a template option (JSON): a Decimal becomes its
    text, so the stored options and the frozen record keep the exact figure."""
    return str(value) if isinstance(value, Decimal) else value


def _checked_payslip_options(changes: Mapping[str, Any]) -> dict[str, Any]:
    """Package 19 (S56): a payslip option is a catalogue setting, so a template's value
    for it is checked by that setting (type, range, pattern) and stored in its canonical
    form. ``block_order`` may name only real blocks."""
    from app.core.document_layouts import PAYSLIP_BLOCKS
    from app.core.settings_catalogue import (
        PAYSLIP_TEMPLATE_PREFIX,
        SETTINGS,
        InvalidSettingValue,
        parse_value,
    )

    out: dict[str, Any] = {}
    for key, value in changes.items():
        setting = SETTINGS.get(PAYSLIP_TEMPLATE_PREFIX + key)
        if setting is None:
            out[key] = value
            continue
        try:
            parsed = parse_value(setting, str(value) if isinstance(value, Decimal) else value)
        except InvalidSettingValue as exc:
            raise ValidationError(str(exc), details={"fields": [key]}) from exc
        if key == "block_order":
            unknown = sorted(
                {n.strip() for n in parsed.split(",") if n.strip()} - set(PAYSLIP_BLOCKS)
            )
            if unknown:
                raise ValidationError(
                    "These are not payslip blocks: " + ", ".join(unknown) + ".",
                    details={"fields": [key]},
                )
        out[key] = _option_json(parsed)
    return out


class DocumentTemplateService:
    """The Payslip and letter templates screen: each document kind's layouts, the
    company's options for each, which layout is the default, and a preview that draws the
    real PDF from unsaved options so what HR sees is exactly what employees download."""

    def __init__(self, db: Session):
        from app.modules.payroll.repository import DocumentTemplateRepository

        self.db = db
        self.repo = DocumentTemplateRepository(db)
        self.company_repo = CompanyRepository(db)
        self.audit = AuditService(db)

    # -- catalogue lookups ------------------------------------------------------------

    @staticmethod
    def _kind(kind: str) -> Any:
        from app.core.document_layouts import DOCUMENT_KINDS

        spec = DOCUMENT_KINDS.get(kind)
        if spec is None:
            raise NotFoundError("Document template not found.")
        return spec

    def _spec(self, kind: str, layout: str) -> Any:
        from app.core.document_layouts import layout_keys

        spec = self._kind(kind)
        if layout not in layout_keys(spec):
            raise NotFoundError("Document template not found.")
        return spec

    # -- the company's starting point ----------------------------------------------------

    def base_options(self, company_id: uuid.UUID, spec: Any) -> dict[str, Any]:
        """Every option of ``spec`` before a template changes it: the catalogue's default,
        then, for payslips, the company's value of each ``payslip_template.*`` setting
        (package 19, S56). Letters have no such settings and start at the catalogue."""
        from app.core.document_layouts import default_options
        from app.core.settings_catalogue import PAYSLIP_TEMPLATE_PREFIX, SETTINGS

        out = default_options(spec)
        if spec.group != "payslip":
            return out
        values = SettingsService(self.db).values(company_id)
        for key in out:
            setting = PAYSLIP_TEMPLATE_PREFIX + key
            if setting in SETTINGS:
                out[key] = _option_json(values[setting])
        return out

    def _merged(
        self, company_id: uuid.UUID, spec: Any, saved: Mapping[str, Any] | None
    ) -> dict[str, Any]:
        """The base with a template's own saved values on top; unknown keys are dropped."""
        out = self.base_options(company_id, spec)
        for key, value in (saved or {}).items():
            if key in out:
                out[key] = value
        return out

    # -- reading ----------------------------------------------------------------------

    def _kind_out(self, company_id: uuid.UUID, spec: Any, rows: list[Any]) -> Any:
        from app.modules.payroll.schemas import (
            DocumentFieldOut,
            DocumentKindOut,
            DocumentLayoutOut,
        )

        by_layout = {r.layout: r for r in rows if r.kind == spec.key}
        default_layout = next(
            (r.layout for r in by_layout.values() if r.is_default), spec.default_layout
        )
        employee_download = None
        enabled = None
        if spec.portal_setting_choice:
            settings = SettingsService(self.db)
            allowed = settings.value(company_id, "payroll.portal_documents")
            employee_download = spec.portal_setting_choice in (allowed or [])
            switched_on = settings.value(company_id, "payroll.enabled_letters")
            enabled = spec.portal_setting_choice in (switched_on or [])
        samples = self._letter_samples(company_id, spec)
        base = self.base_options(company_id, spec)

        def merged(layout: str) -> dict[str, Any]:
            row = by_layout.get(layout)
            out = dict(base)
            out.update(
                {k: v for k, v in ((row.options if row else None) or {}).items() if k in out}
            )
            return out

        return DocumentKindOut(
            kind=spec.key,
            label=spec.label,
            group=spec.group,
            description=spec.description,
            default_layout=default_layout,
            employee_download=employee_download,
            enabled=enabled,
            fields=[
                DocumentFieldOut(name=f.name, description=f.description, sample=samples[f.name])
                for f in spec.fields
            ],
            default_options=base,
            layouts=[
                DocumentLayoutOut(
                    layout=layout.key,
                    label=layout.label,
                    description=layout.description,
                    is_default=layout.key == default_layout,
                    is_custom=bool(by_layout.get(layout.key) and by_layout[layout.key].options),
                    options=merged(layout.key),
                    updated_at=by_layout[layout.key].updated_at
                    if layout.key in by_layout
                    else None,
                    name=(by_layout[layout.key].name if layout.key in by_layout else None)
                    or layout.label,
                    version=by_layout[layout.key].version if layout.key in by_layout else 1,
                )
                for layout in spec.layouts
            ],
        )

    def list_kinds(self, company_id: uuid.UUID) -> list[Any]:
        from app.core.document_layouts import DOCUMENT_KINDS

        rows = self.repo.all(company_id)
        return [self._kind_out(company_id, spec, rows) for spec in DOCUMENT_KINDS.values()]

    def get_kind(self, company_id: uuid.UUID, kind: str) -> Any:
        spec = self._kind(kind)
        return self._kind_out(company_id, spec, self.repo.all(company_id))

    def resolve(self, company_id: uuid.UUID, kind: str) -> tuple[str, dict[str, Any]]:
        """The layout and full options a real document of ``kind`` is drawn with."""
        found = self.resolve_template(company_id, kind)
        return found["layout"], found["options"]

    def resolve_template(
        self, company_id: uuid.UUID, kind: str, employee: Any = None
    ) -> dict[str, Any]:
        """The template a document of ``kind`` for ``employee`` is drawn with: its name,
        version, layout and full options. For a payslip, the ``payroll.payslip_template``
        setting (with its location, department and employment type overrides, package
        11's engine) may name a layout; otherwise the company's default is used."""
        from app.core.document_layouts import layout_keys

        spec = self._kind(kind)
        keys = layout_keys(spec)
        row = None
        layout = None
        if kind == "payslip":
            chosen = (
                SettingsService(self.db)
                .resolve_for(company_id, "payroll.payslip_template", employee)
                .value
            )
            if chosen in keys:
                layout = chosen
        if layout is None:
            row = self.repo.get_default(company_id, kind)
            layout = row.layout if row is not None else spec.default_layout
        if layout not in keys:  # a layout retired from the catalogue
            layout = spec.default_layout
            row = None
        if row is None:
            row = self.repo.get(company_id, kind, layout)
        label = next(entry.label for entry in spec.layouts if entry.key == layout)
        return {
            "name": (row.name if row is not None else None) or label,
            "version": row.version if row is not None else 1,
            "layout": layout,
            "options": self._merged(company_id, spec, row.options if row is not None else None),
        }

    # -- changing ---------------------------------------------------------------------

    def _changes(self, spec: Any, data: Any) -> dict[str, Any]:
        from app.core.document_layouts import default_options, unknown_letter_fields

        changes = data.model_dump(exclude_unset=True)
        changes.pop("name", None)  # the template's name is not an option (see ``save``)
        allowed = set(default_options(spec))
        refused = sorted(set(changes) - allowed)
        if refused:
            raise ValidationError(
                f"{spec.label} has no option: " + ", ".join(refused) + ".",
                details={"fields": refused},
            )
        for key, value in changes.items():
            if value is None and key != "signature_image":
                raise ValidationError(f"{key} cannot be empty.", details={"fields": [key]})
        texts = [str(changes.get(k) or "") for k in ("title", "intro_text", "closing_text")]
        unknown = unknown_letter_fields(spec, *texts)
        if unknown:
            raise ValidationError(
                "These merge fields do not exist for this letter: " + ", ".join(unknown) + ".",
                details={"fields": unknown},
            )
        if spec.group == "payslip":
            changes = _checked_payslip_options(changes)
        return changes

    def save(self, actor: User, kind: str, layout: str, data: Any) -> Any:
        from app.modules.payroll.models import DocumentTemplate

        spec = self._spec(kind, layout)
        changes = self._changes(spec, data)
        renamed = "name" in data.model_fields_set
        row = self.repo.get(actor.company_id, kind, layout)
        if row is None:
            row = DocumentTemplate(
                company_id=actor.company_id,
                kind=kind,
                layout=layout,
                options={},
                is_default=False,
                updated_by=actor.id,
                version=1,
            )
            self.repo.add(row)
        else:
            # Every save is a new version: an issued payslip records the one it used.
            row.version = (row.version or 1) + 1
        row.options = {**(row.options or {}), **changes}
        if renamed:
            row.name = (data.name or "").strip() or None
        row.updated_by = actor.id
        self.repo.flush()
        fields = sorted(changes) + (["name"] if renamed else [])
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="DOCUMENT_TEMPLATE_SAVED",
            entity_type="document_template",
            entity_id=row.id,
            details={"kind": kind, "layout": layout, "fields": fields, "version": row.version},
        )
        self.db.commit()
        return self.get_kind(actor.company_id, kind)

    def set_default(self, actor: User, kind: str, layout: str) -> Any:
        from app.modules.payroll.models import DocumentTemplate

        self._spec(kind, layout)
        current = self.repo.get_default(actor.company_id, kind)
        if current is not None and current.layout == layout:
            return self.get_kind(actor.company_id, kind)
        if current is not None:
            current.is_default = False
            self.repo.flush()  # the one-default index is checked row by row
        row = self.repo.get(actor.company_id, kind, layout)
        if row is None:
            row = DocumentTemplate(
                company_id=actor.company_id,
                kind=kind,
                layout=layout,
                options={},
                is_default=True,
                updated_by=actor.id,
            )
            self.repo.add(row)
        else:
            row.is_default = True
            row.updated_by = actor.id
        self.repo.flush()
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="DOCUMENT_TEMPLATE_DEFAULT_SET",
            entity_type="document_template",
            entity_id=row.id,
            details={"kind": kind, "layout": layout},
        )
        self.db.commit()
        return self.get_kind(actor.company_id, kind)

    def set_enabled(self, actor: User, kind: str, enabled: bool) -> Any:
        """Switch a letter on or off for the whole company (the Zoho "Enable now").
        Payslips are always on, so asking for one is a 404 like an unknown kind."""
        spec = self._kind(kind)
        choice = spec.portal_setting_choice
        if not choice:
            raise NotFoundError("Document template not found.")
        settings = SettingsService(self.db)
        current = list(settings.value(actor.company_id, "payroll.enabled_letters") or [])
        if enabled and choice not in current:
            current.append(choice)
        elif not enabled and choice in current:
            current.remove(choice)
        changes = settings.store(actor.company_id, {"payroll.enabled_letters": current})
        if changes:
            self.audit.record(
                company_id=actor.company_id,
                actor=actor,
                action="DOCUMENT_TEMPLATE_ENABLED" if enabled else "DOCUMENT_TEMPLATE_DISABLED",
                entity_type="document_template",
                entity_id=None,
                details={"kind": kind},
            )
        self.db.commit()
        return self.get_kind(actor.company_id, kind)

    def reset(self, actor: User, kind: str, layout: str) -> Any:
        """Back to the catalogue's options. The layout stays the default if it was."""
        self._spec(kind, layout)
        row = self.repo.get(actor.company_id, kind, layout)
        if row is not None and row.options:
            if row.is_default or row.name:
                row.options = {}
                row.version = (row.version or 1) + 1
                row.updated_by = actor.id
                self.repo.flush()
            else:
                self.repo.delete(row)
            self.audit.record(
                company_id=actor.company_id,
                actor=actor,
                action="DOCUMENT_TEMPLATE_RESET",
                entity_type="document_template",
                entity_id=None,
                details={"kind": kind, "layout": layout},
            )
            self.db.commit()
        return self.get_kind(actor.company_id, kind)

    # -- preview ----------------------------------------------------------------------

    def _letter_samples(self, company_id: uuid.UUID, spec: Any) -> dict[str, str]:
        """The sample values, written the company's way (its name, currency, dates)."""
        from app.core.document_layouts import sample_letter_values

        values = sample_letter_values(spec)
        if not values:
            return values
        company = self.company_repo.get_by_id(company_id)
        country = company.country if company else None
        currency = company.currency if company else None
        fmt_date = company_date_formatter(self.db, company_id)

        def money(amount: str) -> str:
            return format_money(Decimal(amount), country, currency)

        overrides = {
            "company.name": company.name if company else values.get("company.name", ""),
            "employee.hire_date": fmt_date(date(2022, 4, 1)),
            "letter.date": fmt_date(company_today(self.db, company_id)),
            "salary.annual_ctc": money("1440000"),
            "salary.monthly_gross": money("120000"),
            "salary.previous_ctc": money("1200000"),
            "salary.effective_from": fmt_date(date(2027, 1, 1)),
            "bonus.amount": money("100000"),
        }
        return {k: overrides.get(k, v) for k, v in values.items()}

    def preview(self, actor: User, kind: str, layout: str, data: Any) -> bytes:
        """The PDF ``kind`` would print with the saved options plus ``data`` (unsaved), for
        a made-up employee. Saves nothing."""
        spec = self._spec(kind, layout)
        changes = self._changes(spec, data)
        row = self.repo.get(actor.company_id, kind, layout)
        options = self._merged(
            actor.company_id, spec, {**((row.options if row else None) or {}), **changes}
        )
        company = self.company_repo.get_by_id(actor.company_id)
        if spec.group == "payslip":
            return self._preview_payslip(actor.company_id, company, spec, layout, options)
        return self._preview_letter(actor.company_id, company, spec, layout, options)

    def _preview_payslip(
        self, company_id: uuid.UUID, company: Any, spec: Any, layout: str, options: dict
    ) -> bytes:
        from app.modules.payroll.document_render import render_payslip

        doc = self._sample_payslip(company_id, company, spec, options)
        return render_payslip(doc, layout, options, _company_logo(company))

    def preview_data(self, actor: User, kind: str, layout: str, data: Any) -> dict[str, Any]:
        """The live preview's content (package 19, S54, Rule 13): the same sample payslip
        the PDF preview draws, from the saved options plus ``data`` (unsaved), every
        figure formatted here. The screen lays it out; it computes nothing. Saves nothing.
        Payslips only: a letter's preview is its PDF."""
        from app.core.document_layouts import hidden_component_codes, ordered_blocks

        spec = self._spec(kind, layout)
        if spec.group != "payslip":
            raise NotFoundError("Document template not found.")
        changes = self._changes(spec, data)
        row = self.repo.get(actor.company_id, kind, layout)
        options = self._merged(
            actor.company_id, spec, {**((row.options if row else None) or {}), **changes}
        )
        company = self.company_repo.get_by_id(actor.company_id)
        doc = self._sample_payslip(actor.company_id, company, spec, options)
        show_ytd = bool(options.get("show_ytd")) and any(
            line.ytd for line in doc.earnings + doc.deductions
        )

        def lines(items: list[Any]) -> list[dict[str, Any]]:
            return [{"name": i.name, "amount": i.amount, "ytd": i.ytd} for i in items]

        # Every sample component, shown or left off, so the screen can offer each one.
        hidden = hidden_component_codes(options)
        e_rows, d_rows = self.sample_rows(actor.company_id)
        components = [
            {
                "code": r["code"],
                "name": r["name"],
                "type": kind_of,
                "shown": str(r["code"]).upper() not in hidden,
            }
            for kind_of, rows in (("earning", e_rows), ("deduction", d_rows))
            for r in rows
        ]

        return {
            "kind": kind,
            "layout": layout,
            "options": options,
            "blocks": ordered_blocks(options),
            "has_logo": _company_logo(company) is not None,
            "company_name": doc.company_name,
            "address_lines": doc.address_lines if options.get("show_address") else [],
            "title": doc.title,
            "details": [{"label": k, "value": v} for k, v in doc.details],
            "days_line": doc.days_line,
            "show_ytd": show_ytd,
            "earnings": lines(doc.earnings),
            "deductions": lines(doc.deductions),
            "gross_total": doc.gross_total,
            "deductions_total": doc.deductions_total,
            "gross_ytd": doc.gross_ytd if show_ytd else None,
            "deductions_ytd": doc.deductions_ytd if show_ytd else None,
            "net_label": doc.net_label,
            "net_pay": doc.net_pay,
            "net_words": doc.net_words if options.get("show_net_in_words") else None,
            "net_formula": doc.net_formula,
            "reimbursements": doc.reimbursements if options.get("show_reimbursements") else None,
            "employer_contributions": lines(doc.employer_contributions)
            if options.get("show_employer_contributions")
            else [],
            "summary_rows": [{"label": k, "value": v} for k, v in doc.summary_rows],
            "components": components,
        }

    def sample_rows(self, company_id: uuid.UUID) -> tuple[list[dict], list[dict]]:
        """The sample payslip's earning and deduction rows: the company's own components
        when it has them (at most six of each), else the usual three of each. The amounts
        are samples."""
        own = self.repo.component_names(company_id)
        e_names = [(c, n) for c, n, t in own if t == "earning"][:6] or [
            ("BASIC", "Basic"),
            ("HRA", "House Rent Allowance"),
            ("SPL", "Special Allowance"),
        ]
        d_names = [(c, n) for c, n, t in own if t == "deduction"][:6] or [
            ("PF", "Provident Fund"),
            ("PT", "Professional Tax"),
            ("TDS", "Income Tax"),
        ]
        e_amounts = [Decimal("60000")] + [Decimal("30000")] * (len(e_names) - 1)
        d_amounts = [Decimal("1800"), Decimal("200"), Decimal("20130")]
        d_amounts += [Decimal("500")] * max(0, len(d_names) - 3)

        def sample(names: list[tuple[str, str]], amounts: list[Decimal]) -> list[dict]:
            return [
                {"code": c, "name": n, "amount": a}
                for (c, n), a in zip(names, amounts, strict=False)
            ]

        return sample(e_names, e_amounts), sample(d_names, d_amounts)

    def _sample_payslip(self, company_id: uuid.UUID, company: Any, spec: Any, options: dict) -> Any:
        """A made-up employee's payslip in the company's letterhead, currency, date format
        and, when it has them, its own salary component names (amounts are samples)."""
        from app.core.document_layouts import shown_rows
        from app.modules.payroll.document_render import Line, PayslipDoc

        country = company.country if company else None
        currency = company.currency if company else None
        pack = pack_for(country) or pack_for(DEFAULT_COUNTRY)
        fmt_date = company_date_formatter(self.db, company_id)

        def money(amount: str) -> str:
            return format_money(Decimal(amount), country, currency)

        name, address = _company_letterhead(company)
        today = company_today(self.db, company_id)
        fnf = spec.key == "fnf_payslip"
        details = _payslip_details(
            options,
            name="Asha Rao",
            code="ACME-0042",
            designation="Senior Accountant",
            department="Finance",
            location=(company.city if company else None) or "Head office",
            joined=fmt_date(date(2022, 4, 1)),
            pay_date=fmt_date(today),
            tax_label=pack.tax_id_label if pack else None,
            tax_masked="•••••••34F",
            bank_masked="XXXXXX0101",
            period=f"{_MONTH_NAMES[today.month - 1]} {today.year}",
            last_day=fmt_date(today) if fnf else None,
            statutory_ids=[
                (label, "Sample number")
                for label, _pattern, _hint in employee_id_fields(country).values()
            ],
        )
        ytd = bool(options.get("show_ytd")) and not fnf
        months_so_far = Decimal("9")
        e_rows, d_rows = self.sample_rows(company_id)
        gross = sum((r["amount"] for r in e_rows), Decimal("0"))
        total_ded = sum((r["amount"] for r in d_rows), Decimal("0"))

        def line(r: dict) -> Any:
            amount = r["amount"]
            return Line(
                r["name"], money(str(amount)), money(str(amount * months_so_far)) if ytd else None
            )

        earnings = [line(r) for r in shown_rows(e_rows, options)]
        deductions = [line(r) for r in shown_rows(d_rows, options)]
        net_regular = gross - total_ded
        summary: list[tuple[str, str]] = []
        if fnf:
            earnings = [
                Line("Salary for unpaid days (12 days)", money("46451.61")),
                Line("Leave encashment (8 days)", money("30967.74")),
                Line("Gratuity", money("173076.92")),
            ]
            deductions = [Line("Notice period recovery (5 days)", money("19354.84"))]
        doc = PayslipDoc(
            company_name=name,
            address_lines=address,
            title=(
                "Full and final settlement statement"
                if fnf
                else f"Payslip for the month of {_MONTH_NAMES[today.month - 1]} {today.year}"
            ),
            details=details,
            net_pay=money("231141.43") if fnf else money(str(net_regular)),
            net_label="Net Settlement" if fnf else "Total Net Pay",
            days_line=None if fnf else "Paid days: 28 | LOP days: 3",
            earnings=earnings,
            deductions=deductions,
            gross_total=money("250496.27") if fnf else money(str(gross)),
            deductions_total=money("19354.84") if fnf else money(str(total_ded)),
            gross_ytd=money(str(gross * months_so_far)) if ytd else None,
            deductions_ytd=money(str(total_ded * months_so_far)) if ytd else None,
            employer_contributions=[
                Line("Employer Provident Fund", money("1800")),
                Line("EDLI and admin charges", money("165")),
            ],
            reimbursements=None if fnf else money("2000"),
            net_words=amount_in_words(Decimal("231141.43") if fnf else net_regular, country),
            net_formula=(
                "Total Earnings - Total Recoveries" if fnf else "Gross Earnings - Total Deductions"
            ),
            summary_rows=summary,
        )
        return doc

    def _preview_letter(
        self, company_id: uuid.UUID, company: Any, spec: Any, layout: str, options: dict
    ) -> bytes:
        from app.core.template_catalogue import render_text
        from app.modules.payroll.document_render import BreakupRow, LetterDoc, render_letter

        country = company.country if company else None
        currency = company.currency if company else None

        def money(amount: str) -> str:
            return format_money(Decimal(amount), country, currency)

        values = self._letter_samples(company_id, spec)
        name, address = _company_letterhead(company)
        doc = LetterDoc(
            company_name=name,
            address_lines=address,
            title=render_text(options["title"], values),
            date_text=values.get("letter.date", ""),
            intro=render_text(options["intro_text"], values),
            closing=render_text(options["closing_text"], values),
            default_signer_name="Priya Shah",
            default_signer_title="HR Manager",
        )
        if spec.key == "bonus_letter":
            doc.facts = [
                ("Bonus", values["bonus.label"]),
                ("Amount", values["bonus.amount"]),
                ("Paid with salary for", values["bonus.period"]),
            ]
        else:
            doc.earnings = [
                BreakupRow("Basic", money("60000"), money("720000")),
                BreakupRow("House Rent Allowance", money("30000"), money("360000")),
                BreakupRow("Special Allowance", money("30000"), money("360000")),
            ]
            doc.total = BreakupRow("Total", money("120000"), money("1440000"))
        return render_letter(doc, layout, options, _company_logo(company))


def _payslip_details(
    options: dict,
    *,
    name: str,
    code: str,
    designation: str | None,
    department: str | None,
    location: str | None,
    joined: str | None,
    pay_date: str | None,
    tax_label: str | None,
    tax_masked: str | None,
    bank_masked: str | None,
    period: str,
    last_day: str | None = None,
    statutory_ids: list[tuple[str, str]] | None = None,
) -> list[tuple[str, str]]:
    """The employee details block of a payslip, in order, honouring the template's
    show/hide options. Tax number and bank account are only ever printed masked."""
    rows: list[tuple[str, str]] = [("Employee Name", name), ("Employee ID", code or "—")]
    if options.get("show_designation", True):
        rows.append(("Designation", designation or "—"))
    if options.get("show_department", True):
        rows.append(("Department", department or "—"))
    if options.get("show_work_location"):
        rows.append(("Work Location", location or "—"))
    if options.get("show_date_of_joining", True):
        rows.append(("Date of Joining", joined or "—"))
    if last_day:
        rows.append(("Last Working Day", last_day))
    else:
        rows.append(("Pay Period", period))
    if options.get("show_pay_date", True) and pay_date:
        rows.append(("Pay Date", pay_date))
    if options.get("show_tax_id") and tax_label:
        rows.append((tax_label, tax_masked or "—"))
    if options.get("show_bank_account", True) and bank_masked:
        rows.append(("Bank Account", bank_masked))
    # WP44: the employee's statutory numbers (UAN, PF member ID, ESI IP number), each only
    # when recorded.
    if options.get("show_statutory_ids", True):
        rows.extend(statutory_ids or [])
    return rows


class PayrollLetterService:
    """Salary revision letters, bonus letters and final settlement statements, drawn in the
    company's templates. HR-level may produce any of them for anyone in the company; an
    employee may download their own letters only when the company allows that kind on
    the Employee portal setting."""

    def __init__(self, db: Session):
        self.db = db
        self.company_repo = CompanyRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.department_repo = DepartmentRepository(db)
        self.section_repo = EmployeeSectionRepository(db)
        self.structure_repo = SalaryStructureRepository(db)
        self.user_repo = UserRepository(db)
        self.templates = DocumentTemplateService(db)

    # -- who and what -----------------------------------------------------------------

    def require_enabled(self, company_id: uuid.UUID, choice: str) -> None:
        """A letter switched off on its template page is refused for everyone (409)."""
        enabled = SettingsService(self.db).value(company_id, "payroll.enabled_letters") or []
        if choice not in enabled:
            raise ConflictError(
                "This letter is switched off. Enable it in Settings, Payroll, Payslip and "
                "letter templates first."
            )

    def require_portal_document(self, company_id: uuid.UUID, choice: str) -> None:
        self.require_enabled(company_id, choice)
        allowed = SettingsService(self.db).value(company_id, "payroll.portal_documents") or []
        if choice not in allowed:
            raise ForbiddenError(
                "Your company has not made this letter available for download. Ask HR."
            )

    def _own_employee(self, actor: User) -> Employee:
        emp = self.employee_repo.get_by_user_id(actor.company_id, actor.id)
        if emp is None:
            raise NotFoundError("Employee profile not found.")
        return emp

    def _employee(self, actor: User, employee_id: uuid.UUID) -> Employee:
        emp = self.employee_repo.get_by_id(employee_id, actor.company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    def _signer(self, actor: User) -> tuple[str, str]:
        """Who signs when the template names nobody: the HR person issuing it, else the
        company's owner."""
        name_of = company_name_formatter(self.db, actor.company_id)
        if actor.role == UserRole.hr_admin:
            emp = self.employee_repo.get_by_user_id(actor.company_id, actor.id)
            if emp is not None:
                return name_of(emp), emp.position or "HR Manager"
            return actor.username or "HR Manager", "HR Manager"
        owners = self.user_repo.list_active_owners(actor.company_id)
        if owners:
            emp = self.employee_repo.get_by_user_id(actor.company_id, owners[0].id)
            return (name_of(emp) if emp else owners[0].username or "Authorised Signatory"), (
                emp.position if emp and emp.position else "Director"
            )
        return "Authorised Signatory", ""

    def _employee_values(self, company_id: uuid.UUID, employee: Employee) -> dict[str, str]:
        company = self.company_repo.get_by_id(company_id)
        fmt_date = company_date_formatter(self.db, company_id)
        name_of = company_name_formatter(self.db, company_id)
        dept = (
            self.department_repo.get_by_id(employee.department_id, company_id)
            if employee.department_id
            else None
        )
        addr = self.section_repo.find_address_by_kind(employee.id, company_id, "current")
        if addr is None:
            addr = self.section_repo.find_address_by_kind(employee.id, company_id, "permanent")
        address = (
            ", ".join(
                p
                for p in (
                    addr.line1,
                    addr.line2,
                    addr.city,
                    addr.state,
                    addr.postal_code,
                )
                if p
            )
            if addr is not None
            else ""
        )
        return {
            "company.name": company.name if company else "",
            "employee.full_name": name_of(employee),
            "employee.code": employee.employee_code or "",
            "employee.position": employee.position or "",
            "employee.department": dept.name if dept else "",
            "employee.hire_date": fmt_date(employee.hire_date),
            "employee.address": address or "—",
            "letter.date": fmt_date(company_today(self.db, company_id)),
        }

    # -- drawing ----------------------------------------------------------------------

    def _letter(
        self,
        company_id: uuid.UUID,
        kind: str,
        values: dict[str, str],
        signer: tuple[str, str],
        *,
        breakup: list[tuple[str, str, str]] | None = None,
        total: tuple[str, str, str] | None = None,
        facts: list[tuple[str, str]] | None = None,
    ) -> bytes:
        from app.core.document_layouts import DOCUMENT_KINDS
        from app.core.template_catalogue import render_text
        from app.modules.payroll.document_render import BreakupRow, LetterDoc, render_letter

        spec = DOCUMENT_KINDS[kind]
        if spec.portal_setting_choice:
            self.require_enabled(company_id, spec.portal_setting_choice)
        layout, options = self.templates.resolve(company_id, kind)
        company = self.company_repo.get_by_id(company_id)
        name, address = _company_letterhead(company)
        doc = LetterDoc(
            company_name=name,
            address_lines=address,
            title=render_text(options["title"], values),
            date_text=values.get("letter.date", ""),
            intro=render_text(options["intro_text"], values),
            closing=render_text(options["closing_text"], values),
            earnings=[BreakupRow(*r) for r in breakup or []],
            total=BreakupRow(*total) if total else None,
            facts=facts or [],
            default_signer_name=signer[0],
            default_signer_title=signer[1],
        )
        return render_letter(doc, layout, options, _company_logo(company))

    def render_breakup_letter(
        self,
        company_id: uuid.UUID,
        kind: str,
        employee: Employee,
        values: dict[str, str],
        rows: list[tuple[str, str, str]],
        total: tuple[str, str, str],
        signer_name: str,
        signer_title: str,
    ) -> bytes:
        merged = {**self._employee_values(company_id, employee), **values}
        return self._letter(
            company_id, kind, merged, (signer_name, signer_title), breakup=rows, total=total
        )

    # -- salary revision letters ------------------------------------------------------

    def list_revisions(self, company_id: uuid.UUID, employee: Employee) -> list[Any]:
        """Every salary change after the first salary, newest first."""
        from app.modules.payroll.repository import salary_rows
        from app.modules.payroll.schemas import SalaryRevisionItemOut

        rows = salary_rows(self.db, company_id, employee.id)
        out = [
            SalaryRevisionItemOut(
                id=row.id,
                ctc=row.ctc,
                effective_from=row.effective_from,
                previous_ctc=rows[i - 1].ctc,
                revision_reason=row.revision_reason,
            )
            for i, row in enumerate(rows)
            if i > 0
        ]
        return list(reversed(out))

    def revision_letter(
        self, actor: User, salary_id: uuid.UUID, employee_id: uuid.UUID | None
    ) -> tuple[bytes, str]:
        from app.modules.payroll.repository import salary_rows

        company_id = actor.company_id
        if employee_id is None:
            employee = self._own_employee(actor)
            self.require_portal_document(company_id, "revision_letter")
        else:
            employee = self._employee(actor, employee_id)
        rows = salary_rows(self.db, company_id, employee.id)
        index = next((i for i, r in enumerate(rows) if r.id == salary_id), None)
        if index is None:
            raise NotFoundError("Salary revision not found.")
        if index == 0:
            raise ValidationError(
                "This is the employee's first salary, not a revision; there is no revision "
                "letter for it."
            )
        salary, previous = rows[index], rows[index - 1]
        structure = self.structure_repo.get_by_id_including_deleted(salary.structure_id, company_id)
        if structure is None:
            raise NotFoundError("Salary structure not found.")
        company = self.company_repo.get_by_id(company_id)
        country = company.country if company else None
        currency = company.currency if company else None

        def money(value: Decimal) -> str:
            return format_money(value, country, currency)

        monthly, _, monthly_gross = resolve_monthly_earning_breakdown(
            structure.components, salary.ctc
        )
        annual, _, _ = resolve_earning_breakdown(structure.components, salary.ctc)
        annual_map = {a.code: a.amount or Decimal("0.00") for a in annual}
        breakup = [
            (
                m.name,
                money(m.amount or Decimal("0.00")),
                money(annual_map.get(m.code, Decimal("0"))),
            )
            for m in monthly
            if m.amount is not None
        ]
        annual_total = sum((annual_map.get(m.code, Decimal("0")) for m in monthly), Decimal("0"))
        change = (
            ((salary.ctc - previous.ctc) / previous.ctc * Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if previous.ctc
            else Decimal("0.00")
        )
        fmt_date = company_date_formatter(self.db, company_id)
        values = {
            **self._employee_values(company_id, employee),
            "salary.annual_ctc": money(salary.ctc),
            "salary.monthly_gross": money(monthly_gross),
            "salary.effective_from": fmt_date(salary.effective_from),
            "salary.previous_ctc": money(previous.ctc),
            "salary.change_percent": f"{change}%",
        }
        pdf = self._letter(
            company_id,
            "revision_letter",
            values,
            self._signer(actor),
            breakup=breakup,
            total=("Total", money(monthly_gross), money(annual_total)),
        )
        name = values["employee.full_name"].replace(" ", "_")
        return pdf, f"Salary_Revision_Letter_{name}_{salary.effective_from.isoformat()}.pdf"

    # -- bonus letters ----------------------------------------------------------------

    def list_bonuses(self, company_id: uuid.UUID, employee: Employee, *, own: bool) -> list[Any]:
        """The employee's bonus lines. An employee sees only those already paid with an
        approved or paid run; HR sees every one."""
        from app.modules.payroll.repository import bonus_adjustments
        from app.modules.payroll.schemas import BonusLetterItemOut

        rows = bonus_adjustments(self.db, company_id, employee.id)
        if own:
            rows = [r for r in rows if self._bonus_paid(r)]
        return [
            BonusLetterItemOut(
                id=r.id, label=r.label, amount=r.amount, month=r.month, status=r.status
            )
            for r in rows
        ]

    def _bonus_paid(self, row: Any) -> bool:
        if row.payroll_run_id is None:
            return False
        run = self.db.get(PayrollRun, row.payroll_run_id)
        return run is not None and run.status in (PayrollRunStatus.approved, PayrollRunStatus.paid)

    def bonus_letter(
        self, actor: User, adjustment_id: uuid.UUID, employee_id: uuid.UUID | None
    ) -> tuple[bytes, str]:
        from app.modules.payroll.repository import PayrollAdjustmentRepository

        company_id = actor.company_id
        if employee_id is None:
            employee = self._own_employee(actor)
            self.require_portal_document(company_id, "bonus_letter")
        else:
            employee = self._employee(actor, employee_id)
        row = PayrollAdjustmentRepository(self.db).get(company_id, adjustment_id)
        if row is None or row.employee_id != employee.id or row.category != "bonus":
            raise NotFoundError("Bonus not found.")
        if employee_id is None and not self._bonus_paid(row):
            raise NotFoundError("Bonus not found.")
        company = self.company_repo.get_by_id(company_id)
        amount = format_money(
            row.amount, company.country if company else None, company.currency if company else None
        )
        period = f"{_MONTH_NAMES[row.month.month - 1]} {row.month.year}"
        values = {
            **self._employee_values(company_id, employee),
            "bonus.label": row.label,
            "bonus.amount": amount,
            "bonus.period": period,
        }
        pdf = self._letter(
            company_id,
            "bonus_letter",
            values,
            self._signer(actor),
            facts=[("Bonus", row.label), ("Amount", amount), ("Paid with salary for", period)],
        )
        name = values["employee.full_name"].replace(" ", "_")
        return pdf, f"Bonus_Letter_{name}_{row.month.strftime('%Y_%m')}.pdf"

    # -- final settlement statement ---------------------------------------------------

    def fnf_statement(self, actor: User, employee_id: uuid.UUID) -> tuple[bytes, str]:
        """The full and final settlement as a statement in the final settlement payslip
        template. HR-level only (the settlement itself is)."""
        from app.modules.hr.service import EmployeeService
        from app.modules.payroll.document_render import Line, PayslipDoc, render_payslip

        company_id = actor.company_id
        employee = self._employee(actor, employee_id)
        fnf = EmployeeService(self.db).calculate_fnf(company_id, employee_id, actor)
        layout, options = self.templates.resolve(company_id, "fnf_payslip")
        company = self.company_repo.get_by_id(company_id)
        country = company.country if company else None
        currency = company.currency if company else None
        pack = pack_for(country) or pack_for(DEFAULT_COUNTRY)

        def money(value: Decimal) -> str:
            return format_money(value, country, currency)

        values = self._employee_values(company_id, employee)
        dept = values["employee.department"] or None
        details = _payslip_details(
            options,
            name=values["employee.full_name"],
            code=employee.employee_code,
            designation=employee.position,
            department=dept,
            location=company.city if company else None,
            joined=values["employee.hire_date"],
            pay_date=None,
            tax_label=pack.tax_id_label if pack else None,
            tax_masked=f"•••••••{employee.tax_id_last3}" if employee.tax_id_last3 else None,
            bank_masked=None,
            period="",
            last_day=company_date_formatter(self.db, company_id)(fnf.last_working_date),
            statutory_ids=StatutoryIdsService(self.db).values(company_id, employee.id),
        )
        zero = Decimal("0.00")
        earning_items = [
            (f"Salary for unpaid days ({fnf.unpaid_salary_days} days)", fnf.unpaid_salary_amount),
            (
                f"Leave encashment ({fnf.encashable_leave_days} days)",
                fnf.leave_encashment_amount,
            ),
            ("Gratuity and bonus", fnf.gratuity_bonus),
            ("End of service gratuity", fnf.end_of_service_gratuity),
            ("Severance pay", fnf.severance_pay),
            ("Pending reimbursements", fnf.pending_reimbursements),
        ]
        deduction_items = [
            (
                f"Notice period recovery ({fnf.notice_recovery_days} days)",
                fnf.notice_recovery_amount,
            ),
            ("Asset recoveries", fnf.asset_deductions),
        ]
        earnings = [Line(n, money(a)) for n, a in earning_items if a and a != zero]
        deductions = [Line(n, money(a)) for n, a in deduction_items if a and a != zero]
        gross = sum((a for _, a in earning_items if a), zero)
        recoveries = sum((a for _, a in deduction_items if a), zero)
        net = fnf.total_settlement_amount
        name, address = _company_letterhead(company)
        doc = PayslipDoc(
            company_name=name,
            address_lines=address,
            title="Full and final settlement statement",
            details=details,
            net_pay=money(net),
            net_label="Net Settlement",
            days_line=None,
            earnings=earnings,
            deductions=deductions,
            gross_total=money(gross),
            deductions_total=money(recoveries),
            net_words=amount_in_words(net, country),
            net_formula="Total Earnings - Total Recoveries",
        )
        pdf = render_payslip(doc, layout, options, _company_logo(company))
        file_name = values["employee.full_name"].replace(" ", "_")
        return pdf, f"Final_Settlement_{file_name}.pdf"

    # -- employee portal --------------------------------------------------------------

    def portal(self, company_id: uuid.UUID) -> Any:
        from app.modules.payroll.schemas import PayrollPortalOut

        settings_service = SettingsService(self.db)
        message = (
            settings_service.value(company_id, "payroll.portal_banner_message") or ""
        ).strip()
        until = settings_service.value(company_id, "payroll.portal_banner_until") or ""
        if message and until:
            try:
                if company_today(self.db, company_id) > date.fromisoformat(until):
                    message = ""
            except ValueError:
                message = ""
        return PayrollPortalOut(
            banner_message=message or None,
            contact_name=settings_service.value(company_id, "payroll.portal_contact_name") or None,
            contact_email=settings_service.value(company_id, "payroll.portal_contact_email")
            or None,
            documents=[
                d
                for d in settings_service.value(company_id, "payroll.portal_documents") or []
                if d in (settings_service.value(company_id, "payroll.enabled_letters") or [])
            ],
        )


class StatutoryIdsService:
    """WP44: an employee's statutory numbers (India: UAN, PF member ID, ESI IP number).
    The country's payroll pack says which numbers exist and their format; a number
    belongs to one employee of a company. Audits name fields, never values."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = StatutoryIdsRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.config = StatutoryConfigService(db)
        self.audit = AuditService(db)

    def _out(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> EmployeeStatutoryIdsOut:
        row = self.repo.for_employee(company_id, employee_id)
        country = self.config.company_country(company_id)
        return EmployeeStatutoryIdsOut(
            employee_id=employee_id,
            fields=[
                StatutoryIdField(
                    key=key,
                    label=label,
                    hint=hint,
                    value=getattr(row, key, None) if row is not None else None,
                )
                for key, (label, _pattern, hint) in employee_id_fields(country).items()
            ],
        )

    def values(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> list[tuple[str, str]]:
        """(label, number) for each number the employee has, in the country's order."""
        return [(f.label, f.value) for f in self._out(company_id, employee_id).fields if f.value]

    def mine(self, actor: User) -> EmployeeStatutoryIdsOut:
        emp = self.employee_repo.get_by_user_id(actor.company_id, actor.id)
        if emp is None:
            raise NotFoundError("Employee profile not found.")
        return self._out(actor.company_id, emp.id)

    def _employee(self, actor: User, employee_id: uuid.UUID) -> Employee:
        emp = self.employee_repo.get_by_id(employee_id, actor.company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    def get(self, actor: User, employee_id: uuid.UUID) -> EmployeeStatutoryIdsOut:
        emp = self._employee(actor, employee_id)
        return self._out(actor.company_id, emp.id)

    def update(
        self, actor: User, employee_id: uuid.UUID, data: EmployeeStatutoryIdsUpdate
    ) -> EmployeeStatutoryIdsOut:
        from app.modules.payroll.models import EmployeeStatutoryIds

        emp = self._employee(actor, employee_id)
        country = self.config.company_country(actor.company_id)
        changes = data.model_dump(exclude_unset=True)
        offered = employee_id_fields(country)
        for field, value in changes.items():
            if field not in offered:
                raise ValidationError(
                    f"{field}: employees in {country_name(country)} have no such number.",
                    details={"field": field},
                )
            problem = employee_id_problem(country, field, value)
            if problem:
                raise ValidationError(f"{field}: {problem}", details={"field": field})
        for field, value in changes.items():
            if value is not None and self.repo.holder(actor.company_id, field, value, emp.id):
                # Never echo the number: only its name.
                raise ConflictError(f"Another employee already has this {offered[field][0]}.")

        row = self.repo.for_employee(actor.company_id, emp.id)
        if row is None:
            row = EmployeeStatutoryIds(company_id=actor.company_id, employee_id=emp.id)
            self.repo.add(row)
        changed = sorted(f for f, v in changes.items() if getattr(row, f) != v)
        if changed:
            for field in changed:
                setattr(row, field, changes[field])
            row.updated_by = actor.id
            self.repo.flush()
            self.audit.record(
                company_id=actor.company_id,
                actor=actor,
                action="EMPLOYEE_STATUTORY_IDS_UPDATED",
                entity_type="employee",
                entity_id=emp.id,
                details={"fields": changed},
            )
        self.db.commit()
        return self._out(actor.company_id, emp.id)


class EmployeePfSettingsService:
    """WP45: an employee's own provident-fund settings, HR only, audited by field name."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = EmployeePfSettingsRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.audit = AuditService(db)

    def _employee(self, actor: User, employee_id: uuid.UUID) -> Employee:
        emp = self.employee_repo.get_by_id(employee_id, actor.company_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        return emp

    def _out(self, employee_id: uuid.UUID, row: Any) -> EmployeePfSettingsOut:
        return EmployeePfSettingsOut(
            employee_id=employee_id,
            pf_exempt=bool(row.pf_exempt) if row is not None else False,
            pf_wage_rule=row.pf_wage_rule if row is not None else None,
        )

    def get(self, actor: User, employee_id: uuid.UUID) -> EmployeePfSettingsOut:
        emp = self._employee(actor, employee_id)
        return self._out(emp.id, self.repo.for_employee(actor.company_id, emp.id))

    def update(
        self, actor: User, employee_id: uuid.UUID, data: EmployeePfSettingsUpdate
    ) -> EmployeePfSettingsOut:
        from app.modules.payroll.models import EmployeePfSettings

        emp = self._employee(actor, employee_id)
        changes = data.model_dump(exclude_unset=True)
        if changes.get("pf_exempt", False) is None:
            changes.pop("pf_exempt")
        row = self.repo.for_employee(actor.company_id, emp.id)
        if row is None:
            if not changes:
                return self._out(emp.id, None)
            row = EmployeePfSettings(
                company_id=actor.company_id, employee_id=emp.id, pf_exempt=False
            )
            self.repo.add(row)
        changed = sorted(f for f, v in changes.items() if getattr(row, f) != v)
        if changed:
            for field in changed:
                setattr(row, field, changes[field])
            row.updated_by = actor.id
            self.repo.flush()
            self.audit.record(
                company_id=actor.company_id,
                actor=actor,
                action="EMPLOYEE_PF_SETTINGS_UPDATED",
                entity_type="employee",
                entity_id=emp.id,
                details={"fields": changed},
            )
        self.db.commit()
        return self._out(emp.id, row)
