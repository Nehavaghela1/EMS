import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.pagination import PageParams, paginate
from app.core.time import utcnow
from app.modules.hr.models import Employee, EmploymentType
from app.modules.payroll.models import (
    DocumentTemplate,
    EmployeeBankAccount,
    EmployeeSalary,
    EmployeeStatutoryOverride,
    GratuityRule,
    OvertimePolicy,
    PayrollAdjustment,
    PayrollDeductionRecovery,
    PayrollHold,
    PayrollItem,
    PayrollPaymentBatch,
    PayrollRun,
    PayrollRunPayment,
    PayrollRunStatus,
    PayrollRunType,
    PayrollRunValidation,
    PtSlab,
    Reimbursement,
    ReimbursementStatus,
    ReimbursementType,
    SalaryComponent,
    SalaryComponentType,
    SalaryRevisionProposal,
    SalaryStructure,
    StatutoryConfig,
    StatutoryRate,
    TaxRegime,
    TaxSlab,
)
from app.modules.payroll.payslip_engine import TAX_LINE_CODE
from app.modules.platform.models import FileObject

# A claim in one of these states keeps its receipt and counts for the duplicate check.
OPEN_STATUSES = (
    ReimbursementStatus.pending,
    ReimbursementStatus.approved,
    ReimbursementStatus.paid,
)


class SalaryStructureRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, structure_id: uuid.UUID, company_id: uuid.UUID) -> SalaryStructure | None:
        return self.db.scalar(
            select(SalaryStructure)
            .options(selectinload(SalaryStructure.components))
            .where(
                SalaryStructure.id == structure_id,
                SalaryStructure.company_id == company_id,
                SalaryStructure.deleted_at.is_(None),
            )
        )

    def get_by_id_including_deleted(
        self, structure_id: uuid.UUID, company_id: uuid.UUID
    ) -> SalaryStructure | None:
        """For showing a salary that was assigned under a structure which was deleted later."""
        return self.db.scalar(
            select(SalaryStructure)
            .options(selectinload(SalaryStructure.components))
            .where(SalaryStructure.id == structure_id, SalaryStructure.company_id == company_id)
        )

    def get_by_name(
        self, company_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
    ) -> SalaryStructure | None:
        """A live structure with this name, ignoring case and surrounding spaces."""
        stmt = select(SalaryStructure).where(
            SalaryStructure.company_id == company_id,
            func.lower(SalaryStructure.name) == name.strip().lower(),
            SalaryStructure.deleted_at.is_(None),
        )
        if exclude_id is not None:
            stmt = stmt.where(SalaryStructure.id != exclude_id)
        return self.db.scalar(stmt)

    def list_structures(
        self, company_id: uuid.UUID, page_params: PageParams
    ) -> tuple[list[SalaryStructure], int, int]:
        stmt = (
            select(SalaryStructure)
            .options(selectinload(SalaryStructure.components))
            .where(SalaryStructure.company_id == company_id, SalaryStructure.deleted_at.is_(None))
            .order_by(func.lower(SalaryStructure.name).asc(), SalaryStructure.id.asc())
        )
        return paginate(self.db, stmt, page_params)

    def create(self, **kwargs) -> SalaryStructure:
        structure = SalaryStructure(**kwargs)
        self.db.add(structure)
        self.db.flush()
        return structure

    def update(self, structure: SalaryStructure, **kwargs) -> SalaryStructure:
        for key, value in kwargs.items():
            setattr(structure, key, value)
        self.db.flush()
        return structure

    def soft_delete(self, structure: SalaryStructure) -> None:
        from app.core.time import utcnow

        structure.deleted_at = utcnow()
        self.db.flush()

    def list_active(self, company_id: uuid.UUID) -> list[SalaryStructure]:
        return list(
            self.db.scalars(
                select(SalaryStructure).where(
                    SalaryStructure.company_id == company_id,
                    SalaryStructure.deleted_at.is_(None),
                    SalaryStructure.is_active.is_(True),
                )
            ).all()
        )

    def known_scope_ids(
        self,
        company_id: uuid.UUID,
        location_ids: list[uuid.UUID],
        department_ids: list[uuid.UUID],
        group_ids: list[uuid.UUID],
    ) -> tuple[set[uuid.UUID], set[uuid.UUID], set[uuid.UUID]]:
        """WP40: which of the given locations, departments and groups exist in this company
        (not deleted)."""
        from app.modules.hr.models import Department, EmployeeGroup
        from app.modules.identity.models import CompanyLocation

        def known(model: Any, ids: list[uuid.UUID]) -> set[uuid.UUID]:
            if not ids:
                return set()
            return set(
                self.db.scalars(
                    select(model.id).where(
                        model.company_id == company_id,
                        model.id.in_(ids),
                        model.deleted_at.is_(None),
                    )
                ).all()
            )

        return (
            known(CompanyLocation, location_ids),
            known(Department, department_ids),
            known(EmployeeGroup, group_ids),
        )

    def list_current_and_future_salaries(
        self, structure_id: uuid.UUID, company_id: uuid.UUID, today: date
    ) -> list[EmployeeSalary]:
        """Salaries on this structure that are in force today or start later (an
        employee_salaries row with no effective_to, or one that has not ended yet)."""
        return list(
            self.db.scalars(
                select(EmployeeSalary).where(
                    EmployeeSalary.structure_id == structure_id,
                    EmployeeSalary.company_id == company_id,
                    EmployeeSalary.deleted_at.is_(None),
                    or_(
                        EmployeeSalary.effective_to.is_(None), EmployeeSalary.effective_to >= today
                    ),
                )
            ).all()
        )


class SalaryComponentRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, **kwargs) -> SalaryComponent:
        component = SalaryComponent(**kwargs)
        self.db.add(component)
        self.db.flush()
        return component

    def delete_all_for_structure(self, structure_id: uuid.UUID, company_id: uuid.UUID) -> None:
        """Used by route 81's wholesale component replacement. A hard
        delete, not soft — these rows have no independent identity a
        reviewer needs to keep once the structure itself is edited (the
        structure row's own audit trail, not per-component history, is
        what matters here; the historical payslip snapshot lives in
        payroll_items.earnings_json, not in this table — Spec 7.6)."""
        self.db.query(SalaryComponent).filter(
            SalaryComponent.structure_id == structure_id, SalaryComponent.company_id == company_id
        ).delete()
        self.db.flush()


class EmployeeSalaryRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_overlapping_month(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, month_start: date, month_end: date
    ) -> list[EmployeeSalary]:
        """Every salary row whose dates touch the month, oldest first."""
        return list(
            self.db.scalars(
                select(EmployeeSalary)
                .where(
                    EmployeeSalary.employee_id == employee_id,
                    EmployeeSalary.company_id == company_id,
                    EmployeeSalary.deleted_at.is_(None),
                    EmployeeSalary.effective_from <= month_end,
                    or_(
                        EmployeeSalary.effective_to.is_(None),
                        EmployeeSalary.effective_to >= month_start,
                    ),
                )
                .order_by(EmployeeSalary.effective_from.asc())
            ).all()
        )

    def get_open_ended(
        self, employee_id: uuid.UUID, company_id: uuid.UUID
    ) -> EmployeeSalary | None:
        return self.db.scalar(
            select(EmployeeSalary).where(
                EmployeeSalary.employee_id == employee_id,
                EmployeeSalary.company_id == company_id,
                EmployeeSalary.deleted_at.is_(None),
                EmployeeSalary.effective_to.is_(None),
            )
        )

    def get_latest(self, employee_id: uuid.UUID, company_id: uuid.UUID) -> EmployeeSalary | None:
        return self.db.scalar(
            select(EmployeeSalary)
            .where(
                EmployeeSalary.employee_id == employee_id,
                EmployeeSalary.company_id == company_id,
                EmployeeSalary.deleted_at.is_(None),
            )
            .order_by(EmployeeSalary.effective_from.desc())
        )

    def get_overlapping(
        self,
        employee_id: uuid.UUID,
        company_id: uuid.UUID,
        effective_from: date,
        exclude_id: uuid.UUID | None = None,
    ) -> list[EmployeeSalary]:
        """Any existing row whose range could overlap a new one starting at
        effective_from (open-ended). Excludes a row by id so re-closing the
        previously-open row (see the service) doesn't count as its own
        overlap."""
        stmt = select(EmployeeSalary).where(
            EmployeeSalary.employee_id == employee_id,
            EmployeeSalary.company_id == company_id,
            EmployeeSalary.deleted_at.is_(None),
            or_(
                EmployeeSalary.effective_to.is_(None), EmployeeSalary.effective_to >= effective_from
            ),
        )
        if exclude_id is not None:
            stmt = stmt.where(EmployeeSalary.id != exclude_id)
        return list(self.db.scalars(stmt.order_by(EmployeeSalary.effective_from.asc())).all())

    def get_in_force(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, on_date: date
    ) -> EmployeeSalary | None:
        """The row where effective_from <= on_date AND (effective_to IS
        NULL OR effective_to >= on_date) — Spec 7.6's own definition of
        "the one in force." Lookup by date, never "the latest row.\""""
        return self.db.scalar(
            select(EmployeeSalary).where(
                EmployeeSalary.employee_id == employee_id,
                EmployeeSalary.company_id == company_id,
                EmployeeSalary.deleted_at.is_(None),
                EmployeeSalary.effective_from <= on_date,
                or_(EmployeeSalary.effective_to.is_(None), EmployeeSalary.effective_to >= on_date),
            )
        )

    def list_history(
        self,
        employee_id: uuid.UUID,
        company_id: uuid.UUID,
        page_params: PageParams,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> tuple[list[EmployeeSalary], int, int]:
        """Every live salary row of the employee, newest first; the date filters apply to the
        row's effective_from."""
        stmt = select(EmployeeSalary).where(
            EmployeeSalary.employee_id == employee_id,
            EmployeeSalary.company_id == company_id,
            EmployeeSalary.deleted_at.is_(None),
        )
        if from_date is not None:
            stmt = stmt.where(EmployeeSalary.effective_from >= from_date)
        if to_date is not None:
            stmt = stmt.where(EmployeeSalary.effective_from <= to_date)
        stmt = stmt.order_by(EmployeeSalary.effective_from.desc(), EmployeeSalary.id.asc())
        return paginate(self.db, stmt, page_params)

    def structure_names(
        self, structure_ids: list[uuid.UUID], company_id: uuid.UUID
    ) -> dict[uuid.UUID, str]:
        """Names of structures, deleted ones included (history keeps showing them)."""
        if not structure_ids:
            return {}
        rows = self.db.execute(
            select(SalaryStructure.id, SalaryStructure.name).where(
                SalaryStructure.id.in_(structure_ids), SalaryStructure.company_id == company_id
            )
        ).all()
        return {row[0]: row[1] for row in rows}

    def create(self, **kwargs) -> EmployeeSalary:
        salary = EmployeeSalary(**kwargs)
        self.db.add(salary)
        self.db.flush()
        return salary

    def update(self, salary: EmployeeSalary, **kwargs) -> EmployeeSalary:
        for key, value in kwargs.items():
            setattr(salary, key, value)
        self.db.flush()
        return salary

    def close(self, salary: EmployeeSalary, effective_to: date) -> None:
        salary.effective_to = effective_to
        self.db.flush()

    def count_for_employee(self, employee_id: uuid.UUID, company_id: uuid.UUID) -> int:
        from sqlalchemy import func

        return (
            self.db.scalar(
                select(func.count())
                .select_from(EmployeeSalary)
                .where(
                    EmployeeSalary.employee_id == employee_id,
                    EmployeeSalary.company_id == company_id,
                    EmployeeSalary.deleted_at.is_(None),
                )
            )
            or 0
        )


class StatutoryConfigRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_company(self, company_id: uuid.UUID) -> StatutoryConfig | None:
        return self.db.scalar(
            select(StatutoryConfig).where(StatutoryConfig.company_id == company_id)
        )

    def create(self, **kwargs) -> StatutoryConfig:
        config = StatutoryConfig(**kwargs)
        self.db.add(config)
        self.db.flush()
        return config

    def update(self, config: StatutoryConfig, **kwargs) -> StatutoryConfig:
        for key, value in kwargs.items():
            setattr(config, key, value)
        self.db.flush()
        return config


class EmployeePfSettingsRepository:
    """RLS: Yes. WP45: an employee's own PF settings."""

    def __init__(self, db: Session):
        self.db = db

    def for_employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Any:
        from app.modules.payroll.models import EmployeePfSettings

        return self.db.scalar(
            select(EmployeePfSettings).where(
                EmployeePfSettings.company_id == company_id,
                EmployeePfSettings.employee_id == employee_id,
            )
        )

    def by_employee(self, company_id: uuid.UUID) -> dict[uuid.UUID, Any]:
        from app.modules.payroll.models import EmployeePfSettings

        rows = self.db.scalars(
            select(EmployeePfSettings).where(EmployeePfSettings.company_id == company_id)
        )
        return {r.employee_id: r for r in rows}

    def add(self, row: Any) -> None:
        self.db.add(row)
        self.db.flush()

    def flush(self) -> None:
        self.db.flush()


class StatutoryIdsRepository:
    """RLS: Yes. WP44: one row of statutory numbers per employee."""

    def __init__(self, db: Session):
        self.db = db

    def for_employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Any:
        from app.modules.payroll.models import EmployeeStatutoryIds

        return self.db.scalar(
            select(EmployeeStatutoryIds).where(
                EmployeeStatutoryIds.company_id == company_id,
                EmployeeStatutoryIds.employee_id == employee_id,
            )
        )

    def holder(
        self, company_id: uuid.UUID, field: str, value: str, exclude_employee: uuid.UUID
    ) -> uuid.UUID | None:
        """Another employee of the company holding this number, or None."""
        from app.modules.payroll.models import EmployeeStatutoryIds

        column = getattr(EmployeeStatutoryIds, field)
        return self.db.scalar(
            select(EmployeeStatutoryIds.employee_id).where(
                EmployeeStatutoryIds.company_id == company_id,
                column == value,
                EmployeeStatutoryIds.employee_id != exclude_employee,
            )
        )

    def add(self, row: Any) -> None:
        self.db.add(row)
        self.db.flush()

    def flush(self) -> None:
        self.db.flush()


class PtSlabRepository:
    """RLS: No — government-defined, platform-managed (Spec 7.6)."""

    def __init__(self, db: Session):
        self.db = db

    def list_for_state(self, country: str, state: str, on_date: date | None = None) -> list[PtSlab]:
        """All slabs for a state, or — when on_date is given — only the
        bracket set in force on that date (lookup by date, never "the
        latest row," Spec 12)."""
        stmt = select(PtSlab).where(
            PtSlab.country == country, PtSlab.state == state, PtSlab.deleted_at.is_(None)
        )
        if on_date is not None:
            stmt = stmt.where(
                PtSlab.effective_from <= on_date,
                or_(PtSlab.effective_to.is_(None), PtSlab.effective_to >= on_date),
            )
        return list(self.db.scalars(stmt.order_by(PtSlab.income_min.asc())).all())

    def get_for_income(
        self, country: str, state: str, monthly_income, on_date: date
    ) -> PtSlab | None:
        return self.db.scalar(
            select(PtSlab).where(
                PtSlab.country == country,
                PtSlab.state == state,
                PtSlab.deleted_at.is_(None),
                PtSlab.income_min <= monthly_income,
                or_(PtSlab.income_max.is_(None), PtSlab.income_max >= monthly_income),
                PtSlab.effective_from <= on_date,
                or_(PtSlab.effective_to.is_(None), PtSlab.effective_to >= on_date),
            )
        )

    def list_open_locked(self, country: str, state: str) -> list[PtSlab]:
        """The slabs of `state` that have no end date, locked for the duration of the save."""
        return list(
            self.db.scalars(
                select(PtSlab)
                .where(
                    PtSlab.country == country,
                    PtSlab.state == state,
                    PtSlab.effective_to.is_(None),
                    PtSlab.deleted_at.is_(None),
                )
                .with_for_update()
            ).all()
        )

    def set_effective_to(self, slabs: list[PtSlab], effective_to: date) -> None:
        for slab in slabs:
            slab.effective_to = effective_to
        self.db.flush()

    def create(self, **kwargs) -> PtSlab:
        slab = PtSlab(**kwargs)
        self.db.add(slab)
        self.db.flush()
        return slab


class TaxSlabRepository:
    """RLS: No — government-defined, platform-managed (Spec 7.6)."""

    def __init__(self, db: Session):
        self.db = db

    def list_for(
        self, country: str, financial_year: str, regime: TaxRegime | None = None
    ) -> list[TaxSlab]:
        stmt = select(TaxSlab).where(
            TaxSlab.country == country,
            TaxSlab.financial_year == financial_year,
            TaxSlab.deleted_at.is_(None),
        )
        if regime is not None:
            stmt = stmt.where(TaxSlab.regime == regime)
        return list(
            self.db.scalars(stmt.order_by(TaxSlab.regime.asc(), TaxSlab.min_income.asc())).all()
        )

    def list_in_force(
        self, country: str, financial_year: str, regime: TaxRegime, on_date: date
    ) -> list[TaxSlab]:
        """The brackets of one financial year and regime that are in force on `on_date`."""
        return list(
            self.db.scalars(
                select(TaxSlab)
                .where(
                    TaxSlab.country == country,
                    TaxSlab.financial_year == financial_year,
                    TaxSlab.regime == regime,
                    TaxSlab.effective_from <= on_date,
                    or_(TaxSlab.effective_to.is_(None), TaxSlab.effective_to >= on_date),
                    TaxSlab.deleted_at.is_(None),
                )
                .order_by(TaxSlab.min_income.asc())
            ).all()
        )

    def list_open_locked(
        self, country: str, financial_year: str, regime: TaxRegime
    ) -> list[TaxSlab]:
        """The brackets of `financial_year` and `regime` that have no end date, locked."""
        return list(
            self.db.scalars(
                select(TaxSlab)
                .where(
                    TaxSlab.country == country,
                    TaxSlab.financial_year == financial_year,
                    TaxSlab.regime == regime,
                    TaxSlab.effective_to.is_(None),
                    TaxSlab.deleted_at.is_(None),
                )
                .with_for_update()
            ).all()
        )

    def set_effective_to(self, slabs: list[TaxSlab], effective_to: date) -> None:
        for slab in slabs:
            slab.effective_to = effective_to
        self.db.flush()

    def create(self, **kwargs) -> TaxSlab:
        slab = TaxSlab(**kwargs)
        self.db.add(slab)
        self.db.flush()
        return slab


class GratuityRuleRepository:
    """WP27: a country's end-of-service gratuity rule in force on a date."""

    def __init__(self, db: Session):
        self.db = db

    def get_in_force(self, country: str, on_date: date) -> GratuityRule | None:
        return self.db.scalar(
            select(GratuityRule).where(
                GratuityRule.country == country,
                GratuityRule.deleted_at.is_(None),
                GratuityRule.effective_from <= on_date,
                or_(GratuityRule.effective_to.is_(None), GratuityRule.effective_to >= on_date),
            )
        )


class StatutoryRateRepository:
    """RLS: No — government-defined, platform-managed (5.2)."""

    def __init__(self, db: Session):
        self.db = db

    def list_rates(
        self,
        page_params: PageParams,
        scheme: str | None = None,
        on_date: date | None = None,
        country: str | None = None,
    ) -> tuple[list[StatutoryRate], int, int]:
        stmt = select(StatutoryRate).where(StatutoryRate.deleted_at.is_(None))
        if country is not None:
            stmt = stmt.where(StatutoryRate.country == country)
        if scheme is not None:
            stmt = stmt.where(StatutoryRate.scheme == scheme)
        if on_date is not None:
            stmt = stmt.where(
                StatutoryRate.effective_from <= on_date,
                or_(StatutoryRate.effective_to.is_(None), StatutoryRate.effective_to >= on_date),
            )
        stmt = stmt.order_by(
            StatutoryRate.country.asc(),
            StatutoryRate.scheme.asc(),
            StatutoryRate.effective_from.asc(),
        )
        return paginate(self.db, stmt, page_params)

    def list_in_force(self, country: str, on_date: date) -> list[StatutoryRate]:
        """One row per scheme: the rates of `country` in force on `on_date`."""
        return list(
            self.db.scalars(
                select(StatutoryRate)
                .where(
                    StatutoryRate.country == country,
                    StatutoryRate.deleted_at.is_(None),
                    StatutoryRate.effective_from <= on_date,
                    or_(
                        StatutoryRate.effective_to.is_(None),
                        StatutoryRate.effective_to >= on_date,
                    ),
                )
                .order_by(StatutoryRate.scheme.asc())
            ).all()
        )

    def get_in_force(self, country: str, scheme: str, on_date: date) -> StatutoryRate | None:
        """The one row of `scheme` of `country` in force on `on_date` (rows never overlap)."""
        return self.db.scalar(
            select(StatutoryRate).where(
                StatutoryRate.country == country,
                StatutoryRate.scheme == scheme,
                StatutoryRate.deleted_at.is_(None),
                StatutoryRate.effective_from <= on_date,
                or_(StatutoryRate.effective_to.is_(None), StatutoryRate.effective_to >= on_date),
            )
        )

    def list_for_scheme_locked(self, country: str, scheme: str) -> list[StatutoryRate]:
        """Every row of the scheme in one country, locked until the caller's transaction ends,
        so two simultaneous adds look at the same state one after the other."""
        return list(
            self.db.scalars(
                select(StatutoryRate)
                .where(
                    StatutoryRate.country == country,
                    StatutoryRate.scheme == scheme,
                    StatutoryRate.deleted_at.is_(None),
                )
                .order_by(StatutoryRate.effective_from.asc())
                .with_for_update()
            ).all()
        )

    def create(self, **kwargs) -> StatutoryRate:
        rate = StatutoryRate(**kwargs)
        self.db.add(rate)
        self.db.flush()
        return rate

    def set_effective_to(self, rate: StatutoryRate, effective_to: date) -> None:
        rate.effective_to = effective_to
        self.db.flush()

    def get_by_id(self, rate_id: uuid.UUID) -> StatutoryRate | None:
        return self.db.scalar(
            select(StatutoryRate).where(
                StatutoryRate.id == rate_id,
                StatutoryRate.deleted_at.is_(None),
            )
        )

    def soft_delete(self, rate: StatutoryRate) -> None:
        rate.deleted_at = utcnow()
        self.db.flush()


class PayrollRunRepository:
    def __init__(self, db: Session):
        self.db = db

    def latest_finalized_period(self, company_id: uuid.UUID) -> tuple[int, int] | None:
        """(year, month) of the newest regular run that is approved or paid: the last
        period whose figures are final (package 11, S13)."""
        row = self.db.execute(
            select(PayrollRun.year, PayrollRun.month)
            .where(
                PayrollRun.company_id == company_id,
                PayrollRun.deleted_at.is_(None),
                PayrollRun.run_type == PayrollRunType.regular,
                PayrollRun.status.in_((PayrollRunStatus.approved, PayrollRunStatus.paid)),
            )
            .order_by(PayrollRun.year.desc(), PayrollRun.month.desc())
            .limit(1)
        ).first()
        return (int(row[0]), int(row[1])) if row else None

    def count_with_status(self, company_id: uuid.UUID, status: PayrollRunStatus) -> int:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(PayrollRun)
                .where(
                    PayrollRun.company_id == company_id,
                    PayrollRun.deleted_at.is_(None),
                    PayrollRun.status == status,
                )
            )
            or 0
        )

    def count_in_flight(self, company_id: uuid.UUID) -> int:
        """Runs of the company that are being calculated or wait for approval."""
        return (
            self.db.scalar(
                select(func.count())
                .select_from(PayrollRun)
                .where(
                    PayrollRun.company_id == company_id,
                    PayrollRun.deleted_at.is_(None),
                    PayrollRun.status.in_(
                        [PayrollRunStatus.processing, PayrollRunStatus.pending_approval]
                    ),
                )
            )
            or 0
        )

    def get_by_id(self, run_id: uuid.UUID, company_id: uuid.UUID) -> PayrollRun | None:
        return self.db.scalar(
            select(PayrollRun)
            .options(selectinload(PayrollRun.items))
            .where(
                PayrollRun.id == run_id,
                PayrollRun.company_id == company_id,
                PayrollRun.deleted_at.is_(None),
            )
        )

    def get_by_id_for_update(self, run_id: uuid.UUID, company_id: uuid.UUID) -> PayrollRun | None:
        """Like get_by_id but locks the row, so two approvals or deletes of one run queue up."""
        return self.db.scalar(
            select(PayrollRun)
            .where(
                PayrollRun.id == run_id,
                PayrollRun.company_id == company_id,
                PayrollRun.deleted_at.is_(None),
            )
            .with_for_update()
        )

    def leavers_in_month(self, company_id: uuid.UUID, start: date, end: date) -> list[Employee]:
        """Inactive employees whose approved last working day is in the month (8.2)."""
        from app.modules.hr.models import ResignationStatus

        return list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(False),
                    Employee.resignation_status == ResignationStatus.approved,
                    Employee.last_working_date >= start,
                    Employee.last_working_date <= end,
                )
            ).all()
        )

    def finalized_lop_days(
        self, company_id: uuid.UUID, year: int, month: int
    ) -> dict[uuid.UUID, Decimal]:
        """Package 22 (O47): the loss of pay each employee's item carries in the month's
        approved or paid regular run; empty when the month has none."""
        rows = self.db.execute(
            select(PayrollItem.employee_id, PayrollItem.lop_days)
            .join(PayrollRun, PayrollRun.id == PayrollItem.payroll_run_id)
            .where(
                PayrollRun.company_id == company_id,
                PayrollRun.year == year,
                PayrollRun.month == month,
                PayrollRun.run_type == PayrollRunType.regular,
                PayrollRun.status.in_((PayrollRunStatus.approved, PayrollRunStatus.paid)),
                PayrollRun.deleted_at.is_(None),
                PayrollItem.deleted_at.is_(None),
            )
        ).all()
        return {employee_id: lop for employee_id, lop in rows}

    def get_regular_run(self, company_id: uuid.UUID, month: int, year: int) -> PayrollRun | None:
        return self.db.scalar(
            select(PayrollRun).where(
                PayrollRun.company_id == company_id,
                PayrollRun.month == month,
                PayrollRun.year == year,
                PayrollRun.run_type == PayrollRunType.regular,
                PayrollRun.deleted_at.is_(None),
            )
        )

    def get_by_idempotency_key(
        self, company_id: uuid.UUID, idempotency_key: str
    ) -> PayrollRun | None:
        return self.db.scalar(
            select(PayrollRun).where(
                PayrollRun.company_id == company_id,
                PayrollRun.idempotency_key == idempotency_key,
                PayrollRun.deleted_at.is_(None),
            )
        )

    def list_runs(
        self, company_id: uuid.UUID, page_params: PageParams, status: PayrollRunStatus | None = None
    ) -> tuple[list[PayrollRun], int, int]:
        stmt = (
            select(PayrollRun)
            .where(PayrollRun.company_id == company_id, PayrollRun.deleted_at.is_(None))
            .order_by(PayrollRun.created_at.desc())
        )
        if status is not None:
            stmt = stmt.where(PayrollRun.status == status)
        return paginate(self.db, stmt, page_params)

    def create(self, **kwargs) -> PayrollRun:
        run = PayrollRun(**kwargs)
        self.db.add(run)
        self.db.flush()
        return run

    def update(self, run: PayrollRun, **kwargs) -> PayrollRun:
        for key, value in kwargs.items():
            setattr(run, key, value)
        self.db.flush()
        return run

    def delete(self, run: PayrollRun) -> None:
        self.db.delete(run)
        self.db.flush()


