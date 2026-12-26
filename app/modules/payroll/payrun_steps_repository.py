"""Database queries for the six-step pay run (package 8).

Queries only: no business rules, no HTTP, never commits (Spec 6.7). Every read
filters on company_id explicitly as well as relying on RLS.
"""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.payroll.models import (
    EmployeeBankAccount,
    EmployeeSalary,
    EmployeeStatutoryOverride,
    PayrollAdjustment,
    PayrollBonus,
    PayrollDeductionRecovery,
    PayrollHold,
    PayrollItem,
    PayrollLopReversal,
    PayrollLopSummary,
    PayrollRun,
    PayrollRunStatus,
    PayrollRunStep,
    PayrollRunType,
    Reimbursement,
    ReimbursementStatus,
    StatutoryConfig,
)
from app.modules.platform.models import AuditLog
from app.modules.time_leave.models import (
    Leave,
    LeaveStatus,
    LeaveType,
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

    def paid_item(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, year: int, month: int
    ) -> PayrollItem | None:
        """The employee's item in the month's approved or paid regular run."""
        return self.db.scalar(
            select(PayrollItem)
            .join(PayrollRun, PayrollRun.id == PayrollItem.payroll_run_id)
            .where(
                PayrollRun.company_id == company_id,
                PayrollRun.year == year,
                PayrollRun.month == month,
                PayrollRun.run_type == PayrollRunType.regular,
                PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
                PayrollRun.deleted_at.is_(None),
                PayrollItem.employee_id == employee_id,
            )
        )

    def reversal_line(
        self, company_id: uuid.UUID, reversal_id: uuid.UUID
    ) -> PayrollAdjustment | None:
        """The arrears line an LOP reversal made."""
        return self.db.scalar(
            select(PayrollAdjustment).where(
                PayrollAdjustment.company_id == company_id,
                PayrollAdjustment.lop_reversal_id == reversal_id,
                PayrollAdjustment.deleted_at.is_(None),
            )
        )

    def reversed_days(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, source_year: int, source_month: int
    ) -> Decimal:
        """Loss-of-pay days of a source month already given back by reversals."""
        total = self.db.scalar(
            select(func.coalesce(func.sum(PayrollLopReversal.reversed_days), 0)).where(
                PayrollLopReversal.company_id == company_id,
                PayrollLopReversal.employee_id == employee_id,
                PayrollLopReversal.source_period_year == source_year,
                PayrollLopReversal.source_period_month == source_month,
                PayrollLopReversal.deleted_at.is_(None),
            )
        )
        return Decimal(total or 0)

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

    # Step records (F6, spec 8.10): what each sub-step lists, read live ---------

    def leaves_in(self, company_id: uuid.UUID, start: date, end: date) -> list[tuple[Leave, str]]:
        """Approved or pending leave overlapping [start, end], with the leave type's name."""
        stmt = (
            select(Leave, LeaveType.name)
            .join(LeaveType, LeaveType.id == Leave.leave_type_id)
            .where(
                Leave.company_id == company_id,
                Leave.deleted_at.is_(None),
                Leave.status.in_([LeaveStatus.approved, LeaveStatus.pending]),
                Leave.start_date <= end,
                Leave.end_date >= start,
            )
            .order_by(Leave.start_date, Leave.created_at)
        )
        return [(row[0], row[1]) for row in self.db.execute(stmt).all()]

    def joiners(self, company_id: uuid.UUID, start: date, end: date) -> list[Employee]:
        stmt = (
            select(Employee)
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.hire_date >= start,
                Employee.hire_date <= end,
            )
            .order_by(Employee.hire_date, Employee.employee_code)
        )
        return list(self.db.execute(stmt).scalars().all())

    def leavers(self, company_id: uuid.UUID, start: date, end: date) -> list[Employee]:
        stmt = (
            select(Employee)
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.last_working_date >= start,
                Employee.last_working_date <= end,
            )
            .order_by(Employee.last_working_date, Employee.employee_code)
        )
        return list(self.db.execute(stmt).scalars().all())

    def unsettled_leavers_to(self, company_id: uuid.UUID, end: date) -> list[Employee]:
        """Everyone whose last day is on or before `end` and whose F&F is not settled."""
        stmt = (
            select(Employee)
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.last_working_date.is_not(None),
                Employee.last_working_date <= end,
                Employee.fnf_settled_at.is_(None),
            )
            .order_by(Employee.last_working_date, Employee.employee_code)
        )
        return list(self.db.execute(stmt).scalars().all())

    def salary_rows_from(
        self, company_id: uuid.UUID, start: date, end: date
    ) -> list[EmployeeSalary]:
        """Salary rows that take effect inside [start, end] (revisions of this period)."""
        stmt = (
            select(EmployeeSalary)
            .where(
                EmployeeSalary.company_id == company_id,
                EmployeeSalary.deleted_at.is_(None),
                EmployeeSalary.effective_from >= start,
                EmployeeSalary.effective_from <= end,
            )
            .order_by(EmployeeSalary.effective_from)
        )
        return list(self.db.execute(stmt).scalars().all())

    def salary_before(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, before: date
    ) -> EmployeeSalary | None:
        stmt = (
            select(EmployeeSalary)
            .where(
                EmployeeSalary.company_id == company_id,
                EmployeeSalary.deleted_at.is_(None),
                EmployeeSalary.employee_id == employee_id,
                EmployeeSalary.effective_from < before,
            )
            .order_by(EmployeeSalary.effective_from.desc())
            .limit(1)
        )
        return self.db.execute(stmt).scalars().first()

    def adjustments_for_month(self, company_id: uuid.UUID, month: date) -> list[PayrollAdjustment]:
        stmt = (
            select(PayrollAdjustment)
            .where(
                PayrollAdjustment.company_id == company_id,
                PayrollAdjustment.month == month,
                PayrollAdjustment.deleted_at.is_(None),
            )
            .order_by(PayrollAdjustment.created_at)
        )
        return list(self.db.execute(stmt).scalars().all())

    def claims_for_run(
        self, company_id: uuid.UUID, run_id: uuid.UUID, end: date
    ) -> list[Reimbursement]:
        """Claims this run pays or would pay: pending or approved, dated by the period end,
        not yet taken by another run."""
        stmt = (
            select(Reimbursement)
            .where(
                Reimbursement.company_id == company_id,
                Reimbursement.deleted_at.is_(None),
                Reimbursement.status.in_(
                    [ReimbursementStatus.pending, ReimbursementStatus.approved]
                ),
                Reimbursement.expense_date <= end,
                (Reimbursement.added_to_payroll_run_id.is_(None))
                | (Reimbursement.added_to_payroll_run_id == run_id),
            )
            .order_by(Reimbursement.expense_date)
        )
        return list(self.db.execute(stmt).scalars().all())

    def holds_for_month(self, company_id: uuid.UUID, month: date) -> list[PayrollHold]:
        stmt = (
            select(PayrollHold)
            .where(
                PayrollHold.company_id == company_id,
                PayrollHold.month == month,
                PayrollHold.deleted_at.is_(None),
            )
            .order_by(PayrollHold.created_at)
        )
        return list(self.db.execute(stmt).scalars().all())

    def statutory_overrides(self, company_id: uuid.UUID) -> list[EmployeeStatutoryOverride]:
        stmt = select(EmployeeStatutoryOverride).where(
            EmployeeStatutoryOverride.company_id == company_id,
            EmployeeStatutoryOverride.deleted_at.is_(None),
        )
        return list(self.db.execute(stmt).scalars().all())

    def employees_with_bank_account(
        self, company_id: uuid.UUID, ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        if not ids:
            return set()
        stmt = select(EmployeeBankAccount.employee_id).where(
            EmployeeBankAccount.company_id == company_id,
            EmployeeBankAccount.employee_id.in_(ids),
            EmployeeBankAccount.deleted_at.is_(None),
        )
        return set(self.db.execute(stmt).scalars().all())

    def leave_type_names(self, company_id: uuid.UUID) -> dict[uuid.UUID, str]:
        stmt = select(LeaveType.id, LeaveType.name).where(LeaveType.company_id == company_id)
        return {row[0]: row[1] for row in self.db.execute(stmt).all()}

    # Activity rail (F7, P19) ----------------------------------------------------

    def run_audit_rows(
        self, company_id: uuid.UUID, run_id: uuid.UUID, limit: int
    ) -> list[AuditLog]:
        stmt = (
            select(AuditLog)
            .where(AuditLog.company_id == company_id, AuditLog.entity_id == run_id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
        )
        return list(self.db.execute(stmt).scalars().all())

    def employees_by_user_ids(
        self, company_id: uuid.UUID, user_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, Employee]:
        if not user_ids:
            return {}
        stmt = select(Employee).where(
            Employee.company_id == company_id, Employee.user_id.in_(user_ids)
        )
        return {e.user_id: e for e in self.db.execute(stmt).scalars().all() if e.user_id}
