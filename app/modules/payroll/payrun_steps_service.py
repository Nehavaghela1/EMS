"""Six-step pay run business rules (package 8).

No SQL (PayrunStepsRepository), no HTTP. Raises AppError subclasses only and owns
the commit (Spec 6.6, 6.7)."""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.locale import company_name_formatter
from app.core.time import utcnow
from app.modules.payroll.attendance_resolver import (
    DayState,
    MonthAttendance,
    MonthAttendanceResolver,
    employed_in_month,
    payroll_population,
)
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
    PayrollRunUnlock,
    StatutoryConfig,
)
from app.modules.payroll.payrun_steps_repository import PayrunStepsRepository
from app.modules.payroll.repository import (
    PaymentBatchRepository,
    PayrollAdjustmentRepository,
    PayslipReleaseRepository,
)
from app.modules.platform.repository import AuditRepository
from app.modules.platform.service import AuditService

STEP_KEYS = [
    "leaves_attendance",
    "new_joinees_exits",
    "bonus_revisions_overtime",
    "reimbursement_adhoc",
    "holds_arrears",
    "statutory_overrides",
]


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def paid_day_rate(item: PayrollItem) -> Decimal | None:
    """A day's pay as a paid month paid it: the salary earnings paid (one-off lines and
    project hours left out) over the days paid. None when nothing was paid by the day.
    Unrounded; the caller rounds the money figure it makes from it."""
    paid_days = Decimal(item.working_days) - Decimal(item.lop_days)
    salary_paid = sum(
        (
            Decimal(str(e["amount"]))
            for e in item.earnings_json
            if not str(e["code"]).startswith("ADJ_") and e["code"] != "PROJECT_HOURS"
        ),
        Decimal("0"),
    )
    if paid_days <= 0 or salary_paid <= 0:
        return None
    return salary_paid / paid_days


def _next_month(d: date) -> date:
    if d.month == 12:
        return date(d.year + 1, 1, min(d.day, 28))
    return date(d.year, d.month + 1, min(d.day, 28))