class PayrollItemRepository:
    def __init__(self, db: Session):
        self.db = db

    def delete_for_run(self, run: PayrollRun) -> None:
        """F5: remove a run's items so it can be worked out again in place."""
        for item in list(run.items):
            self.db.delete(item)
        self.db.flush()
        self.db.expire(run, ["items"])

    def released_items_from(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, year: int, month: int
    ) -> list[tuple[int, int, PayrollItem]]:
        """10.2: every month from the given one on that an approved or paid run has already
        paid this employee for, oldest first, with that month's payroll item."""
        rows = self.db.execute(
            select(PayrollRun.year, PayrollRun.month, PayrollItem)
            .join(PayrollItem, PayrollItem.payroll_run_id == PayrollRun.id)
            .where(
                PayrollItem.employee_id == employee_id,
                PayrollItem.company_id == company_id,
                PayrollRun.company_id == company_id,
                PayrollRun.deleted_at.is_(None),
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollRun.year * 12 + PayrollRun.month >= year * 12 + month,
            )
            .order_by(PayrollRun.year.asc(), PayrollRun.month.asc())
        ).all()
        return [(r[0], r[1], r[2]) for r in rows]

    def first_released_month_from(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, year: int, month: int
    ) -> tuple[int, int] | None:
        """The earliest (year, month), from the given month on, that an approved or paid run
        has already paid this employee for; None when there is none."""
        row = self.db.execute(
            select(PayrollRun.year, PayrollRun.month)
            .join(PayrollItem, PayrollItem.payroll_run_id == PayrollRun.id)
            .where(
                PayrollItem.employee_id == employee_id,
                PayrollItem.company_id == company_id,
                PayrollRun.company_id == company_id,
                PayrollRun.deleted_at.is_(None),
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollRun.year * 12 + PayrollRun.month >= year * 12 + month,
            )
            .order_by(PayrollRun.year.asc(), PayrollRun.month.asc())
            .limit(1)
        ).first()
        return (row[0], row[1]) if row else None

    def create(self, **kwargs) -> PayrollItem:
        item = PayrollItem(**kwargs)
        self.db.add(item)
        self.db.flush()
        return item

    def list_by_run_id(self, run_id: uuid.UUID, company_id: uuid.UUID) -> list[PayrollItem]:
        return list(
            self.db.scalars(
                select(PayrollItem).where(
                    PayrollItem.payroll_run_id == run_id,
                    PayrollItem.company_id == company_id,
                    PayrollItem.deleted_at.is_(None),
                )
            ).all()
        )

    def list_by_run_id_for_update(
        self, run_id: uuid.UUID, company_id: uuid.UUID
    ) -> list[PayrollItem]:
        return list(
            self.db.scalars(
                select(PayrollItem)
                .where(
                    PayrollItem.payroll_run_id == run_id,
                    PayrollItem.company_id == company_id,
                    PayrollItem.deleted_at.is_(None),
                )
                .with_for_update()
            ).all()
        )

    def list_by_employee_id(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[PayrollItem]:
        return list(
            self.db.scalars(
                select(PayrollItem)
                .join(PayrollRun, PayrollItem.payroll_run_id == PayrollRun.id)
                .where(
                    PayrollItem.company_id == company_id,
                    PayrollItem.employee_id == employee_id,
                    PayrollRun.status == PayrollRunStatus.approved,
                    PayrollItem.deleted_at.is_(None),
                )
                .order_by(PayrollRun.year.desc(), PayrollRun.month.desc())
            ).all()
        )

    def list_payslips(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        page_params: PageParams,
        *,
        released_only: bool,
        auto_release: bool = True,
        year: int | None = None,
        month: int | None = None,
    ) -> tuple[list[PayrollItem], int, int]:
        """One employee's payslips, newest month first. `released_only` keeps the runs the
        employee may see (approved or paid); HR-level callers pass False."""
        stmt = (
            select(PayrollItem)
            .options(joinedload(PayrollItem.payroll_run))
            .join(PayrollRun, PayrollItem.payroll_run_id == PayrollRun.id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee_id,
                PayrollItem.deleted_at.is_(None),
                PayrollRun.deleted_at.is_(None),
            )
            .order_by(PayrollRun.year.desc(), PayrollRun.month.desc(), PayrollRun.created_at.desc())
        )
        if released_only:
            stmt = stmt.where(
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid])
            )
            # Package 9 Part C: a held payslip is hidden; an untouched one follows the
            # company's setting (shown on finalize, or only once released).
            if auto_release:
                stmt = stmt.where(
                    or_(PayrollItem.payslip_state.is_(None), PayrollItem.payslip_state != "held")
                )
            else:
                stmt = stmt.where(PayrollItem.payslip_state == "released")
        if year is not None:
            stmt = stmt.where(PayrollRun.year == year)
        if month is not None:
            stmt = stmt.where(PayrollRun.month == month)
        return paginate(self.db, stmt, page_params)

    def get_by_id(self, item_id: uuid.UUID, company_id: uuid.UUID) -> PayrollItem | None:
        return self.db.scalar(
            select(PayrollItem)
            .options(joinedload(PayrollItem.payroll_run))
            .where(
                PayrollItem.id == item_id,
                PayrollItem.company_id == company_id,
                PayrollItem.deleted_at.is_(None),
            )
        )

    def find_employee_any_company(self, employee_id: uuid.UUID) -> Employee | None:
        """For the platform super admin only, who is not tied to one company."""
        return self.db.scalar(
            select(Employee).where(Employee.id == employee_id, Employee.deleted_at.is_(None))
        )

    def get_ytd_gross_for_employee(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        start_year: int,
        start_month: int,
        exclude_run_id: uuid.UUID | None = None,
    ) -> Decimal:
        """Sums the taxable gross for the employee across approved/paid runs in the financial
        year that began in month `start_month` of `start_year` (the country's fiscal year, from
        its pack, WP33), excluding the specified run if provided (e.g. current rebuild).
        WP40: an item made before the taxable gross was kept counts its whole gross.
        """
        taxable = func.coalesce(PayrollItem.taxable_gross, PayrollItem.gross_salary)
        stmt = (
            select(func.coalesce(func.sum(taxable), Decimal("0.00")))
            .join(PayrollRun, PayrollItem.payroll_run_id == PayrollRun.id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee_id,
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollItem.deleted_at.is_(None),
                PayrollRun.deleted_at.is_(None),
                or_(
                    and_(PayrollRun.year == start_year, PayrollRun.month >= start_month),
                    and_(PayrollRun.year == start_year + 1, PayrollRun.month < start_month),
                ),
            )
        )
        if exclude_run_id is not None:
            stmt = stmt.where(PayrollItem.payroll_run_id != exclude_run_id)
        result = self.db.scalar(stmt)
        return Decimal(str(result or "0.00"))

    def get_ytd_tds_for_employee(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        start_year: int,
        start_month: int,
        exclude_run_id: uuid.UUID | None = None,
    ) -> Decimal:
        """Sums TDS deducted for the employee across approved/paid runs in the financial year
        that began in month `start_month` of `start_year` (WP33), reading from deductions_json,
        and excluding the specified run if provided.
        """
        stmt = (
            select(PayrollItem.deductions_json)
            .join(PayrollRun, PayrollItem.payroll_run_id == PayrollRun.id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee_id,
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollItem.deleted_at.is_(None),
                PayrollRun.deleted_at.is_(None),
                or_(
                    and_(PayrollRun.year == start_year, PayrollRun.month >= start_month),
                    and_(PayrollRun.year == start_year + 1, PayrollRun.month < start_month),
                ),
            )
        )
        if exclude_run_id is not None:
            stmt = stmt.where(PayrollItem.payroll_run_id != exclude_run_id)

        rows = self.db.scalars(stmt).all()
        total_tds = Decimal("0.00")
        for deductions in rows:
            if isinstance(deductions, list):
                for d in deductions:
                    if isinstance(d, dict) and d.get("code") == TAX_LINE_CODE:
                        total_tds += Decimal(str(d.get("amount", "0.00")))
        return total_tds


class ReimbursementRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, reimbursement_id: uuid.UUID, company_id: uuid.UUID) -> Reimbursement | None:
        return self.db.scalar(
            select(Reimbursement).where(
                Reimbursement.id == reimbursement_id,
                Reimbursement.company_id == company_id,
                Reimbursement.deleted_at.is_(None),
            )
        )

    def get_by_id_for_update(
        self, reimbursement_id: uuid.UUID, company_id: uuid.UUID
    ) -> Reimbursement | None:
        """The claim, row-locked until the caller's transaction ends: two people deciding or
        withdrawing at the same moment are served one after the other."""
        return self.db.scalar(
            select(Reimbursement)
            .where(
                Reimbursement.id == reimbursement_id,
                Reimbursement.company_id == company_id,
                Reimbursement.deleted_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def get_receipt_file(self, company_id: uuid.UUID, file_id: uuid.UUID) -> FileObject | None:
        return self.db.scalar(
            select(FileObject).where(
                FileObject.id == file_id,
                FileObject.company_id == company_id,
                FileObject.deleted_at.is_(None),
            )
        )

    def receipt_in_use(self, company_id: uuid.UUID, file_object_id: uuid.UUID) -> bool:
        """Is the receipt attached to a pending, approved or paid claim?"""
        return (
            self.db.scalar(
                select(Reimbursement.id)
                .where(
                    Reimbursement.company_id == company_id,
                    Reimbursement.file_object_id == file_object_id,
                    Reimbursement.status.in_(OPEN_STATUSES),
                    Reimbursement.deleted_at.is_(None),
                )
                .limit(1)
            )
            is not None
        )

    def open_duplicate_exists(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        expense_date: date,
        claim_type: ReimbursementType,
        amount: Decimal,
    ) -> bool:
        return (
            self.db.scalar(
                select(Reimbursement.id)
                .where(
                    Reimbursement.company_id == company_id,
                    Reimbursement.employee_id == employee_id,
                    Reimbursement.expense_date == expense_date,
                    Reimbursement.type == claim_type,
                    Reimbursement.amount == amount,
                    Reimbursement.status.in_(OPEN_STATUSES),
                    Reimbursement.deleted_at.is_(None),
                )
                .limit(1)
            )
            is not None
        )

    def list_unpaid_approved(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[Reimbursement]:
        return list(
            self.db.scalars(
                select(Reimbursement)
                .where(
                    Reimbursement.company_id == company_id,
                    Reimbursement.employee_id == employee_id,
                    Reimbursement.status == ReimbursementStatus.approved,
                    Reimbursement.added_to_payroll_run_id.is_(None),
                    Reimbursement.deleted_at.is_(None),
                )
                .with_for_update()
            ).all()
        )

    def list_claims(
        self,
        company_id: uuid.UUID,
        page_params: PageParams,
        employee_id: uuid.UUID | None = None,
        employee_ids: list[uuid.UUID] | None = None,
        status: ReimbursementStatus | None = None,
        month: int | None = None,
        year: int | None = None,
    ) -> tuple[list[Reimbursement], int, int]:
        stmt = (
            select(Reimbursement)
            .where(
                Reimbursement.company_id == company_id,
                Reimbursement.deleted_at.is_(None),
            )
            .order_by(Reimbursement.created_at.desc(), Reimbursement.id.desc())
        )

        if employee_id is not None:
            stmt = stmt.where(Reimbursement.employee_id == employee_id)
        elif employee_ids is not None:
            stmt = stmt.where(Reimbursement.employee_id.in_(employee_ids))

        if status is not None:
            stmt = stmt.where(Reimbursement.status == status)
        if month is not None:
            stmt = stmt.where(func.extract("month", Reimbursement.expense_date) == month)
        if year is not None:
            stmt = stmt.where(func.extract("year", Reimbursement.expense_date) == year)

        return paginate(self.db, stmt, page_params)

    def create(self, **kwargs) -> Reimbursement:
        claim = Reimbursement(**kwargs)
        self.db.add(claim)
        self.db.flush()
        return claim

    def update(self, claim: Reimbursement, **kwargs) -> Reimbursement:
        for key, value in kwargs.items():
            setattr(claim, key, value)
        self.db.flush()
        return claim


class EmployeeBankAccountRepository:
    """RLS: Yes (5.8)."""

    def __init__(self, db: Session):
        self.db = db

    def get_active(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, *, lock: bool = False
    ) -> EmployeeBankAccount | None:
        stmt = select(EmployeeBankAccount).where(
            EmployeeBankAccount.employee_id == employee_id,
            EmployeeBankAccount.company_id == company_id,
            EmployeeBankAccount.is_active.is_(True),
            EmployeeBankAccount.deleted_at.is_(None),
        )
        return self.db.scalar(stmt.with_for_update() if lock else stmt)

    def active_by_employee(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, EmployeeBankAccount]:
        rows = self.db.scalars(
            select(EmployeeBankAccount).where(
                EmployeeBankAccount.company_id == company_id,
                EmployeeBankAccount.employee_id.in_(employee_ids),
                EmployeeBankAccount.is_active.is_(True),
                EmployeeBankAccount.deleted_at.is_(None),
            )
        ).all()
        return {row.employee_id: row for row in rows}

    def deactivate(self, account: EmployeeBankAccount, when: datetime) -> None:
        account.is_active = False
        account.deactivated_at = when
        self.db.flush()

    def create(self, **kwargs) -> EmployeeBankAccount:
        account = EmployeeBankAccount(**kwargs)
        self.db.add(account)
        self.db.flush()
        return account


class PayrollRunPaymentRepository:
    """RLS: Yes (5.8). The payment lines of an approved run."""

    def __init__(self, db: Session):
        self.db = db

    def create(self, **kwargs) -> PayrollRunPayment:
        line = PayrollRunPayment(**kwargs)
        self.db.add(line)
        self.db.flush()
        return line

    def employee_codes(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, str]:
        rows = self.db.execute(
            select(Employee.id, Employee.employee_code).where(
                Employee.company_id == company_id, Employee.id.in_(employee_ids)
            )
        ).all()
        return {row[0]: row[1] for row in rows}

    def list_for_run(self, run_id: uuid.UUID, company_id: uuid.UUID) -> list[PayrollRunPayment]:
        return list(
            self.db.scalars(
                select(PayrollRunPayment)
                .where(
                    PayrollRunPayment.payroll_run_id == run_id,
                    PayrollRunPayment.company_id == company_id,
                    PayrollRunPayment.deleted_at.is_(None),
                )
                .order_by(PayrollRunPayment.employee_code.asc(), PayrollRunPayment.id.asc())
            ).all()
        )

    def for_employee(self, run_id: uuid.UUID, employee_id: uuid.UUID) -> PayrollRunPayment | None:
        return self.db.scalar(
            select(PayrollRunPayment).where(
                PayrollRunPayment.payroll_run_id == run_id,
                PayrollRunPayment.employee_id == employee_id,
                PayrollRunPayment.deleted_at.is_(None),
            )
        )

    def delete(self, line: PayrollRunPayment) -> None:
        self.db.delete(line)
        self.db.flush()


class PayrollReadinessRepository:
    """The payroll run gate's checks (phase 8, package 8.1). Queries only; each returns
    (employee id, employee, detail, id of the record behind it) rows for the month. The
    service writes the name in the company's ``locale.name_display`` order."""

    LIMIT = 500

    def __init__(self, db: Session):
        self.db = db

    def pending_leaves(self, company_id: uuid.UUID, start: date, end: date) -> list[tuple]:
        from app.modules.time_leave.models import Leave, LeaveStatus

        rows = self.db.execute(
            select(Leave, Employee)
            .join(Employee, Employee.id == Leave.employee_id)
            .where(
                Leave.company_id == company_id,
                Leave.deleted_at.is_(None),
                Leave.status == LeaveStatus.pending,
                Leave.start_date <= end,
                Leave.end_date >= start,
            )
            .limit(self.LIMIT)
        ).all()
        return [(e.id, e, f"{lv.start_date} to {lv.end_date}", lv.id) for lv, e in rows]

    def pending_regularizations(self, company_id: uuid.UUID, start: date, end: date) -> list[tuple]:
        from app.modules.time_leave.models import (
            Attendance,
            AttendanceRegularizationRequest,
            RegularizationStatus,
        )

        rows = self.db.execute(
            select(Attendance, Employee)
            .join(
                AttendanceRegularizationRequest,
                AttendanceRegularizationRequest.attendance_id == Attendance.id,
            )
            .join(Employee, Employee.id == Attendance.employee_id)
            .where(
                AttendanceRegularizationRequest.company_id == company_id,
                AttendanceRegularizationRequest.status == RegularizationStatus.pending,
                Attendance.date >= start,
                Attendance.date <= end,
            )
            .limit(self.LIMIT)
        ).all()
        return [(e.id, e, str(a.date), a.id) for a, e in rows]

    def unresolved_attendance(self, company_id: uuid.UUID, start: date, end: date) -> list[tuple]:
        from app.modules.time_leave.models import Attendance, AttendanceStatus

        rows = self.db.execute(
            select(Attendance, Employee)
            .join(Employee, Employee.id == Attendance.employee_id)
            .where(
                Attendance.company_id == company_id,
                Attendance.deleted_at.is_(None),
                Attendance.status.in_(
                    [AttendanceStatus.mispunch, AttendanceStatus.pending_regularization]
                ),
                Attendance.date >= start,
                Attendance.date <= end,
            )
            .limit(self.LIMIT)
        ).all()
        return [(e.id, e, f"{a.date}: {a.status.value}", a.id) for a, e in rows]

    def attendance_not_settled(self, company_id: uuid.UUID, start: date) -> bool:
        from app.modules.time_leave.models import AttendancePolicy, AttendanceSettlement

        has_policy = self.db.scalar(
            select(AttendancePolicy.id)
            .where(AttendancePolicy.company_id == company_id, AttendancePolicy.deleted_at.is_(None))
            .limit(1)
        )
        if has_policy is None:
            return False
        settled = self.db.scalar(
            select(AttendanceSettlement.id).where(
                AttendanceSettlement.company_id == company_id,
                AttendanceSettlement.month == start,
                AttendanceSettlement.deleted_at.is_(None),
            )
        )
        return settled is None

    def pending_reimbursements(self, company_id: uuid.UUID, end: date) -> list[tuple]:
        rows = self.db.execute(
            select(Reimbursement, Employee)
            .join(Employee, Employee.id == Reimbursement.employee_id)
            .where(
                Reimbursement.company_id == company_id,
                Reimbursement.deleted_at.is_(None),
                Reimbursement.status == ReimbursementStatus.pending,
                Reimbursement.expense_date <= end,
            )
            .limit(self.LIMIT)
        ).all()
        return [(e.id, e, f"{r.expense_date}: {r.amount}", r.id) for r, e in rows]

    def exits_without_fnf(self, company_id: uuid.UUID, start: date, end: date) -> list[tuple]:
        from app.modules.hr.models import ResignationStatus

        rows = self.db.scalars(
            select(Employee)
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.resignation_status == ResignationStatus.approved,
                Employee.last_working_date >= start,
                Employee.last_working_date <= end,
                Employee.fnf_settled_at.is_(None),
            )
            .limit(self.LIMIT)
        ).all()
        return [(e.id, e, f"last day {e.last_working_date}", e.id) for e in rows]

    def missing_salary(self, company_id: uuid.UUID, start: date, end: date) -> list[tuple]:
        has_salary = (
            select(EmployeeSalary.id)
            .where(
                EmployeeSalary.employee_id == Employee.id,
                EmployeeSalary.deleted_at.is_(None),
                EmployeeSalary.effective_from <= end,
                or_(EmployeeSalary.effective_to.is_(None), EmployeeSalary.effective_to >= start),
            )
            .exists()
        )
        rows = self.db.scalars(
            select(Employee)
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.hire_date <= end,
                or_(Employee.last_working_date.is_(None), Employee.last_working_date >= start),
                or_(Employee.is_active.is_(True), Employee.last_working_date >= start),
                # Contract staff and freelancers are paid by the hour, not by a salary.
                Employee.employment_type.not_in(
                    [EmploymentType.contract, EmploymentType.freelancer]
                ),
                ~has_salary,
            )
            .limit(self.LIMIT)
        ).all()
        return [(e.id, e, "no salary", e.id) for e in rows]

    def _payable(self, company_id: uuid.UUID, start: date, end: date) -> list[Any]:
        """Who a run for the month pays: employed in the month, salaried."""
        return [
            Employee.company_id == company_id,
            Employee.deleted_at.is_(None),
            Employee.hire_date <= end,
            or_(Employee.last_working_date.is_(None), Employee.last_working_date >= start),
            or_(Employee.is_active.is_(True), Employee.last_working_date >= start),
            Employee.employment_type.not_in([EmploymentType.contract, EmploymentType.freelancer]),
        ]

    def missing_bank_details(self, company_id: uuid.UUID, start: date, end: date) -> list[tuple]:
        """Package 5: payable people with no active bank account to pay into."""
        has_account = (
            select(EmployeeBankAccount.id)
            .where(
                EmployeeBankAccount.employee_id == Employee.id,
                EmployeeBankAccount.is_active.is_(True),
            )
            .exists()
        )
        rows = self.db.scalars(
            select(Employee)
            .where(*self._payable(company_id, start, end), ~has_account)
            .limit(self.LIMIT)
        ).all()
        return [(e.id, e, "no bank account", e.id) for e in rows]

    def open_runs(self, company_id: uuid.UUID, month: int, year: int) -> list[PayrollRun]:
        """Package 5: earlier runs for the same month that are not approved or paid."""
        return list(
            self.db.scalars(
                select(PayrollRun).where(
                    PayrollRun.company_id == company_id,
                    PayrollRun.deleted_at.is_(None),
                    PayrollRun.month == month,
                    PayrollRun.year == year,
                    PayrollRun.status.not_in([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                )
            ).all()
        )

    def employees(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, Employee]:
        if not ids:
            return {}
        rows = self.db.scalars(
            select(Employee).where(Employee.company_id == company_id, Employee.id.in_(ids))
        ).all()
        return {e.id: e for e in rows}


class PayrollRunValidationRepository:
    """Package 5: the run gate's validation log. Queries only; never commits."""

    def __init__(self, db: Session):
        self.db = db

    def for_period(
        self, company_id: uuid.UUID, year: int, month: int, run_type: str
    ) -> list[PayrollRunValidation]:
        return list(
            self.db.scalars(
                select(PayrollRunValidation)
                .where(
                    PayrollRunValidation.company_id == company_id,
                    PayrollRunValidation.period_year == year,
                    PayrollRunValidation.period_month == month,
                    PayrollRunValidation.run_type == run_type,
                    PayrollRunValidation.deleted_at.is_(None),
                )
                .order_by(
                    PayrollRunValidation.severity.asc(),
                    PayrollRunValidation.code.asc(),
                    PayrollRunValidation.message.asc(),
                )
            ).all()
        )

    def get(self, company_id: uuid.UUID, validation_id: uuid.UUID) -> PayrollRunValidation | None:
        return self.db.scalar(
            select(PayrollRunValidation).where(
                PayrollRunValidation.id == validation_id,
                PayrollRunValidation.company_id == company_id,
                PayrollRunValidation.deleted_at.is_(None),
            )
        )

    def add(self, row: PayrollRunValidation) -> None:
        self.db.add(row)

    def delete(self, row: PayrollRunValidation) -> None:
        self.db.delete(row)

    def flush(self) -> None:
        self.db.flush()


class PayrollAdjustmentRepository:
    """One-off pay lines (phase 8, package 8.3). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def add(self, row: PayrollAdjustment) -> None:
        self.db.add(row)
        self.db.flush()

    def get(self, company_id: uuid.UUID, adjustment_id: uuid.UUID) -> PayrollAdjustment | None:
        return self.db.scalar(
            select(PayrollAdjustment).where(
                PayrollAdjustment.id == adjustment_id,
                PayrollAdjustment.company_id == company_id,
                PayrollAdjustment.deleted_at.is_(None),
            )
        )

    def list_month(
        self, company_id: uuid.UUID, month: date, employee_id: uuid.UUID | None = None
    ) -> list[PayrollAdjustment]:
        stmt = select(PayrollAdjustment).where(
            PayrollAdjustment.company_id == company_id,
            PayrollAdjustment.month == month,
            PayrollAdjustment.deleted_at.is_(None),
        )
        if employee_id is not None:
            stmt = stmt.where(PayrollAdjustment.employee_id == employee_id)
        return list(self.db.scalars(stmt.order_by(PayrollAdjustment.created_at)).all())

    def pending_for(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, month: date
    ) -> list[PayrollAdjustment]:
        return list(
            self.db.scalars(
                select(PayrollAdjustment)
                .where(
                    PayrollAdjustment.company_id == company_id,
                    PayrollAdjustment.employee_id == employee_id,
                    PayrollAdjustment.month == month,
                    PayrollAdjustment.status == "pending",
                    PayrollAdjustment.deleted_at.is_(None),
                )
                .order_by(PayrollAdjustment.created_at)
                .with_for_update()
            ).all()
        )

    def for_run(self, run_id: uuid.UUID) -> list[PayrollAdjustment]:
        return list(
            self.db.scalars(
                select(PayrollAdjustment).where(
                    PayrollAdjustment.payroll_run_id == run_id,
                    PayrollAdjustment.deleted_at.is_(None),
                )
            ).all()
        )

    def delete(self, row: PayrollAdjustment) -> None:
        self.db.delete(row)

    def leave_balance(self, balance_id: uuid.UUID) -> Any:
        from app.modules.time_leave.models import LeaveBalance

        return self.db.get(LeaveBalance, balance_id, with_for_update=True)

    def settled_lop_delta(self, item_id: uuid.UUID) -> Decimal:
        """Loss-of-pay days already corrected for a paid item: lines taken into a run, and
        lines HR dismissed (8.7)."""
        total = self.db.scalar(
            select(func.coalesce(func.sum(PayrollAdjustment.lop_delta), 0)).where(
                PayrollAdjustment.source_item_id == item_id,
                PayrollAdjustment.status.in_(["included", "dismissed"]),
                PayrollAdjustment.deleted_at.is_(None),
            )
        )
        return Decimal(total or 0)

    def pending_autos(
        self, company_id: uuid.UUID, auto_source: str, month: date
    ) -> list[PayrollAdjustment]:
        """Every pending line the system made from ``auto_source`` for one month."""
        return list(
            self.db.scalars(
                select(PayrollAdjustment).where(
                    PayrollAdjustment.company_id == company_id,
                    PayrollAdjustment.auto_source == auto_source,
                    PayrollAdjustment.status == "pending",
                    PayrollAdjustment.month == month,
                    PayrollAdjustment.deleted_at.is_(None),
                )
            )
        )

    def pending_auto(
        self,
        company_id: uuid.UUID,
        auto_source: str,
        *,
        source_item_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
        month: date | None = None,
    ) -> PayrollAdjustment | None:
        stmt = select(PayrollAdjustment).where(
            PayrollAdjustment.company_id == company_id,
            PayrollAdjustment.auto_source == auto_source,
            PayrollAdjustment.status == "pending",
            PayrollAdjustment.deleted_at.is_(None),
        )
        if source_item_id is not None:
            stmt = stmt.where(PayrollAdjustment.source_item_id == source_item_id)
        if employee_id is not None:
            stmt = stmt.where(PayrollAdjustment.employee_id == employee_id)
        if month is not None:
            stmt = stmt.where(PayrollAdjustment.month == month)
        return self.db.scalar(stmt.with_for_update())

    def dismissed_auto(
        self, company_id: uuid.UUID, auto_source: str, employee_id: uuid.UUID, month: date
    ) -> bool:
        return (
            self.db.scalar(
                select(PayrollAdjustment.id)
                .where(
                    PayrollAdjustment.company_id == company_id,
                    PayrollAdjustment.auto_source == auto_source,
                    PayrollAdjustment.employee_id == employee_id,
                    PayrollAdjustment.month == month,
                    PayrollAdjustment.status.in_(["dismissed", "included"]),
                    PayrollAdjustment.deleted_at.is_(None),
                )
                .limit(1)
            )
            is not None
        )

    def unpaid_encashments(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> list[tuple]:
        """(balance, days still to pay): encashed year-end days not paid and not already in
        a run that waits for approval."""
        from app.modules.time_leave.models import LeaveBalance

        balances = self.db.scalars(
            select(LeaveBalance)
            .where(
                LeaveBalance.company_id == company_id,
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.deleted_at.is_(None),
                LeaveBalance.encashed > LeaveBalance.encashed_paid,
            )
            .with_for_update()
        ).all()
        out = []
        for balance in balances:
            in_runs = self.db.scalar(
                select(func.coalesce(func.sum(PayrollAdjustment.days), 0)).where(
                    PayrollAdjustment.leave_balance_id == balance.id,
                    PayrollAdjustment.status == "included",
                    PayrollAdjustment.deleted_at.is_(None),
                )
            )
            days = balance.encashed - balance.encashed_paid - Decimal(in_runs or 0)
            if days > 0:
                out.append((balance, days))
        return out


class PayrollHoldRepository:
    """Salary holds (phase 8, package 8.4). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def add(self, row: PayrollHold) -> None:
        self.db.add(row)
        self.db.flush()

    def get(self, company_id: uuid.UUID, hold_id: uuid.UUID) -> PayrollHold | None:
        return self.db.scalar(
            select(PayrollHold).where(
                PayrollHold.id == hold_id,
                PayrollHold.company_id == company_id,
                PayrollHold.deleted_at.is_(None),
            )
        )

    def list_month(self, company_id: uuid.UUID, month: date) -> list[PayrollHold]:
        return list(
            self.db.scalars(
                select(PayrollHold)
                .where(
                    PayrollHold.company_id == company_id,
                    PayrollHold.month == month,
                    PayrollHold.deleted_at.is_(None),
                )
                .order_by(PayrollHold.created_at)
            ).all()
        )

    def find(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, month: date
    ) -> PayrollHold | None:
        return self.db.scalar(
            select(PayrollHold).where(
                PayrollHold.company_id == company_id,
                PayrollHold.employee_id == employee_id,
                PayrollHold.month == month,
                PayrollHold.deleted_at.is_(None),
            )
        )

    def items_for(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, year: int, month: int
    ) -> list[tuple[PayrollItem, PayrollRun]]:
        """The employee's items in the month's runs (any status)."""
        rows = self.db.execute(
            select(PayrollItem, PayrollRun)
            .join(PayrollRun, PayrollRun.id == PayrollItem.payroll_run_id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee_id,
                PayrollItem.deleted_at.is_(None),
                PayrollRun.deleted_at.is_(None),
                PayrollRun.month == month,
                PayrollRun.year == year,
            )
            .with_for_update(of=PayrollItem)
        ).all()
        return [(i, r) for i, r in rows]


class StatutoryOverrideRepository:
    """Per-employee statutory overrides (phase 8, package 8.5). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> EmployeeStatutoryOverride | None:
        return self.db.scalar(
            select(EmployeeStatutoryOverride).where(
                EmployeeStatutoryOverride.company_id == company_id,
                EmployeeStatutoryOverride.employee_id == employee_id,
                EmployeeStatutoryOverride.deleted_at.is_(None),
            )
        )

    def list_all(self, company_id: uuid.UUID) -> list[EmployeeStatutoryOverride]:
        return list(
            self.db.scalars(
                select(EmployeeStatutoryOverride)
                .where(
                    EmployeeStatutoryOverride.company_id == company_id,
                    EmployeeStatutoryOverride.deleted_at.is_(None),
                )
                .order_by(EmployeeStatutoryOverride.created_at)
            ).all()
        )

    def add(self, row: EmployeeStatutoryOverride) -> None:
        self.db.add(row)
        self.db.flush()

    def delete(self, row: EmployeeStatutoryOverride) -> None:
        self.db.delete(row)
        self.db.flush()


class OvertimePolicyRepository:
    """Overtime policies (phase 8, package 8.8). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def list_policies(self, company_id: uuid.UUID) -> list[OvertimePolicy]:
        return list(
            self.db.scalars(
                select(OvertimePolicy)
                .where(OvertimePolicy.company_id == company_id, OvertimePolicy.deleted_at.is_(None))
                .order_by(
                    OvertimePolicy.group_id.is_(None),
                    OvertimePolicy.priority,
                    func.lower(OvertimePolicy.name),
                )
            ).all()
        )

    def get(self, company_id: uuid.UUID, policy_id: uuid.UUID) -> OvertimePolicy | None:
        return self.db.scalar(
            select(OvertimePolicy).where(
                OvertimePolicy.id == policy_id,
                OvertimePolicy.company_id == company_id,
                OvertimePolicy.deleted_at.is_(None),
            )
        )

    def add(self, row: OvertimePolicy) -> None:
        self.db.add(row)
        self.db.flush()

    def overtime_hours(
        self, company_id: uuid.UUID, start: date, end: date
    ) -> dict[uuid.UUID, Decimal]:
        """Approved overtime hours per employee in the month (project time entries)."""
        from app.modules.projects.models import TimeEntry

        rows = self.db.execute(
            select(TimeEntry.employee_id, func.sum(TimeEntry.hours))
            .where(
                TimeEntry.company_id == company_id,
                TimeEntry.is_overtime.is_(True),
                TimeEntry.status == "approved",
                TimeEntry.date >= start,
                TimeEntry.date <= end,
            )
            .group_by(TimeEntry.employee_id)
        ).all()
        return {emp_id: Decimal(str(hours)) for emp_id, hours in rows if hours}


class RaiseRepository:
    """Raise proposals (phase 9, package 9.1). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def add(self, row: SalaryRevisionProposal) -> None:
        self.db.add(row)
        self.db.flush()

    def get(
        self, company_id: uuid.UUID, proposal_id: uuid.UUID, *, lock: bool = False
    ) -> SalaryRevisionProposal | None:
        stmt = select(SalaryRevisionProposal).where(
            SalaryRevisionProposal.company_id == company_id,
            SalaryRevisionProposal.id == proposal_id,
            SalaryRevisionProposal.deleted_at.is_(None),
        )
        if lock:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def pending_for(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> SalaryRevisionProposal | None:
        return self.db.scalar(
            select(SalaryRevisionProposal).where(
                SalaryRevisionProposal.company_id == company_id,
                SalaryRevisionProposal.employee_id == employee_id,
                SalaryRevisionProposal.status == "pending",
                SalaryRevisionProposal.deleted_at.is_(None),
            )
        )

    def list_proposals(
        self,
        company_id: uuid.UUID,
        *,
        employee_ids: list[uuid.UUID] | None,
        status: str | None,
    ) -> list[SalaryRevisionProposal]:
        stmt = select(SalaryRevisionProposal).where(
            SalaryRevisionProposal.company_id == company_id,
            SalaryRevisionProposal.deleted_at.is_(None),
        )
        if employee_ids is not None:
            stmt = stmt.where(SalaryRevisionProposal.employee_id.in_(employee_ids))
        if status is not None:
            stmt = stmt.where(SalaryRevisionProposal.status == status)
        return list(
            self.db.scalars(
                stmt.order_by(
                    SalaryRevisionProposal.created_at.desc(), SalaryRevisionProposal.id
                ).limit(500)
            ).all()
        )

    def direct_report_ids(self, company_id: uuid.UUID, manager_id: uuid.UUID) -> list[uuid.UUID]:
        from app.modules.hr.models import Employee

        return list(
            self.db.scalars(
                select(Employee.id).where(
                    Employee.company_id == company_id,
                    Employee.reporting_manager_id == manager_id,
                )
            ).all()
        )

    def summary(self, company_id: uuid.UUID, summary_id: uuid.UUID) -> Any:
        from app.modules.performance.models import PerformanceSummary

        return self.db.scalar(
            select(PerformanceSummary).where(
                PerformanceSummary.company_id == company_id,
                PerformanceSummary.id == summary_id,
            )
        )


class DocumentTemplateRepository:
    """Payslip and payroll letter templates (``document_templates``). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def all(self, company_id: uuid.UUID) -> list[DocumentTemplate]:
        return list(
            self.db.scalars(
                select(DocumentTemplate).where(
                    DocumentTemplate.company_id == company_id,
                    DocumentTemplate.deleted_at.is_(None),
                )
            )
        )

    def get(self, company_id: uuid.UUID, kind: str, layout: str) -> DocumentTemplate | None:
        return self.db.scalar(
            select(DocumentTemplate).where(
                DocumentTemplate.company_id == company_id,
                DocumentTemplate.kind == kind,
                DocumentTemplate.layout == layout,
                DocumentTemplate.deleted_at.is_(None),
            )
        )

    def get_default(self, company_id: uuid.UUID, kind: str) -> DocumentTemplate | None:
        return self.db.scalar(
            select(DocumentTemplate).where(
                DocumentTemplate.company_id == company_id,
                DocumentTemplate.kind == kind,
                DocumentTemplate.is_default.is_(True),
                DocumentTemplate.deleted_at.is_(None),
            )
        )

    def component_names(self, company_id: uuid.UUID, limit: int = 8) -> list[tuple[str, str, str]]:
        """The company's own salary components (code, name, type), each code once, for
        the template preview's sample payslip (package 19, S54)."""
        rows = self.db.execute(
            select(SalaryComponent.code, SalaryComponent.name, SalaryComponent.type)
            .where(
                SalaryComponent.company_id == company_id,
                SalaryComponent.deleted_at.is_(None),
                SalaryComponent.type != SalaryComponentType.employer_contribution,
            )
            .order_by(SalaryComponent.type, SalaryComponent.code, SalaryComponent.name)
        ).all()
        seen: set[str] = set()
        out: list[tuple[str, str, str]] = []
        for code, name, kind in rows:
            if code not in seen:
                seen.add(code)
                out.append((code, name, kind.value))
        return out[: limit * 2]

    def add(self, row: DocumentTemplate) -> None:
        self.db.add(row)
        self.db.flush()

    def flush(self) -> None:
        self.db.flush()

    def delete(self, row: DocumentTemplate) -> None:
        self.db.delete(row)
        self.db.flush()


def year_to_date_items(
    db: Session,
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    period_start: tuple[int, int],
    period_end: tuple[int, int],
    include_run_id: uuid.UUID | None,
) -> list[PayrollItem]:
    """The employee's payroll items from runs dated between ``period_start`` and
    ``period_end`` (year, month; both included) that are approved or paid, plus the run
    ``include_run_id`` whatever its state (the payslip being drawn). Regular and off-cycle
    runs both count: an off-cycle payment is still pay received this year."""
    start_key = period_start[0] * 12 + period_start[1]
    end_key = period_end[0] * 12 + period_end[1]
    month_key = PayrollRun.year * 12 + PayrollRun.month
    status_ok: ColumnElement[bool] = PayrollRun.status.in_(
        [PayrollRunStatus.approved, PayrollRunStatus.paid]
    )
    if include_run_id is not None:
        status_ok = or_(status_ok, PayrollRun.id == include_run_id)
    return list(
        db.scalars(
            select(PayrollItem)
            .join(PayrollRun, PayrollRun.id == PayrollItem.payroll_run_id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee_id,
                PayrollRun.company_id == company_id,
                PayrollRun.deleted_at.is_(None),
                month_key >= start_key,
                month_key <= end_key,
                status_ok,
            )
        )
    )


def bonus_adjustments(
    db: Session, company_id: uuid.UUID, employee_id: uuid.UUID
) -> list[PayrollAdjustment]:
    """The employee's one-off bonus lines, newest month first."""
    return list(
        db.scalars(
            select(PayrollAdjustment)
            .where(
                PayrollAdjustment.company_id == company_id,
                PayrollAdjustment.employee_id == employee_id,
                PayrollAdjustment.category == "bonus",
                PayrollAdjustment.deleted_at.is_(None),
            )
            .order_by(PayrollAdjustment.month.desc(), PayrollAdjustment.created_at.desc())
        )
    )


def salary_rows(db: Session, company_id: uuid.UUID, employee_id: uuid.UUID) -> list[EmployeeSalary]:
    """Every salary row of the employee, oldest first (each revision appends one)."""
    return list(
        db.scalars(
            select(EmployeeSalary)
            .where(
                EmployeeSalary.company_id == company_id,
                EmployeeSalary.employee_id == employee_id,
                EmployeeSalary.deleted_at.is_(None),
            )
            .order_by(EmployeeSalary.effective_from, EmployeeSalary.created_at)
        )
    )


class PaymentBatchRepository:
    """Package 9 Part B. Queries only; the service decides and commits."""

    def __init__(self, db: Session):
        self.db = db

    def run(self, company_id: uuid.UUID, run_id: uuid.UUID) -> PayrollRun | None:
        return self.db.scalar(
            select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.company_id == company_id)
        )

    def config(self, company_id: uuid.UUID) -> StatutoryConfig | None:
        return self.db.scalar(
            select(StatutoryConfig).where(StatutoryConfig.company_id == company_id)
        )

    def lines(self, company_id: uuid.UUID, run_id: uuid.UUID) -> list[PayrollRunPayment]:
        return list(
            self.db.scalars(
                select(PayrollRunPayment)
                .where(
                    PayrollRunPayment.company_id == company_id,
                    PayrollRunPayment.payroll_run_id == run_id,
                )
                .order_by(PayrollRunPayment.employee_code)
            )
        )

    def items(self, company_id: uuid.UUID, run_id: uuid.UUID) -> list[PayrollItem]:
        return list(
            self.db.scalars(
                select(PayrollItem).where(
                    PayrollItem.company_id == company_id, PayrollItem.payroll_run_id == run_id
                )
            )
        )

    def batches(self, company_id: uuid.UUID, run_id: uuid.UUID) -> list[PayrollPaymentBatch]:
        return list(
            self.db.scalars(
                select(PayrollPaymentBatch)
                .where(
                    PayrollPaymentBatch.company_id == company_id,
                    PayrollPaymentBatch.payroll_run_id == run_id,
                    PayrollPaymentBatch.deleted_at.is_(None),
                )
                .order_by(PayrollPaymentBatch.created_at, PayrollPaymentBatch.name)
            )
        )

    def get(
        self, company_id: uuid.UUID, run_id: uuid.UUID, batch_id: uuid.UUID
    ) -> PayrollPaymentBatch | None:
        return self.db.scalar(
            select(PayrollPaymentBatch).where(
                PayrollPaymentBatch.id == batch_id,
                PayrollPaymentBatch.company_id == company_id,
                PayrollPaymentBatch.payroll_run_id == run_id,
                PayrollPaymentBatch.deleted_at.is_(None),
            )
        )

    def first_paid(self, company_id: uuid.UUID, run_id: uuid.UUID) -> PayrollPaymentBatch | None:
        """The first batch of a run marked paid, if any (it closes the unlock window)."""
        return self.db.scalar(
            select(PayrollPaymentBatch)
            .where(
                PayrollPaymentBatch.company_id == company_id,
                PayrollPaymentBatch.payroll_run_id == run_id,
                PayrollPaymentBatch.status == "paid",
                PayrollPaymentBatch.deleted_at.is_(None),
            )
            .order_by(PayrollPaymentBatch.marked_paid_at)
            .limit(1)
        )

    def employees(self, company_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, Employee]:
        if not ids:
            return {}
        rows = self.db.scalars(
            select(Employee).where(Employee.company_id == company_id, Employee.id.in_(ids))
        )
        return {e.id: e for e in rows}

    def add(self, row: PayrollPaymentBatch) -> None:
        self.db.add(row)
        self.db.flush()

    def delete(self, row: PayrollPaymentBatch) -> None:
        self.db.delete(row)
        self.db.flush()


class PayslipReleaseRepository:
    """Package 9 Part C (P53): the payslips of one run, with the names the list shows.
    Queries only; never commits."""

    def __init__(self, db: Session):
        self.db = db

    def rows(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
        *,
        department_id: uuid.UUID | None = None,
        location_id: uuid.UUID | None = None,
        search: str | None = None,
    ) -> list[tuple[PayrollItem, Employee, str | None, str | None]]:
        from app.modules.hr.models import Department
        from app.modules.identity.models import CompanyLocation

        stmt = (
            select(PayrollItem, Employee, Department.name, CompanyLocation.name)
            .join(Employee, Employee.id == PayrollItem.employee_id)
            .outerjoin(Department, Department.id == Employee.department_id)
            .outerjoin(CompanyLocation, CompanyLocation.id == Employee.location_id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.payroll_run_id == run_id,
                PayrollItem.deleted_at.is_(None),
                Employee.company_id == company_id,
            )
            .order_by(Employee.employee_code)
        )
        if department_id is not None:
            stmt = stmt.where(Employee.department_id == department_id)
        if location_id is not None:
            stmt = stmt.where(Employee.location_id == location_id)
        if search:
            like = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            stmt = stmt.where(
                or_(
                    Employee.employee_code.ilike(like, escape="\\"),
                    Employee.first_name.ilike(like, escape="\\"),
                    Employee.last_name.ilike(like, escape="\\"),
                )
            )
        return [(r[0], r[1], r[2], r[3]) for r in self.db.execute(stmt).all()]

    def items(
        self, company_id: uuid.UUID, run_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> list[PayrollItem]:
        if not employee_ids:
            return []
        return list(
            self.db.scalars(
                select(PayrollItem).where(
                    PayrollItem.company_id == company_id,
                    PayrollItem.payroll_run_id == run_id,
                    PayrollItem.employee_id.in_(employee_ids),
                    PayrollItem.deleted_at.is_(None),
                )
            )
        )

    def first_released(self, company_id: uuid.UUID, run_id: uuid.UUID) -> PayrollItem | None:
        """Any payslip of the run that was ever released by hand (B C2)."""
        return self.db.scalar(
            select(PayrollItem)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.payroll_run_id == run_id,
                PayrollItem.payslip_released_at.is_not(None),
                PayrollItem.deleted_at.is_(None),
            )
            .limit(1)
        )


class MyPayRepository:
    """Package 9 Part F: one employee's own payroll rows. Every query takes the employee's
    id from the caller's own record; never another employee's. Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def finalized_items(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[tuple[PayrollItem, PayrollRun]]:
        rows = self.db.execute(
            select(PayrollItem, PayrollRun)
            .join(PayrollRun, PayrollRun.id == PayrollItem.payroll_run_id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.employee_id == employee_id,
                PayrollItem.deleted_at.is_(None),
                PayrollRun.deleted_at.is_(None),
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
            )
            .order_by(PayrollRun.year.desc(), PayrollRun.month.desc())
        ).all()
        return [(r[0], r[1]) for r in rows]

    def recoveries(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[PayrollDeductionRecovery]:
        return list(
            self.db.scalars(
                select(PayrollDeductionRecovery)
                .where(
                    PayrollDeductionRecovery.company_id == company_id,
                    PayrollDeductionRecovery.employee_id == employee_id,
                )
                .order_by(PayrollDeductionRecovery.created_at)
            )
        )

    def instalments(
        self, company_id: uuid.UUID, recovery_ids: list[uuid.UUID]
    ) -> list[tuple[PayrollAdjustment, PayrollRun]]:
        if not recovery_ids:
            return []
        rows = self.db.execute(
            select(PayrollAdjustment, PayrollRun)
            .join(PayrollRun, PayrollRun.id == PayrollAdjustment.payroll_run_id)
            .where(
                PayrollAdjustment.company_id == company_id,
                PayrollAdjustment.recovery_id.in_(recovery_ids),
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollRun.deleted_at.is_(None),
            )
            .order_by(PayrollAdjustment.month)
        ).all()
        return [(r[0], r[1]) for r in rows]


class PayrollDashboardRepository:
    """Package 9 Part E: the reads behind the payroll dashboard. Every employee-level query
    takes the same department/location filter, so every figure respects it. Never commits."""

    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _emp_filter(
        stmt: Any, department_id: uuid.UUID | None, location_id: uuid.UUID | None
    ) -> Any:
        if department_id is not None:
            stmt = stmt.where(Employee.department_id == department_id)
        if location_id is not None:
            stmt = stmt.where(Employee.location_id == location_id)
        return stmt

    def run(self, company_id: uuid.UUID, run_id: uuid.UUID | None) -> PayrollRun | None:
        stmt = select(PayrollRun).where(
            PayrollRun.company_id == company_id, PayrollRun.deleted_at.is_(None)
        )
        if run_id is not None:
            return self.db.scalar(stmt.where(PayrollRun.id == run_id))
        return self.db.scalar(
            stmt.where(PayrollRun.run_type == PayrollRunType.regular)
            .order_by(PayrollRun.year.desc(), PayrollRun.month.desc(), PayrollRun.created_at.desc())
            .limit(1)
        )

    def recent_runs(self, company_id: uuid.UUID, year: int, month: int, n: int) -> list[PayrollRun]:
        return list(
            self.db.scalars(
                select(PayrollRun)
                .where(
                    PayrollRun.company_id == company_id,
                    PayrollRun.deleted_at.is_(None),
                    PayrollRun.run_type == PayrollRunType.regular,
                    (PayrollRun.year * 100 + PayrollRun.month) <= year * 100 + month,
                )
                .order_by(PayrollRun.year.desc(), PayrollRun.month.desc())
                .limit(n)
            )
        )

    def items(
        self,
        company_id: uuid.UUID,
        run_ids: list[uuid.UUID],
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
    ) -> list[tuple[PayrollItem, Employee, str | None, str | None]]:
        from app.modules.hr.models import Department
        from app.modules.identity.models import CompanyLocation

        if not run_ids:
            return []
        stmt = (
            select(PayrollItem, Employee, Department.name, CompanyLocation.name)
            .join(Employee, Employee.id == PayrollItem.employee_id)
            .outerjoin(Department, Department.id == Employee.department_id)
            .outerjoin(CompanyLocation, CompanyLocation.id == Employee.location_id)
            .where(
                PayrollItem.company_id == company_id,
                PayrollItem.payroll_run_id.in_(run_ids),
                PayrollItem.deleted_at.is_(None),
            )
            .order_by(Employee.employee_code)
        )
        stmt = self._emp_filter(stmt, department_id, location_id)
        return [(r[0], r[1], r[2], r[3]) for r in self.db.execute(stmt).all()]

    def employees(
        self,
        company_id: uuid.UUID,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
    ) -> list[Employee]:
        stmt = select(Employee).where(
            Employee.company_id == company_id, Employee.deleted_at.is_(None)
        )
        return list(self.db.scalars(self._emp_filter(stmt, department_id, location_id)))

    def pending_claims(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> int:
        if not ids:
            return 0
        return int(
            self.db.scalar(
                select(func.count())
                .select_from(Reimbursement)
                .where(
                    Reimbursement.company_id == company_id,
                    Reimbursement.status == ReimbursementStatus.pending,
                    Reimbursement.employee_id.in_(ids),
                    Reimbursement.deleted_at.is_(None),
                )
            )
            or 0
        )

    def holds(self, company_id: uuid.UUID, month: date, ids: set[uuid.UUID]) -> int:
        if not ids:
            return 0
        return int(
            self.db.scalar(
                select(func.count())
                .select_from(PayrollHold)
                .where(
                    PayrollHold.company_id == company_id,
                    PayrollHold.month == month,
                    PayrollHold.released_at.is_(None),
                    PayrollHold.deleted_at.is_(None),
                    PayrollHold.employee_id.in_(ids),
                )
            )
            or 0
        )
