"""Package 8: Six-step pay run service layer."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.modules.hr.models import Employee
from app.modules.identity.models import User
from app.modules.payroll.models import (
    PayrollAdjustment,
    PayrollBonus,
    PayrollDeductionRecovery,
    PayrollLopReversal,
    PayrollLopSummary,
    PayrollRun,
    PayrollRunPayment,
    PayrollRunStatus,
    PayrollRunStep,
    PayrollRunUnlock,
    StatutoryConfig,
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


def _next_month(d: date) -> date:
    if d.month == 12:
        return date(d.year + 1, 1, min(d.day, 28))
    return date(d.year, d.month + 1, min(d.day, 28))


class PayrunStepsService:
    """Service for Package 8 six-step pay run operations."""

    def __init__(self, db: Session):
        self.db = db

    def _get_run_or_404(self, company_id: UUID, run_id: UUID) -> PayrollRun:
        stmt = select(PayrollRun).where(
            PayrollRun.id == run_id,
            PayrollRun.company_id == company_id,
        )
        run = (self.db.execute(stmt)).scalar_one_or_none()
        if not run:
            raise NotFoundError(f"PayrollRun {run_id} not found")
        return run

    def _require_employee(self, company_id: UUID, employee_id: UUID) -> None:
        """404 unless the employee belongs to this company. A foreign key alone does not
        stop a row being attached to another company's employee: Postgres checks foreign
        keys without RLS."""
        stmt = select(Employee.id).where(
            Employee.id == employee_id,
            Employee.company_id == company_id,
            Employee.deleted_at.is_(None),
        )
        if self.db.execute(stmt).scalar_one_or_none() is None:
            raise NotFoundError("Employee not found")

    def _get_statutory_config(self, company_id: UUID) -> StatutoryConfig | None:
        stmt = select(StatutoryConfig).where(StatutoryConfig.company_id == company_id)
        return (self.db.execute(stmt)).scalar_one_or_none()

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
        actor = self.db.get(User, actor_id) if actor_id else None
        AuditService(self.db).record(
            company_id=company_id,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )

    def _is_period_finalized(self, company_id: UUID, year: int, month: int) -> bool:
        stmt = select(PayrollRun).where(
            PayrollRun.company_id == company_id,
            PayrollRun.year == year,
            PayrollRun.month == month,
            PayrollRun.status.in_([PayrollRunStatus.approved, PayrollRunStatus.paid]),
            PayrollRun.deleted_at.is_(None),
        )
        return self.db.execute(stmt.limit(1)).first() is not None

    # ── One record for this month's pay (L48) ────────────────────────────────

    def _plan_lines(self, company_id: UUID, *, bonus_id: UUID) -> list[PayrollAdjustment]:
        stmt = select(PayrollAdjustment).where(
            PayrollAdjustment.company_id == company_id,
            PayrollAdjustment.bonus_id == bonus_id,
            PayrollAdjustment.deleted_at.is_(None),
        )
        return list(self.db.execute(stmt).scalars().all())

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
            self.db.add(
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
        stmt = select(PayrollLopSummary).where(
            PayrollLopSummary.company_id == company_id,
            PayrollLopSummary.period_year == year,
            PayrollLopSummary.period_month == month,
        )
        return list((self.db.execute(stmt)).scalars().all())

    def upsert_lop_summary(
        self,
        company_id: UUID,
        actor_id: UUID,
        period_year: int,
        period_month: int,
        employee_id: UUID,
        actual_lop_days: Decimal,
        lop_adjustment_days: Decimal | None,
        comment: str | None,
    ) -> PayrollLopSummary:
        self._require_employee(company_id, employee_id)
        if self._is_period_finalized(company_id, period_year, period_month):
            raise ConflictError("Cannot modify LOP summary on a finalized period.")

        if lop_adjustment_days is not None and not (comment and comment.strip()):
            raise ValidationError("Comment is required when setting an LOP adjustment.")

        adj = lop_adjustment_days or Decimal("0")
        final_lop = _q2(Decimal(actual_lop_days) + Decimal(adj))
        if final_lop < Decimal("0"):
            raise ValidationError("Final LOP days cannot be negative.")

        stmt = select(PayrollLopSummary).where(
            PayrollLopSummary.company_id == company_id,
            PayrollLopSummary.period_year == period_year,
            PayrollLopSummary.period_month == period_month,
            PayrollLopSummary.employee_id == employee_id,
        )
        existing = (self.db.execute(stmt)).scalar_one_or_none()
        if existing:
            existing.actual_lop_days = _q2(Decimal(actual_lop_days))
            existing.lop_adjustment_days = (
                _q2(Decimal(lop_adjustment_days)) if lop_adjustment_days is not None else None
            )
            existing.final_lop_days = final_lop
            existing.comment = comment.strip() if comment else None
            existing.updated_by = actor_id
            row = existing
        else:
            row = PayrollLopSummary(
                company_id=company_id,
                period_year=period_year,
                period_month=period_month,
                employee_id=employee_id,
                actual_lop_days=_q2(Decimal(actual_lop_days)),
                lop_adjustment_days=_q2(Decimal(lop_adjustment_days))
                if lop_adjustment_days is not None
                else None,
                final_lop_days=final_lop,
                comment=comment.strip() if comment else None,
                updated_by=actor_id,
            )
            self.db.add(row)

        self.db.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.lop_summary_saved",
            "payroll_lop_summary",
            row.id,
            {"employee_id": str(employee_id), "period": f"{period_year}-{period_month:02d}"},
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    # ── LOP Reversal ─────────────────────────────────────────────────────────

    def list_lop_reversals(
        self, company_id: UUID, year: int, month: int
    ) -> list[PayrollLopReversal]:
        stmt = select(PayrollLopReversal).where(
            PayrollLopReversal.company_id == company_id,
            PayrollLopReversal.period_year == year,
            PayrollLopReversal.period_month == month,
        )
        return list((self.db.execute(stmt)).scalars().all())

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

        row = PayrollLopReversal(
            company_id=company_id,
            period_year=period_year,
            period_month=period_month,
            source_period_year=source_period_year,
            source_period_month=source_period_month,
            employee_id=employee_id,
            reversed_days=_q2(Decimal(reversed_days)),
            comment=comment.strip(),
            created_by=actor_id,
        )
        self.db.add(row)
        self.db.flush()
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
            },
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    # ── Bonuses ──────────────────────────────────────────────────────────────

    def list_bonuses(
        self, company_id: UUID, year: int | None = None, month: int | None = None
    ) -> list[PayrollBonus]:
        stmt = select(PayrollBonus).where(PayrollBonus.company_id == company_id)
        rows = list((self.db.execute(stmt)).scalars().all())
        if year is not None and month is not None:
            rows = [r for r in rows if r.payout_date.year == year and r.payout_date.month == month]
        return rows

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
        self.db.add(row)
        self.db.flush()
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
        self.db.refresh(row)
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
        stmt = select(PayrollBonus).where(
            PayrollBonus.id == bonus_id,
            PayrollBonus.company_id == company_id,
        )
        bonus = (self.db.execute(stmt)).scalar_one_or_none()
        if not bonus:
            raise NotFoundError(f"PayrollBonus {bonus_id} not found")
        if any(
            line.status != "pending" for line in self._plan_lines(company_id, bonus_id=bonus.id)
        ):
            raise ConflictError("This bonus is already in a payroll run and cannot be changed.")

        bonus.pay_action = pay_action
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
                self.db.add(next_bonus)
                self.db.flush()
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
        self.db.refresh(bonus)
        return bonus

    # ── Deduction Recoveries ─────────────────────────────────────────────────

    def list_recoveries(self, company_id: UUID) -> list[PayrollDeductionRecovery]:
        stmt = select(PayrollDeductionRecovery).where(
            PayrollDeductionRecovery.company_id == company_id
        )
        return list((self.db.execute(stmt)).scalars().all())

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
        total = _q2(Decimal(total_amount))
        if total <= Decimal("0") or instalment_count <= 0:
            raise ValidationError("Total amount and instalment count must be positive.")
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
        self.db.add(row)
        self.db.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.recovery_created",
            "payroll_deduction_recovery",
            row.id,
            {"employee_id": str(employee_id), "instalment_count": instalment_count},
        )
        self.db.commit()
        self.db.refresh(row)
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
        stmt = select(PayrollDeductionRecovery).where(
            PayrollDeductionRecovery.id == recovery_id,
            PayrollDeductionRecovery.company_id == company_id,
        )
        rec = (self.db.execute(stmt)).scalar_one_or_none()
        if not rec:
            raise NotFoundError(f"PayrollDeductionRecovery {recovery_id} not found")

        cfg = self._get_statutory_config(company_id)
        floor = cfg.min_net_pay_floor if cfg else Decimal("0.00")

        planned = min(rec.instalment_amount, rec.outstanding)
        max_allowed = max(Decimal("0.00"), _q2(Decimal(employee_net_pay) - Decimal(floor)))
        actual_deducted = min(planned, max_allowed)
        if actual_deducted < planned:
            rec.floor_adjusted = True

        actual_deducted = _q2(actual_deducted)
        rec.recovered_to_date = _q2(rec.recovered_to_date + actual_deducted)
        rec.outstanding = _q2(rec.outstanding - actual_deducted)
        if actual_deducted > Decimal("0"):
            self.db.add(
                PayrollAdjustment(
                    company_id=company_id,
                    employee_id=rec.employee_id,
                    month=month,
                    kind="deduction",
                    category="recovery",
                    label=f"Recovery {rec.origin_type} {rec.origin_id}"[:100],
                    amount=actual_deducted,
                    taxable=False,
                    status="included" if run_id else "pending",
                    payroll_run_id=run_id,
                    recovery_id=rec.id,
                    created_by=actor_id,
                )
            )
        self._audit(
            company_id,
            actor_id,
            "payroll.recovery_instalment_taken",
            "payroll_deduction_recovery",
            rec.id,
            {"month": month.strftime("%Y-%m"), "floor_adjusted": rec.floor_adjusted},
        )
        self.db.commit()
        self.db.refresh(rec)
        return rec, actual_deducted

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
        cfg = self._get_statutory_config(company_id)
        unlock_window = cfg.unlock_window if cfg else "until_paid"
        requires_approval = cfg.unlock_requires_approval if cfg else False

        if unlock_window == "never":
            self._refuse_unlock(
                company_id,
                actor_id,
                run_id,
                "policy_never",
                ConflictError("Unlock refused by company policy: unlock_window is 'never'."),
            )

        if unlock_window == "until_paid":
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
            self.db.add(unlock)
            self.db.flush()
            self._audit(
                company_id,
                actor_id,
                "payroll.run_unlock_requested",
                "payroll_run",
                run_id,
                {"outcome": "pending_approval", "unlock_id": str(unlock.id)},
            )
            self.db.commit()
            self.db.refresh(unlock)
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
        self.db.add(unlock)
        run.status = PayrollRunStatus.draft
        self.db.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.run_unlocked",
            "payroll_run",
            run_id,
            {"outcome": "unlocked", "unlock_id": str(unlock.id)},
        )
        self.db.commit()
        self.db.refresh(unlock)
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

        stmt = select(PayrollRunStep).where(
            PayrollRunStep.company_id == company_id,
            PayrollRunStep.run_id == run_id,
        )
        existing = {s.step_key: s for s in (self.db.execute(stmt)).scalars().all()}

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

        stmt = select(PayrollRunStep).where(
            PayrollRunStep.company_id == company_id,
            PayrollRunStep.run_id == run_id,
            PayrollRunStep.step_key == step_key,
        )
        row = (self.db.execute(stmt)).scalar_one_or_none()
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
            self.db.add(row)
        self.db.flush()
        self._audit(
            company_id,
            actor_id,
            "payroll.run_step_completed",
            "payroll_run",
            run_id,
            {"step_key": step_key},
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    # ── Net Salary Review & Compare Drawer (8.6) ─────────────────────────────

    def get_net_salary_review(self, company_id: UUID, run_id: UUID) -> list[dict[str, Any]]:
        run = self._get_run_or_404(company_id, run_id)
        stmt = select(PayrollRunPayment).where(
            PayrollRunPayment.company_id == company_id,
            PayrollRunPayment.payroll_run_id == run_id,
        )
        payments = list((self.db.execute(stmt)).scalars().all())
        results = []
        for p in payments:
            curr_gross = _q2(Decimal(p.amount or 0))
            prev_gross = Decimal("0.00")
            pct = Decimal("0.00")
            reasons = ["Processed for first time"]
            results.append(
                {
                    "employee_id": str(p.employee_id),
                    "previous_gross": str(prev_gross),
                    "previous_payable_days": "0.00",
                    "previous_lop_days": "0.00",
                    "current_gross": str(curr_gross),
                    "current_payable_days": "30.00",
                    "current_lop_days": "0.00",
                    "percent_change": str(pct),
                    "reasons": reasons,
                    "period_year": run.year,
                    "period_month": run.month,
                }
            )
        return results

    def get_employee_compare(
        self, company_id: UUID, run_id: UUID, employee_id: UUID
    ) -> list[dict[str, Any]]:
        self._get_run_or_404(company_id, run_id)
        stmt = select(PayrollRunPayment).where(
            PayrollRunPayment.company_id == company_id,
            PayrollRunPayment.payroll_run_id == run_id,
            PayrollRunPayment.employee_id == employee_id,
        )
        p = (self.db.execute(stmt)).scalar_one_or_none()
        if not p:
            raise NotFoundError(f"PayrollRunPayment for employee {employee_id} not found")
        gross = _q2(Decimal(p.amount or 0))
        deductions = Decimal("0.00")
        net = _q2(Decimal(p.amount or 0))
        return [
            {
                "name": "Gross Earnings",
                "previous_amount": "0.00",
                "current_amount": str(gross),
                "change": str(gross),
                "change_percent": "100.00" if gross > 0 else "0.00",
            },
            {
                "name": "Total Deductions",
                "previous_amount": "0.00",
                "current_amount": str(deductions),
                "change": str(deductions),
                "change_percent": "100.00" if deductions > 0 else "0.00",
            },
            {
                "name": "Net Pay",
                "previous_amount": "0.00",
                "current_amount": str(net),
                "change": str(net),
                "change_percent": "100.00" if net > 0 else "0.00",
            },
        ]