class PayrunStepsService:
    """Service for Package 8 six-step pay run operations."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = PayrunStepsRepository(db)

    def _get_run_or_404(self, company_id: UUID, run_id: UUID) -> PayrollRun:
        run = self.repo.get_run(company_id, run_id)
        if not run:
            raise NotFoundError(f"PayrollRun {run_id} not found")
        return run

    def _require_employee(self, company_id: UUID, employee_id: UUID) -> None:
        """404 unless the employee belongs to this company. A foreign key alone does not
        stop a row being attached to another company's employee: Postgres checks foreign
        keys without RLS."""
        if not self.repo.employee_exists(company_id, employee_id):
            raise NotFoundError("Employee not found")

    def _get_statutory_config(self, company_id: UUID) -> StatutoryConfig | None:
        return self.repo.get_statutory_config(company_id)

    def _audit(
        self,
        company_id: UUID,
        actor_id: UUID | None,
        action: str,
        entity_type: str,
        entity_id: UUID,
        details: dict[str, Any] | None = None,
    ) -> None:
        """One audit row inside the caller's transaction. Details are ids, actions and
        statuses only: never a reason, comment or amount."""
        actor = self.repo.get_user(actor_id) if actor_id else None
        AuditService(self.db).record(
            company_id=company_id,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )

    def _resolved_month(
        self, company_id: UUID, start: date, end: date
    ) -> dict[UUID, MonthAttendance]:
        """O47: every person the month's run looks at, resolved by the run's own resolver."""
        people = [
            e
            for e in payroll_population(self.db, company_id, start, end)
            if employed_in_month(e, start, end)
        ]
        return MonthAttendanceResolver(self.db, company_id).resolve_many(people, start, end)

    def _is_period_finalized(self, company_id: UUID, year: int, month: int) -> bool:
        return self.repo.has_finalized_run(company_id, year, month)

    # ── One record for this month's pay (L48) ────────────────────────────────

    def _plan_lines(self, company_id: UUID, *, bonus_id: UUID) -> list[PayrollAdjustment]:
        return self.repo.bonus_lines(company_id, bonus_id)

    def _sync_bonus_pay_line(self, bonus: PayrollBonus, actor_id: UUID | None) -> None:
        """Make the bonus's pay line match its plan: one pending earning in the payout
        month for what payroll pays (all of it for "pay", the paid part for
        "partially_paid"), none otherwise. A line a run already took in is never
        touched; the caller refuses the change before getting here."""
        for line in self._plan_lines(bonus.company_id, bonus_id=bonus.id):
            line.deleted_at = utcnow()
        due = {
            "pay": bonus.amount,
            "partially_paid": bonus.paid_amount,
        }.get(bonus.pay_action, Decimal("0.00"))
        if due > Decimal("0"):
            self.repo.add(
                PayrollAdjustment(
                    company_id=bonus.company_id,
                    employee_id=bonus.employee_id,
                    month=bonus.payout_date.replace(day=1),
                    kind="earning",
                    category="bonus",
                    label=bonus.bonus_type[:100],
                    amount=_q2(due),
                    taxable=True,
                    status="pending",
                    bonus_id=bonus.id,
                    created_by=actor_id,
                )
            )

    # ── LOP Summary ──────────────────────────────────────────────────────────

    def list_lop_summaries(
        self, company_id: UUID, year: int, month: int
    ) -> list[PayrollLopSummary]:
        return self.repo.list_lop_summaries(company_id, year, month)

    def upsert_lop_summary(
        self,
        company_id: UUID,
        actor_id: UUID,
        period_year: int,
        period_month: int,
        employee_id: UUID,
        lop_adjustment_days: Decimal | None,
        comment: str | None,
    ) -> PayrollLopSummary:
        """P23: HR's adjustment to one person's loss of pay. "Actual LOP" is never taken
        from the request: the pay run's resolver computes it (O47), and "Final LOP" is what
        the run then deducts, read back from the same resolver after the save."""
        self._require_employee(company_id, employee_id)
        if self._is_period_finalized(company_id, period_year, period_month):
            raise ConflictError("Cannot modify LOP summary on a finalized period.")

        if lop_adjustment_days is not None and not (comment and comment.strip()):
            raise ValidationError("Comment is required when setting an LOP adjustment.")

        start = date(period_year, period_month, 1)
        end = date(period_year, period_month, monthrange(period_year, period_month)[1])
        employee = self.repo.employees_by_ids(company_id, [employee_id])[employee_id]
        actual = MonthAttendanceResolver(self.db, company_id).resolve(employee, start, end)
        actual_lop = actual.actual_lop_days
        final_lop = _q2(actual_lop + (lop_adjustment_days or Decimal("0")))
        if final_lop < Decimal("0"):
            raise ValidationError("Final LOP days cannot be negative.")

        existing = self.repo.get_lop_summary(company_id, period_year, period_month, employee_id)
        if existing:
            row = existing
        else:
            row = PayrollLopSummary(
                company_id=company_id,
                period_year=period_year,
                period_month=period_month,
                employee_id=employee_id,
            )
            self.repo.add(row)
        row.lop_adjustment_days = (
            _q2(Decimal(lop_adjustment_days)) if lop_adjustment_days is not None else None
        )
        row.comment = comment.strip() if comment else None
        row.updated_by = actor_id
        self.repo.flush()
        # Read back what the run will deduct (the resolver clamps an adjustment that would
        # take more than the unpaid days, or less than nothing).
        resolved = MonthAttendanceResolver(self.db, company_id).resolve(employee, start, end)
        row.actual_lop_days = _q2(resolved.actual_lop_days)
        row.final_lop_days = _q2(resolved.lop_days)

        self.repo.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.lop_summary_saved",
            "payroll_lop_summary",
            row.id,
            {"employee_id": str(employee_id), "period": f"{period_year}-{period_month:02d}"},
        )
        self.db.commit()
        self.repo.refresh(row)
        return row

    # ── LOP Reversal ─────────────────────────────────────────────────────────

    def list_lop_reversals(
        self, company_id: UUID, year: int, month: int
    ) -> list[PayrollLopReversal]:
        return self.repo.list_lop_reversals(company_id, year, month)

    def create_lop_reversal(
        self,
        company_id: UUID,
        actor_id: UUID,
        period_year: int,
        period_month: int,
        source_period_year: int,
        source_period_month: int,
        employee_id: UUID,
        reversed_days: Decimal,
        comment: str,
    ) -> PayrollLopReversal:
        self._require_employee(company_id, employee_id)
        if not comment or not comment.strip():
            raise ValidationError("Comment is required for LOP reversal.")
        if Decimal(reversed_days) <= Decimal("0"):
            raise ValidationError("Reversed days must be positive.")
        if not self._is_period_finalized(company_id, source_period_year, source_period_month):
            raise ConflictError(
                f"Source period {source_period_year}-{source_period_month:02d} was never finalized."
            )
        if self._is_period_finalized(company_id, period_year, period_month):
            raise ConflictError(
                f"The {period_year}-{period_month:02d} run is already approved; "
                "give the days back in an open month."
            )
        if (period_year, period_month) <= (source_period_year, source_period_month):
            raise ValidationError("Days are given back in a month after the one they were taken.")
        item = self.repo.paid_item(company_id, employee_id, source_period_year, source_period_month)
        rate = paid_day_rate(item) if item is not None else None
        if item is None or rate is None:
            raise ValidationError(
                "This employee was not paid by the day in "
                f"{source_period_year}-{source_period_month:02d}."
            )
        days = _q2(Decimal(reversed_days))
        taken = Decimal(item.lop_days) + PayrollAdjustmentRepository(self.db).settled_lop_delta(
            item.id
        )
        left = taken - self.repo.reversed_days(
            company_id, employee_id, source_period_year, source_period_month
        )
        if days > left:
            raise ValidationError(
                f"Only {max(left, Decimal('0'))} loss-of-pay days of "
                f"{source_period_year}-{source_period_month:02d} are left to give back."
            )
        amount = _q2(rate * days)

        row = PayrollLopReversal(
            company_id=company_id,
            period_year=period_year,
            period_month=period_month,
            source_period_year=source_period_year,
            source_period_month=source_period_month,
            employee_id=employee_id,
            reversed_days=days,
            comment=comment.strip(),
            created_by=actor_id,
        )
        self.repo.add(row)
        self.repo.flush()
        if amount > 0:
            self.repo.add(
                PayrollAdjustment(
                    company_id=company_id,
                    employee_id=employee_id,
                    month=date(period_year, period_month, 1),
                    kind="earning",
                    category="arrears",
                    label=(
                        f"LOP reversal {source_period_month:02d}/{source_period_year}: {days} days"
                    )[:100],
                    amount=amount,
                    taxable=True,
                    status="pending",
                    lop_reversal_id=row.id,
                    created_by=actor_id,
                )
            )
            self.repo.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.lop_reversal_created",
            "payroll_lop_reversal",
            row.id,
            {
                "employee_id": str(employee_id),
                "period": f"{period_year}-{period_month:02d}",
                "source_period": f"{source_period_year}-{source_period_month:02d}",
                "reversed_days": str(days),
                "amount": str(amount),
            },
        )
        self.db.commit()
        self.repo.refresh(row)
        return row

    # ── Bonuses ──────────────────────────────────────────────────────────────

    def list_bonuses(
        self, company_id: UUID, year: int | None = None, month: int | None = None
    ) -> list[PayrollBonus]:
        return self.repo.list_bonuses(company_id, year, month)

    def create_bonus(
        self,
        company_id: UUID,
        employee_id: UUID,
        payout_date: date,
        bonus_type: str,
        amount: Decimal,
        comment: str | None = None,
        actor_id: UUID | None = None,
    ) -> PayrollBonus:
        self._require_employee(company_id, employee_id)
        amt = _q2(Decimal(amount))
        if amt <= Decimal("0"):
            raise ValidationError("Bonus amount must be positive.")
        row = PayrollBonus(
            company_id=company_id,
            employee_id=employee_id,
            payout_date=payout_date,
            bonus_type=bonus_type,
            amount=amt,
            pay_action="pay",
            comment=comment,
            paid_amount=Decimal("0.00"),
            carried_forward_amount=Decimal("0.00"),
            status="pending",
        )
        self.repo.add(row)
        self.repo.flush()
        self._sync_bonus_pay_line(row, actor_id)
        self._audit(
            company_id,
            actor_id,
            "payroll.bonus_created",
            "payroll_bonus",
            row.id,
            {"employee_id": str(employee_id), "payout_month": payout_date.strftime("%Y-%m")},
        )
        self.db.commit()
        self.repo.refresh(row)
        return row

    def apply_bonus_action(
        self,
        company_id: UUID,
        bonus_id: UUID,
        pay_action: str,
        partial_amount: Decimal | None = None,
        partial_percent: Decimal | None = None,
        remainder_action: str | None = None,
        comment: str | None = None,
        actor_id: UUID | None = None,
    ) -> PayrollBonus:
        bonus = self.repo.get_bonus(company_id, bonus_id)
        if not bonus:
            raise NotFoundError(f"PayrollBonus {bonus_id} not found")
        if any(
            line.status != "pending" for line in self._plan_lines(company_id, bonus_id=bonus.id)
        ):
            raise ConflictError("This bonus is already in a payroll run and cannot be changed.")

        bonus.pay_action = pay_action
        if remainder_action is None:
            # Package 23 (box 10): the company's default for the unpaid part.
            remainder_action = self._setting(company_id, "payroll.bonus_remainder_default")
        if comment is not None:
            bonus.comment = comment

        if pay_action == "pay":
            bonus.paid_amount = bonus.amount
            bonus.carried_forward_amount = Decimal("0.00")
            bonus.status = "paid"
        elif pay_action == "hold":
            bonus.paid_amount = Decimal("0.00")
            bonus.carried_forward_amount = Decimal("0.00")
            bonus.status = "held"
        elif pay_action == "void":
            bonus.paid_amount = Decimal("0.00")
            bonus.carried_forward_amount = Decimal("0.00")
            bonus.status = "voided"
        elif pay_action == "paid_outside":
            bonus.paid_amount = bonus.amount
            bonus.carried_forward_amount = Decimal("0.00")
            bonus.status = "paid_outside"
        elif pay_action == "partially_paid":
            if partial_amount is not None:
                paid = _q2(Decimal(partial_amount))
            elif partial_percent is not None:
                paid = _q2(bonus.amount * Decimal(partial_percent) / Decimal("100"))
            else:
                raise ValidationError("Provide either partial_amount or partial_percent.")
            if paid < Decimal("0") or paid > bonus.amount:
                raise ValidationError("Partial paid amount must be between 0 and bonus amount.")
            remainder = _q2(bonus.amount - paid)
            bonus.paid_amount = paid
            if remainder_action == "carry_forward" and remainder > Decimal("0"):
                bonus.carried_forward_amount = remainder
                bonus.status = "carried_forward"
                next_bonus = PayrollBonus(
                    company_id=company_id,
                    employee_id=bonus.employee_id,
                    payout_date=_next_month(bonus.payout_date),
                    bonus_type=f"{bonus.bonus_type} (Carry Forward)",
                    amount=remainder,
                    pay_action="pay",
                    comment=f"Carried forward from {bonus.id}",
                    paid_amount=Decimal("0.00"),
                    carried_forward_amount=Decimal("0.00"),
                    status="pending",
                    source_bonus_id=bonus.id,
                )
                self.repo.add(next_bonus)
                self.repo.flush()
                self._sync_bonus_pay_line(next_bonus, actor_id)
            else:
                bonus.carried_forward_amount = Decimal("0.00")
                bonus.status = "paid"
        else:
            raise ValidationError(f"Invalid pay_action: {pay_action}")

        self._sync_bonus_pay_line(bonus, actor_id)
        self._audit(
            company_id,
            actor_id,
            "payroll.bonus_action_applied",
            "payroll_bonus",
            bonus.id,
            {"pay_action": pay_action, "status": bonus.status},
        )
        self.db.commit()
        self.repo.refresh(bonus)
        return bonus

    # ── Deduction Recoveries ─────────────────────────────────────────────────

    def list_recoveries(self, company_id: UUID) -> list[PayrollDeductionRecovery]:
        return self.repo.list_recoveries(company_id)

    def create_recovery(
        self,
        company_id: UUID,
        employee_id: UUID,
        origin_type: str,
        origin_id: str,
        total_amount: Decimal,
        instalment_count: int,
        remainder_action: str = "carry_forward",
        comment: str | None = None,
        actor_id: UUID | None = None,
    ) -> PayrollDeductionRecovery:
        self._require_employee(company_id, employee_id)
        row = self.build_recovery(
            company_id,
            employee_id,
            origin_type,
            origin_id,
            total_amount,
            instalment_count,
            remainder_action=remainder_action,
            comment=comment,
            actor_id=actor_id,
        )
        self.db.commit()
        self.repo.refresh(row)
        return row

    def build_recovery(
        self,
        company_id: UUID,
        employee_id: UUID,
        origin_type: str,
        origin_id: str,
        total_amount: Decimal,
        instalment_count: int,
        remainder_action: str = "carry_forward",
        comment: str | None = None,
        actor_id: UUID | None = None,
    ) -> PayrollDeductionRecovery:
        """A recovery plan, flushed and audited but NOT committed: the caller owns the
        commit (the asset damage decision adds its plan in its own transaction)."""
        total = _q2(Decimal(total_amount))
        if total <= Decimal("0") or instalment_count <= 0:
            raise ValidationError("Total amount and instalment count must be positive.")
        self._check_instalment_limit(company_id, instalment_count)
        inst = _q2(total / Decimal(instalment_count))
        row = PayrollDeductionRecovery(
            company_id=company_id,
            employee_id=employee_id,
            origin_type=origin_type,
            origin_id=origin_id,
            total_amount=total,
            recovered_to_date=Decimal("0.00"),
            outstanding=total,
            instalment_amount=inst,
            instalment_count=instalment_count,
            remainder_action=remainder_action,
            comment=comment,
            floor_adjusted=False,
        )
        self.repo.add(row)
        self.repo.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.recovery_created",
            "payroll_deduction_recovery",
            row.id,
            {"employee_id": str(employee_id), "instalment_count": instalment_count},
        )
        return row

    def apply_recovery_instalment(
        self,
        company_id: UUID,
        recovery_id: UUID,
        employee_net_pay: Decimal,
        month: date,
        run_id: UUID | None = None,
        actor_id: UUID | None = None,
    ) -> tuple[PayrollDeductionRecovery, Decimal]:
        """Take this month's instalment, capped so net pay stays at the company's floor,
        and write it as one deduction line in payroll_adjustments (the plan only keeps
        the schedule). Nothing is written when nothing is taken."""
        month = month.replace(day=1)
        if self._is_period_finalized(company_id, month.year, month.month):
            raise ConflictError("Cannot add a recovery to a finalized period.")
        rec = self.repo.get_recovery(company_id, recovery_id)
        if not rec:
            raise NotFoundError(f"PayrollDeductionRecovery {recovery_id} not found")
        floor = self._net_pay_floor(company_id)
        taken = self._take_instalment(rec, employee_net_pay, floor, month, run_id, actor_id)
        self.db.commit()
        self.repo.refresh(rec)
        return rec, taken

    def take_run_instalments(
        self,
        company_id: UUID,
        employee_id: UUID,
        net_pay: Decimal,
        month: date,
        run_id: UUID,
        actor_id: UUID | None,
    ) -> list[tuple[str, Decimal]]:
        """B9: called by the pay run for one employee, inside the run's own transaction
        (never commits). Each open plan without a line for this month takes one
        instalment; net pay falls by each amount taken, so later plans see the floor
        that is really left. Returns (label, amount) for every line written."""
        month = month.replace(day=1)
        floor = self._net_pay_floor(company_id)
        remaining = Decimal(net_pay)
        taken: list[tuple[str, Decimal]] = []
        for rec in self.repo.open_recoveries_for(company_id, employee_id):
            if self.repo.recovery_line_exists(company_id, rec.id, month):
                continue
            amount = self._take_instalment(rec, remaining, floor, month, run_id, actor_id)
            if amount > 0:
                remaining -= amount
                taken.append((_recovery_label(rec), amount))
        return taken

    def give_back_instalment(self, row: PayrollAdjustment) -> None:
        """F5: a run that is deleted or worked out again returns the instalment it took:
        the plan's recovered and outstanding figures go back and the line is removed, so
        the next working-out sizes the instalment against the net pay it really sees.
        No commit: the caller's transaction owns it."""
        if row.recovery_id is None:
            return
        rec = self.repo.get_recovery(row.company_id, row.recovery_id)
        if rec is not None:
            rec.recovered_to_date = _q2(rec.recovered_to_date - row.amount)
            rec.outstanding = _q2(rec.outstanding + row.amount)
        self.repo.delete(row)

    def _setting(self, company_id: UUID, key: str) -> Any:
        """A payroll setting through the one settings engine (package 23, box 10)."""
        from app.modules.identity.service import SettingsService

        return SettingsService(self.db).value(company_id, key)

    def _check_instalment_limit(self, company_id: UUID, instalment_count: int) -> None:
        """Package 23 (box 10, ``payroll.recovery_max_instalments``)."""
        limit = self._setting(company_id, "payroll.recovery_max_instalments")
        if limit != "no_limit" and instalment_count > int(limit):
            raise ValidationError(
                f"A recovery may be spread over at most {limit} months in this company.",
                details={"field": "instalment_count"},
            )

    def _net_pay_floor(self, company_id: UUID) -> Decimal:
        return Decimal(self._setting(company_id, "payroll.min_net_pay_floor"))

    def _take_instalment(
        self,
        rec: PayrollDeductionRecovery,
        net_pay: Decimal,
        floor: Decimal,
        month: date,
        run_id: UUID | None,
        actor_id: UUID | None,
    ) -> Decimal:
        """Size and record one instalment; no commit. Returns the amount taken."""
        planned = min(rec.instalment_amount, rec.outstanding)
        max_allowed = max(Decimal("0.00"), _q2(Decimal(net_pay) - floor))
        taken = _q2(min(planned, max_allowed))
        if taken < planned:
            rec.floor_adjusted = True
        rec.recovered_to_date = _q2(rec.recovered_to_date + taken)
        rec.outstanding = _q2(rec.outstanding - taken)
        if taken > Decimal("0"):
            self.repo.add(
                PayrollAdjustment(
                    company_id=rec.company_id,
                    employee_id=rec.employee_id,
                    month=month,
                    kind="deduction",
                    category="recovery",
                    label=_recovery_label(rec),
                    amount=taken,
                    taxable=False,
                    status="included" if run_id else "pending",
                    payroll_run_id=run_id,
                    recovery_id=rec.id,
                    created_by=actor_id,
                )
            )
        self._audit(
            rec.company_id,
            actor_id,
            "payroll.recovery_instalment_taken",
            "payroll_deduction_recovery",
            rec.id,
            {"month": month.strftime("%Y-%m"), "floor_adjusted": rec.floor_adjusted},
        )
        return taken

    # ── Unlock Policy (8.5) ──────────────────────────────────────────────────

    def unlock_run(
        self,
        company_id: UUID,
        actor_id: UUID,
        run_id: UUID,
        reason: str,
        has_configure_perm: bool,
    ) -> tuple[PayrollRunUnlock, int]:
        if not has_configure_perm:
            raise ForbiddenError("payroll.runs configure permission is required to unlock a run.")

        run = self._get_run_or_404(company_id, run_id)
        unlock_window = self._setting(company_id, "payroll.unlock_window")
        requires_approval = unlock_window != "never" and bool(
            self._setting(company_id, "payroll.unlock_requires_approval")
        )

        if unlock_window == "never":
            self._refuse_unlock(
                company_id,
                actor_id,
                run_id,
                "policy_never",
                ConflictError("Unlock refused by company policy: unlock_window is 'never'."),
            )

        if unlock_window == "until_paid":
            # Package 9 B4: a batch marked paid closes the window for the whole period.
            paid_batch = PaymentBatchRepository(self.db).first_paid(company_id, run_id)
            if paid_batch is not None:
                self._refuse_unlock(
                    company_id,
                    actor_id,
                    run_id,
                    "paid",
                    ConflictError(
                        f"Unlock refused: payment batch '{paid_batch.name}' has been marked paid."
                    ),
                )
            # Package 9 C2: once a payslip was released to an employee, the same.
            if PayslipReleaseRepository(self.db).first_released(company_id, run_id) is not None:
                self._refuse_unlock(
                    company_id,
                    actor_id,
                    run_id,
                    "released",
                    ConflictError("Unlock refused: payslips have been released to employees."),
                )
            if run.status == PayrollRunStatus.paid:
                self._refuse_unlock(
                    company_id,
                    actor_id,
                    run_id,
                    "paid",
                    ConflictError("Unlock refused: a payment batch has already been marked paid."),
                )
            # send_payslips records the release only as its PAYSLIPS_EMAILED audit row.
            # A statutory filing check belongs here too once filings exist (BLOCKERS B10).
            if AuditRepository(self.db).exists_for_entity(
                company_id, "PAYSLIPS_EMAILED", "payroll_run", run_id
            ):
                self._refuse_unlock(
                    company_id,
                    actor_id,
                    run_id,
                    "payslips_released",
                    ConflictError(
                        "Unlock refused: payslips for this run have already been released."
                    ),
                )

        if not reason or not reason.strip():
            self._refuse_unlock(
                company_id,
                actor_id,
                run_id,
                "no_reason",
                ValidationError("A non-empty reason is required to unlock a payroll run."),
            )

        now = utcnow()
        if requires_approval:
            unlock = PayrollRunUnlock(
                company_id=company_id,
                run_id=run_id,
                unlocked_by=actor_id,
                reason=reason.strip(),
                status="pending",
            )
            self.repo.add(unlock)
            self.repo.flush()
            self._audit(
                company_id,
                actor_id,
                "payroll.run_unlock_requested",
                "payroll_run",
                run_id,
                {"outcome": "pending_approval", "unlock_id": str(unlock.id)},
            )
            self.db.commit()
            self.repo.refresh(unlock)
            return unlock, 202

        unlock = PayrollRunUnlock(
            company_id=company_id,
            run_id=run_id,
            unlocked_by=actor_id,
            reason=reason.strip(),
            status="approved",
            approved_by=actor_id,
            approved_at=now,
            unlocked_at=now,
        )
        self.repo.add(unlock)
        run.status = PayrollRunStatus.draft
        self.repo.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.run_unlocked",
            "payroll_run",
            run_id,
            {"outcome": "unlocked", "unlock_id": str(unlock.id)},
        )
        self.db.commit()
        self.repo.refresh(unlock)
        return unlock, 200

    def _refuse_unlock(
        self, company_id: UUID, actor_id: UUID, run_id: UUID, outcome: str, error: Exception
    ) -> None:
        """8.5: every unlock outcome is audited, refusals included, so the refusal row is
        committed on its own before the error goes back to the caller."""
        self._audit(
            company_id,
            actor_id,
            "payroll.run_unlock_refused",
            "payroll_run",
            run_id,
            {"outcome": outcome},
        )
        self.db.commit()
        raise error

    # ── Steps & Country-driven Step 6 (8.7, 8.8) ─────────────────────────────

    def configured_components(self, company_id: UUID) -> list[str]:
        """The company's configured statutory components, as step 6 reads them."""
        return self._get_step6_components(self._get_statutory_config(company_id))

    def _get_step6_components(self, cfg: StatutoryConfig | None) -> list[str]:
        if not cfg:
            return ["PT", "EPF", "ESI", "TDS", "LWF"]
        # Country-driven statutory components
        components: list[str] = ["PT", "EPF", "ESI"]
        if cfg.tds_enabled:
            components.append("TDS")
        if cfg.lwf_enabled:
            components.append("LWF")
        return components

    def get_steps(self, company_id: UUID, run_id: UUID) -> dict[str, Any]:
        self._get_run_or_404(company_id, run_id)
        cfg = self._get_statutory_config(company_id)
        step6_components = self._get_step6_components(cfg)

        existing = {s.step_key: s for s in self.repo.list_steps(company_id, run_id)}

        steps = []
        for key in STEP_KEYS:
            row = existing.get(key)
            completed = row.completed if row else False
            if key == "statutory_overrides" and len(step6_components) == 0:
                completed = True
            steps.append(
                {
                    "step_key": key,
                    "completed": completed,
                    "completed_by": str(row.completed_by) if row and row.completed_by else None,
                    "completed_at": row.completed_at.isoformat()
                    if row and row.completed_at
                    else None,
                    "sub_steps": step6_components if key == "statutory_overrides" else None,
                }
            )
        return {"run_id": str(run_id), "steps": steps, "statutory_components": step6_components}

    def complete_step(
        self, company_id: UUID, actor_id: UUID, run_id: UUID, step_key: str
    ) -> PayrollRunStep:
        if step_key not in STEP_KEYS:
            raise ValidationError(f"Unknown step_key: {step_key}")
        self._get_run_or_404(company_id, run_id)

        row = self.repo.get_step(company_id, run_id, step_key)
        now = utcnow()
        if row:
            row.completed = True
            row.completed_by = actor_id
            row.completed_at = now
        else:
            row = PayrollRunStep(
                company_id=company_id,
                run_id=run_id,
                step_key=step_key,
                completed=True,
                completed_by=actor_id,
                completed_at=now,
            )
            self.repo.add(row)
        self.repo.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.run_step_completed",
            "payroll_run",
            run_id,
            {"step_key": step_key},
        )
        self.db.commit()
        self.repo.refresh(row)
        return row

    # ── Net Salary Review & Compare Drawer (8.6) ─────────────────────────────

    def _previous_items(self, company_id: UUID, run: PayrollRun) -> dict[UUID, PayrollItem]:
        prev = self.repo.previous_finalized_run(company_id, run.year, run.month)
        if prev is None:
            return {}
        return {i.employee_id: i for i in self.repo.list_run_items(company_id, prev.id)}

    def get_net_salary_review(self, company_id: UUID, run_id: UUID) -> list[dict[str, Any]]:
        """8.6: per employee, previous and current gross, payable days (working - LOP) and
        LOP days, percent change, and what moved."""
        run = self._get_run_or_404(company_id, run_id)
        previous = self._previous_items(company_id, run)
        results = []
        for cur in self.repo.list_run_items(company_id, run_id):
            prev = previous.get(cur.employee_id)
            curr_gross = _q2(Decimal(cur.gross_salary))
            prev_gross = _q2(Decimal(prev.gross_salary)) if prev else Decimal("0.00")
            if prev is None:
                reasons = ["Processed for first time"]
            else:
                reasons = []
                if Decimal(prev.lop_days) != Decimal(cur.lop_days):
                    reasons.append("Loss of pay days")
                reasons.extend(
                    row["name"] for row in _compare_lines(prev, cur) if Decimal(row["change"]) != 0
                )
            results.append(
                {
                    "employee_id": str(cur.employee_id),
                    "previous_gross": str(prev_gross),
                    "previous_payable_days": str(_payable(prev)) if prev else "0.0",
                    "previous_lop_days": str(prev.lop_days) if prev else "0.0",
                    "current_gross": str(curr_gross),
                    "current_payable_days": str(_payable(cur)),
                    "current_lop_days": str(cur.lop_days),
                    "percent_change": str(_pct(prev_gross, curr_gross)),
                    "reasons": reasons,
                    "period_year": run.year,
                    "period_month": run.month,
                }
            )
        return results

    def get_run_summary(self, company_id: UUID, run_id: UUID) -> dict[str, Any]:
        """8.9 summary band: this run's figures and the previous finalized period's."""
        run = self._get_run_or_404(company_id, run_id)
        prev = self.repo.previous_finalized_run(company_id, run.year, run.month)
        return {
            "current": self._period_figures(company_id, run),
            "previous": self._period_figures(company_id, prev) if prev else None,
        }

    def _period_figures(self, company_id: UUID, run: PayrollRun) -> dict[str, Any]:
        """Processed = items not on hold. Total Payroll Cost = Employee Deposit (net pay)
        + Total Deductions + Total Contributions (employer), each from the pay items."""
        items = self.repo.list_run_items(company_id, run.id)
        people = self.repo.employees_by_ids(company_id, [i.employee_id for i in items])
        first = date(run.year, run.month, 1)
        days = monthrange(run.year, run.month)[1]
        last = date(run.year, run.month, days)
        deposit = _q2(sum((Decimal(i.net_salary) for i in items), Decimal("0")))
        deductions = _q2(sum((Decimal(i.total_deductions) for i in items), Decimal("0")))
        configured = self._get_step6_components(self._get_statutory_config(company_id))
        ded_lines = _component_totals(configured, (i.deductions_json for i in items))
        con_lines = _component_totals(configured, (i.employer_contributions_json for i in items))
        contributions = _q2(sum((a for _, a in con_lines), Decimal("0")))
        joiners = sum(
            1 for i in items if (e := people.get(i.employee_id)) and first <= e.hire_date <= last
        )
        leavers = sum(
            1
            for i in items
            if (e := people.get(i.employee_id))
            and e.last_working_date is not None
            and first <= e.last_working_date <= last
        )
        return {
            "year": run.year,
            "month": run.month,
            "employees": len(items),
            "joiners": joiners,
            "leavers": leavers,
            "calendar_days": days,
            "processed": sum(1 for i in items if not i.on_hold),
            "total": len(items),
            "employee_deposit": str(deposit),
            "total_deductions": str(deductions),
            "total_contributions": str(contributions),
            "total_payroll_cost": str(_q2(deposit + deductions + contributions)),
            "deduction_lines": [{"name": n, "amount": str(a)} for n, a in ded_lines],
            "contribution_lines": [{"name": n, "amount": str(a)} for n, a in con_lines],
        }

    # ── Activity rail (F7, P19) ──────────────────────────────────────────────

    def run_activity(self, company_id: UUID, run_id: UUID) -> list[dict[str, Any]]:
        """Who did what to this run and when, newest first, from the audit log. Refused
        and aborted actions are flagged so the rail shows them in red."""
        self._get_run_or_404(company_id, run_id)
        rows = self.repo.run_audit_rows(company_id, run_id, _ACTIVITY_LIMIT)
        people = self.repo.employees_by_user_ids(
            company_id, list({r.actor_user_id for r in rows if r.actor_user_id})
        )
        name_of = company_name_formatter(self.db, company_id)
        out = []
        for row in rows:
            emp = people.get(row.actor_user_id) if row.actor_user_id else None
            details = row.details or {}
            out.append(
                {
                    "id": str(row.id),
                    "action": row.action,
                    "label": _ACTIVITY_LABELS.get(row.action, row.action),
                    "step_key": details.get("step_key"),
                    "actor_name": name_of(emp) if emp else (row.actor_email or "System"),
                    "at": row.created_at.isoformat(),
                    "alert": row.action in _ALERT_ACTIONS,
                }
            )
        return out

    def record_finalize_aborted(self, company_id: UUID, actor_id: UUID, run_id: UUID) -> None:
        """P40: Finalize was pressed while readiness checks still failed. The attempt is
        kept so the rail can show it in red."""
        run = self._get_run_or_404(company_id, run_id)
        self._audit(
            company_id, actor_id, "payroll.run_finalize_aborted", "payroll_run", run.id, None
        )
        self.db.commit()

    # ── Step records (F6, spec 8.10, PAYRUN_SPEC P21–P39) ─────────────────────

    def step_records(self, company_id: UUID, run_id: UUID, step_key: str) -> dict[str, Any]:
        """What each sub-step of one step lists, read live from the source records (L48):
        nothing is copied into the run. Keys are the sub-step slugs; rows name the
        employee and never carry bank or tax-identifier values."""
        run = self._get_run_or_404(company_id, run_id)
        if step_key not in STEP_KEYS:
            raise NotFoundError("Step not found")
        start = date(run.year, run.month, 1)
        end = date(run.year, run.month, monthrange(run.year, run.month)[1])
        build = {
            "leaves_attendance": self._records_step1,
            "new_joinees_exits": self._records_step2,
            "bonus_revisions_overtime": self._records_step3,
            "reimbursement_adhoc": self._records_step4,
            "holds_arrears": self._records_step5,
            "statutory_overrides": self._records_step6,
        }[step_key]
        sub_steps: dict[str, list[dict[str, Any]]] = build(company_id, run, start, end)
        ids = {UUID(r["employee_id"]) for rows in sub_steps.values() for r in rows}
        people = self.repo.employees_by_ids(company_id, list(ids))
        managers = self.repo.employees_by_ids(
            company_id,
            [e.reporting_manager_id for e in people.values() if e.reporting_manager_id],
        )
        name_of = company_name_formatter(self.db, company_id)
        for rows in sub_steps.values():
            for row in rows:
                emp = people.get(UUID(row["employee_id"]))
                row["employee_name"] = name_of(emp) if emp else ""
                row["employee_code"] = emp.employee_code if emp else ""
                if "approver_name" in row and emp and emp.reporting_manager_id in managers:
                    row["approver_name"] = name_of(managers[emp.reporting_manager_id])
        return {"run_id": str(run.id), "step_key": step_key, "sub_steps": sub_steps}

    def _records_step1(
        self, company_id: UUID, run: PayrollRun, start: date, end: date
    ) -> dict[str, list[dict[str, Any]]]:
        months = self._resolved_month(company_id, start, end)
        saved = {
            row.employee_id: row
            for row in self.repo.list_lop_summaries(company_id, run.year, run.month)
        }
        return {
            "leave_applied": [
                {
                    "id": str(leave.id),
                    "employee_id": str(leave.employee_id),
                    "start_date": leave.start_date.isoformat(),
                    "end_date": leave.end_date.isoformat(),
                    "total_days": str(leave.total_days),
                    "leave_type": type_name,
                    "status": leave.status.value,
                    "approver_name": None,
                }
                for leave, type_name in self.repo.leaves_in(company_id, start, end)
            ],
            # O47: both lists come from the pay run's own resolver, never a second count.
            "no_attendance": [
                {
                    "id": f"{emp_id}:{day.date.isoformat()}",
                    "employee_id": str(emp_id),
                    "date": day.date.isoformat(),
                    "total_days": str(day.lop),
                    "action": "No action taken",
                }
                for emp_id, month in months.items()
                for day in month.summary.days
                if day.state == DayState.absent and not day.deferred
            ],
            "lop_summary": [
                {
                    "id": str(saved[emp_id].id) if emp_id in saved else f"{emp_id}:lop",
                    "employee_id": str(emp_id),
                    "actual_lop_days": str(_q2(month.actual_lop_days)),
                    "lop_adjustment_days": None
                    if emp_id not in saved or saved[emp_id].lop_adjustment_days is None
                    else str(saved[emp_id].lop_adjustment_days),
                    "final_lop_days": str(_q2(month.lop_days)),
                    "comment": saved[emp_id].comment if emp_id in saved else None,
                }
                for emp_id, month in months.items()
                if month.lop_days > 0 or month.actual_lop_days > 0 or emp_id in saved
            ],
            "lop_reversal": [
                {
                    "id": str(row.id),
                    "employee_id": str(row.employee_id),
                    "source_period": f"{row.source_period_year}-{row.source_period_month:02d}",
                    "reversed_days": str(row.reversed_days),
                    "amount": str(line.amount) if line is not None else None,
                    "comment": row.comment,
                }
                for row in self.repo.list_lop_reversals(company_id, run.year, run.month)
                for line in [self.repo.reversal_line(company_id, row.id)]
            ],
        }

    def _records_step2(
        self, company_id: UUID, run: PayrollRun, start: date, end: date
    ) -> dict[str, list[dict[str, Any]]]:
        items = {i.employee_id: i for i in self.repo.list_run_items(company_id, run.id)}
        joiners = self.repo.joiners(company_id, start, end)
        banked = self.repo.employees_with_bank_account(company_id, [e.id for e in joiners])

        def pay(emp_id: UUID) -> dict[str, Any]:
            item = items.get(emp_id)
            return {
                "in_run": item is not None,
                "payable_days": str(_payable(item)) if item else None,
                "working_days": str(item.working_days) if item else None,
                "salary_this_month": str(_q2(Decimal(item.gross_salary))) if item else None,
            }

        return {
            "new_joinees": [
                {
                    "employee_id": str(emp.id),
                    "date_of_joining": emp.hire_date.isoformat() if emp.hire_date else None,
                    **pay(emp.id),
                    # P25: a missing record warns here and aborts finalization (P40).
                    "missing_documents": [] if emp.id in banked else ["Bank account"],
                }
                for emp in joiners
            ],
            "exits": [
                {
                    "employee_id": str(emp.id),
                    "last_working_date": emp.last_working_date.isoformat()
                    if emp.last_working_date
                    else None,
                    "separation_type": emp.separation_type,
                    **pay(emp.id),
                }
                for emp in self.repo.leavers(company_id, start, end)
            ],
            # P27: an F&F lands in the period it is processed with, so every unsettled
            # leaver up to this period's end shows this period as its landing period.
            "full_and_final": [
                {
                    "employee_id": str(emp.id),
                    "last_working_date": emp.last_working_date.isoformat()
                    if emp.last_working_date
                    else None,
                    "lands_in": f"{run.year}-{run.month:02d}",
                }
                for emp in self.repo.unsettled_leavers_to(company_id, end)
            ],
        }

    def _records_step3(
        self, company_id: UUID, run: PayrollRun, start: date, end: date
    ) -> dict[str, list[dict[str, Any]]]:
        adjustments = self.repo.adjustments_for_month(company_id, start)
        bonuses: list[dict[str, Any]] = [
            {
                "id": str(b.id),
                "source": "plan",
                "employee_id": str(b.employee_id),
                "payout_date": b.payout_date.isoformat(),
                "bonus_type": b.bonus_type,
                "amount": str(b.amount),
                "pay_action": b.pay_action,
                "status": b.status,
                "comment": b.comment,
            }
            for b in self.repo.list_bonuses(company_id)
            if b.payout_date <= end
            and (b.payout_date >= start or b.status in ("pending", "held", "carried_forward"))
        ]
        # L48: a bonus added on the employee's pay page (no plan behind it) shows too.
        bonuses += [
            {
                "id": str(a.id),
                "source": "pay_page",
                "employee_id": str(a.employee_id),
                "payout_date": a.month.isoformat(),
                "bonus_type": a.label,
                "amount": str(a.amount),
                "pay_action": None,
                "status": a.status,
                "comment": None,
            }
            for a in adjustments
            if a.category == "bonus" and a.bonus_id is None
        ]
        revisions = []
        for row in self.repo.salary_rows_from(company_id, start, end):
            before = self.repo.salary_before(company_id, row.employee_id, row.effective_from)
            if before is None:
                continue  # a first salary is a joiner, not a revision
            revisions.append(
                {
                    "employee_id": str(row.employee_id),
                    "effective_from": row.effective_from.isoformat(),
                    "previous_ctc": str(before.ctc),
                    "revised_ctc": str(row.ctc),
                    "change": str(_q2(Decimal(row.ctc) - Decimal(before.ctc))),
                }
            )
        return {
            "bonus": bonuses,
            "salary_revision": revisions,
            "overtime": _adjustment_rows(a for a in adjustments if a.auto_source == "overtime"),
            "shift_allowance": _adjustment_rows(
                a for a in adjustments if a.auto_source == "shift_pay"
            ),
        }

    def _records_step4(
        self, company_id: UUID, run: PayrollRun, start: date, end: date
    ) -> dict[str, list[dict[str, Any]]]:
        adjustments = self.repo.adjustments_for_month(company_id, start)
        claims = [
            {
                "id": str(c.id),
                "employee_id": str(c.employee_id),
                "claim_type": c.type.value,
                "amount": str(c.amount),
                "status": c.status.value,
                "expense_date": c.expense_date.isoformat(),
                "approved_on": c.approved_at.date().isoformat() if c.approved_at else None,
            }
            for c in self.repo.claims_for_run(company_id, run.id, end)
        ]
        plans = [
            {
                "id": str(r.id),
                "source": "plan",
                "employee_id": str(r.employee_id),
                "label": _recovery_label(r),
                "total_amount": str(r.total_amount),
                "instalment_amount": str(r.instalment_amount),
                "recovered_to_date": str(r.recovered_to_date),
                "outstanding": str(r.outstanding),
                "remainder_action": r.remainder_action,
                "floor_adjusted": r.floor_adjusted,
                "comment": r.comment,
            }
            for r in self.repo.list_recoveries(company_id)
            if Decimal(r.outstanding) > 0
        ]
        return {
            # The claimable salary components and expense bills share one claims table;
            # P32 lists every claim, P33 the bill-backed ones (travel, food, medical,
            # telephone).
            "component_claims": claims,
            "expenses": [c for c in claims if c["claim_type"] != "other"],
            "adhoc_payments": _adjustment_rows(
                a
                for a in adjustments
                if a.kind == "earning" and a.category == "other_earning" and a.auto_source is None
            ),
            "adhoc_deductions": plans
            + _adjustment_rows(
                a
                for a in adjustments
                if a.kind == "deduction" and a.recovery_id is None and a.leave_balance_id is None
            ),
        }

    def _records_step5(
        self, company_id: UUID, run: PayrollRun, start: date, end: date
    ) -> dict[str, list[dict[str, Any]]]:
        adjustments = self.repo.adjustments_for_month(company_id, start)
        reasons = {"raise_arrears": "Back-dated salary revision", "lop_correction": "LOP reversal"}
        source = [a for a in adjustments if a.category == "arrears" or a.auto_source in reasons]
        arrears = [
            {**row, "arises_from": reasons.get(a.auto_source or "", "Added by HR")}
            for a, row in zip(source, _adjustment_rows(source), strict=True)
        ]
        return {
            # B12: nothing models "processing on hold" (nothing computed) apart from the
            # payout hold below, so this sub-step lists nothing until it exists.
            "processing_hold": [],
            "payout_hold": [
                {
                    "id": str(h.id),
                    "employee_id": str(h.employee_id),
                    "pay_period": h.month.strftime("%Y-%m"),
                    "reason": h.reason,
                    "released": h.released_at is not None,
                }
                for h in self.repo.holds_for_month(company_id, start)
            ],
            "arrears": arrears,
        }

    def _records_step6(
        self, company_id: UUID, run: PayrollRun, start: date, end: date
    ) -> dict[str, list[dict[str, Any]]]:
        components = self._get_step6_components(self._get_statutory_config(company_id))
        items = {i.employee_id: i for i in self.repo.list_run_items(company_id, run.id)}
        overrides = self.repo.statutory_overrides(company_id)
        field = {"EPF": "pf_enabled", "ESI": "esi_enabled", "PT": "pt_enabled"}
        out: dict[str, list[dict[str, Any]]] = {}
        for component in components:
            rows = []
            for ov in overrides:
                if component == "TDS":
                    if ov.tax_regime is None:
                        continue
                    setting = f"Regime: {ov.tax_regime}"
                else:
                    value = getattr(ov, field[component]) if component in field else None
                    if value is None:
                        continue
                    setting = "On" if value else "Off"
                item = items.get(ov.employee_id)
                regular = (
                    dict(
                        _component_totals(
                            [component],
                            [item.deductions_json, item.employer_contributions_json],
                        )
                    )[component]
                    if item
                    else None
                )
                rows.append(
                    {
                        "id": str(ov.id),
                        "employee_id": str(ov.employee_id),
                        "gross_salary": str(_q2(Decimal(item.gross_salary))) if item else None,
                        "regular_amount": None if regular is None else str(regular),
                        "override": setting,
                        "override_month": f"{run.year}-{run.month:02d}",
                        "comment": ov.note,
                    }
                )
            out[component] = rows
        return out

    def get_employee_compare(
        self, company_id: UUID, run_id: UUID, employee_id: UUID
    ) -> list[dict[str, Any]]:
        """8.6: one row per pay item of either period: every earning, deduction and
        contribution, new or gone ones included."""
        run = self._get_run_or_404(company_id, run_id)
        cur = self.repo.get_run_item(company_id, run_id, employee_id)
        if cur is None:
            raise NotFoundError("Employee not found in this run")
        prev = self._previous_items(company_id, run).get(employee_id)
        return _compare_lines(prev, cur)


