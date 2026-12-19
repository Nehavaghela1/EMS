"""Database queries for the six-step pay run (package 8).

Queries only: no business rules, no HTTP, never commits (Spec 6.7). Every read
filters on company_id explicitly as well as relying on RLS.
"""

import uuid
from datetime import date

from sqlalchemy import extract, select
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.payroll.models import (
    PayrollAdjustment,
    PayrollBonus,
    PayrollDeductionRecovery,
    PayrollItem,
    PayrollLopReversal,
    PayrollLopSummary,
    PayrollRun,
    PayrollRunStatus,
    PayrollRunStep,
    PayrollRunType,
    StatutoryConfig,
)


class PayrunStepsRepository:
    def __init__(self, db: Session):
        self.db = db

    # Generic -----------------------------------------------------------------

    def add(self, row: object) -> None:
        self.db.add(row)

    def delete(self, row: object) -> None:
        self.db.delete(row)

    def flush(self) -> None:
        self.db.flush()

    def refresh(self, row: object) -> None:
        self.db.refresh(row)

    def get_user(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    # Lookups -----------------------------------------------------------------

    def get_run(self, company_id: uuid.UUID, run_id: uuid.UUID) -> PayrollRun | None:
        stmt = select(PayrollRun).where(
            PayrollRun.id == run_id,
            PayrollRun.company_id == company_id,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def employee_exists(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> bool:
        stmt = select(Employee.id).where(
            Employee.id == employee_id,
            Employee.company_id == company_id,
            Employee.deleted_at.is_(None),
        )
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def get_statutory_config(self, company_id: uuid.UUID) -> StatutoryConfig | None:
        stmt = select(StatutoryConfig).where(StatutoryConfig.company_id == company_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def has_finalized_run(self, company_id: uuid.UUID, year: int, month: int) -> bool:
        """An approved or paid run exists for the month (any run type)."""
        stmt = (
            select(PayrollRun.id)
            .where(
                PayrollRun.company_id == company_id,
                PayrollRun.year == year,
                PayrollRun.month == month,
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollRun.deleted_at.is_(None),
            )
            .limit(1)
        )
        return self.db.execute(stmt).first() is not None

    # Pay lines (payroll_adjustments) linked to a plan -------------------------

    def bonus_lines(self, company_id: uuid.UUID, bonus_id: uuid.UUID) -> list[PayrollAdjustment]:
        stmt = select(PayrollAdjustment).where(
            PayrollAdjustment.company_id == company_id,
            PayrollAdjustment.bonus_id == bonus_id,
            PayrollAdjustment.deleted_at.is_(None),
        )
        return list(self.db.execute(stmt).scalars().all())

    # LOP ---------------------------------------------------------------------

    def list_lop_summaries(
        self, company_id: uuid.UUID, year: int, month: int
    ) -> list[PayrollLopSummary]:
        stmt = select(PayrollLopSummary).where(
            PayrollLopSummary.company_id == company_id,
            PayrollLopSummary.period_year == year,
            PayrollLopSummary.period_month == month,
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_lop_summary(
        self, company_id: uuid.UUID, year: int, month: int, employee_id: uuid.UUID
    ) -> PayrollLopSummary | None:
        stmt = select(PayrollLopSummary).where(
            PayrollLopSummary.company_id == company_id,
            PayrollLopSummary.period_year == year,
            PayrollLopSummary.period_month == month,
            PayrollLopSummary.employee_id == employee_id,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_lop_reversals(
        self, company_id: uuid.UUID, year: int, month: int
    ) -> list[PayrollLopReversal]:
        stmt = select(PayrollLopReversal).where(
            PayrollLopReversal.company_id == company_id,
            PayrollLopReversal.period_year == year,
            PayrollLopReversal.period_month == month,
        )
        return list(self.db.execute(stmt).scalars().all())

    # Bonuses -----------------------------------------------------------------

    def list_bonuses(
        self, company_id: uuid.UUID, year: int | None = None, month: int | None = None
    ) -> list[PayrollBonus]:
        stmt = select(PayrollBonus).where(PayrollBonus.company_id == company_id)
        if year is not None and month is not None:
            stmt = stmt.where(
                extract("year", PayrollBonus.payout_date) == year,
                extract("month", PayrollBonus.payout_date) == month,
            )
        return list(self.db.execute(stmt).scalars().all())

    def get_bonus(self, company_id: uuid.UUID, bonus_id: uuid.UUID) -> PayrollBonus | None:
        stmt = select(PayrollBonus).where(
            PayrollBonus.id == bonus_id,
            PayrollBonus.company_id == company_id,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # Recoveries --------------------------------------------------------------

    def list_recoveries(self, company_id: uuid.UUID) -> list[PayrollDeductionRecovery]:
        stmt = select(PayrollDeductionRecovery).where(
            PayrollDeductionRecovery.company_id == company_id
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_recovery(
        self, company_id: uuid.UUID, recovery_id: uuid.UUID
    ) -> PayrollDeductionRecovery | None:
        stmt = select(PayrollDeductionRecovery).where(
            PayrollDeductionRecovery.id == recovery_id,
            PayrollDeductionRecovery.company_id == company_id,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def open_recoveries_for(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[PayrollDeductionRecovery]:
        """The employee's plans with something still to recover, oldest first."""
        stmt = (
            select(PayrollDeductionRecovery)
            .where(
                PayrollDeductionRecovery.company_id == company_id,
                PayrollDeductionRecovery.employee_id == employee_id,
                PayrollDeductionRecovery.outstanding > 0,
                PayrollDeductionRecovery.deleted_at.is_(None),
            )
            .order_by(PayrollDeductionRecovery.created_at)
        )
        return list(self.db.execute(stmt).scalars().all())

    def recovery_line_exists(
        self, company_id: uuid.UUID, recovery_id: uuid.UUID, month: date
    ) -> bool:
        stmt = (
            select(PayrollAdjustment.id)
            .where(
                PayrollAdjustment.company_id == company_id,
                PayrollAdjustment.recovery_id == recovery_id,
                PayrollAdjustment.month == month,
                PayrollAdjustment.deleted_at.is_(None),
            )
            .limit(1)
        )
        return self.db.execute(stmt).first() is not None

    # Steps -------------------------------------------------------------------

    def list_steps(self, company_id: uuid.UUID, run_id: uuid.UUID) -> list[PayrollRunStep]:
        stmt = select(PayrollRunStep).where(
            PayrollRunStep.company_id == company_id,
            PayrollRunStep.run_id == run_id,
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_step(
        self, company_id: uuid.UUID, run_id: uuid.UUID, step_key: str
    ) -> PayrollRunStep | None:
        stmt = select(PayrollRunStep).where(
            PayrollRunStep.company_id == company_id,
            PayrollRunStep.run_id == run_id,
            PayrollRunStep.step_key == step_key,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # Net Salary Review and compare (8.6) ------------------------------------

    def list_run_items(self, company_id: uuid.UUID, run_id: uuid.UUID) -> list[PayrollItem]:
        stmt = select(PayrollItem).where(
            PayrollItem.company_id == company_id,
            PayrollItem.payroll_run_id == run_id,
            PayrollItem.deleted_at.is_(None),
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_run_item(
        self, company_id: uuid.UUID, run_id: uuid.UUID, employee_id: uuid.UUID
    ) -> PayrollItem | None:
        stmt = select(PayrollItem).where(
            PayrollItem.company_id == company_id,
            PayrollItem.payroll_run_id == run_id,
            PayrollItem.employee_id == employee_id,
            PayrollItem.deleted_at.is_(None),
        )
        return self.db.execute(stmt).scalars().first()

    def employees_by_ids(
        self, company_id: uuid.UUID, ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, Employee]:
        if not ids:
            return {}
        stmt = select(Employee).where(Employee.company_id == company_id, Employee.id.in_(ids))
        return {e.id: e for e in self.db.execute(stmt).scalars().all()}

    def previous_finalized_run(
        self, company_id: uuid.UUID, year: int, month: int
    ) -> PayrollRun | None:
        """The latest approved or paid regular run before (year, month)."""
        stmt = (
            select(PayrollRun)
            .where(
                PayrollRun.company_id == company_id,
                PayrollRun.run_type == PayrollRunType.regular,
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollRun.deleted_at.is_(None),
                (PayrollRun.year * 100 + PayrollRun.month) < year * 100 + month,
            )
            .order_by(PayrollRun.year.desc(), PayrollRun.month.desc())
            .limit(1)
        )
        return self.db.execute(stmt).scalar_one_or_none()