_KINDS = (
    ("earning", "earnings_json"),
    ("deduction", "deductions_json"),
    ("contribution", "employer_contributions_json"),
)


def _component_totals(configured: list[str], groups: Any) -> list[tuple[str, Decimal]]:
    """P16: one line per configured statutory component (a pay line belongs to the
    component its code starts with: EPF_EE, EPF_ER -> EPF; PT; TDS), then "Other" for
    every line that belongs to none. Never a fixed list."""
    totals: dict[str, Decimal] = {c: Decimal("0") for c in configured}
    other = Decimal("0")
    for lines in groups:
        for ln in lines or []:
            component = str(ln.get("code", "")).split("_", 1)[0]
            amount = Decimal(str(ln["amount"]))
            if component in totals:
                totals[component] += amount
            else:
                other += amount
    return [(c, _q2(a)) for c, a in totals.items()] + [("Other", _q2(other))]


_ACTIVITY_LIMIT = 100
_ACTIVITY_LABELS = {
    "PAYROLL_RUN_CREATED": "Started the pay run",
    "PAYROLL_RUN_PREVIEWED": "Ran Preview Run Payroll",
    "PAYROLL_RUN_APPROVED": "Finalized payroll",
    "payroll.run_step_completed": "Completed a step",
    "payroll.run_unlocked": "Unlocked the pay run",
    "payroll.run_unlock_requested": "Requested an unlock",
    "payroll.run_unlock_refused": "Unlock refused",
    "payroll.run_finalize_aborted": "Payroll finalization aborted",
}
_ALERT_ACTIONS = {"payroll.run_unlock_refused", "payroll.run_finalize_aborted"}


def _adjustment_rows(rows: Any) -> list[dict[str, Any]]:
    return [
        {
            "id": str(a.id),
            "source": "adjustment",
            "employee_id": str(a.employee_id),
            "label": a.label,
            "category": a.category,
            "amount": str(a.amount),
            "days": None if a.days is None else str(a.days),
            "status": a.status,
        }
        for a in rows
    ]


def _recovery_label(rec: PayrollDeductionRecovery) -> str:
    return f"Recovery {rec.origin_type} {rec.origin_id}"[:100]


def _payable(item: PayrollItem) -> Decimal:
    return Decimal(item.working_days) - Decimal(item.lop_days)


def _pct(previous: Decimal, current: Decimal) -> Decimal:
    if previous == 0:
        return Decimal("100.00") if current != 0 else Decimal("0.00")
    return _q2((current - previous) * Decimal("100") / previous)


def _compare_lines(prev: PayrollItem | None, cur: PayrollItem) -> list[dict[str, Any]]:
    """Every pay line of either item, matched by code: current order first, then the
    lines only the previous period had."""
    rows: list[dict[str, Any]] = []
    for kind, attr in _KINDS:
        cur_lines = {ln["code"]: ln for ln in (getattr(cur, attr) or [])}
        prev_lines = {ln["code"]: ln for ln in (getattr(prev, attr) or [])} if prev else {}
        for code in list(cur_lines) + [c for c in prev_lines if c not in cur_lines]:
            line = cur_lines.get(code) or prev_lines[code]
            p = _q2(Decimal(prev_lines[code]["amount"])) if code in prev_lines else Decimal("0.00")
            c = _q2(Decimal(cur_lines[code]["amount"])) if code in cur_lines else Decimal("0.00")
            rows.append(
                {
                    "name": line["name"],
                    "kind": kind,
                    "previous_amount": str(p),
                    "current_amount": str(c),
                    "change": str(_q2(c - p)),
                    "change_percent": str(_pct(p, c)),
                }
            )
    return rows
