"""Package 9 Part F (PAYROLL_SPEC L35-L44): the employee's own payroll, under My Space.

Every method resolves the caller's own employee record from the verified user and never
takes an employee id from the request, so it can never show another employee or a company
figure. A payslip is shown only if the employee may see it (`payslip_visible`); a finalized
month that is not yet released is reported as "not yet released", never as missing (F1).
Nothing here changes anything (F6).
"""

from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.modules.hr.models import Employee
from app.modules.hr.repository import EmployeeRepository
from app.modules.identity.models import User
from app.modules.payroll.payrun_steps_service import _compare_lines
from app.modules.payroll.payslip_release_service import ON_FINALIZE, payslip_visible
from app.modules.payroll.repository import MyPayRepository, StatutoryConfigRepository
from app.modules.payroll.schemas import (
    MyPayExplained,
    MyPayLine,
    MyRecovery,
    MyRecoveryInstalment,
    MySalaryStructure,
    MyStructureLine,
    MyUnreleasedMonth,
)

_PAISA = Decimal("0.01")
_TWELVE = Decimal("12")
_NOTES = {
    "earning": "Part of your pay each month.",
    "deduction": "Taken from your pay each month.",
    "employer_contribution": "Paid by the company on top of your pay; part of your package.",
    "statutory": "Worked out by payroll each month from the rules that apply to you.",
}


def _q(value: Decimal) -> Decimal:
    return value.quantize(_PAISA, rounding=ROUND_HALF_UP)


class MyPayService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = MyPayRepository(db)

    def _me(self, actor: User) -> Employee:
        assert actor.company_id is not None
        own = EmployeeRepository(self.db).get_by_user_id(actor.company_id, actor.id)
        if own is None:
            raise NotFoundError("You have no employee record in this company.")
        return own

    def _mode(self, company_id: uuid.UUID) -> str:
        cfg = StatutoryConfigRepository(self.db).get_by_company(company_id)
        return cfg.payslip_release if cfg else ON_FINALIZE

    def unreleased(self, actor: User) -> list[MyUnreleasedMonth]:
        """F1: finalized months whose payslip the employee cannot see yet."""
        me = self._me(actor)
        mode = self._mode(me.company_id)
        out = []
        for item, run in self.repo.finalized_items(me.company_id, me.id):
            item.payroll_run = run
            if not payslip_visible(item, mode):
                out.append(MyUnreleasedMonth(year=run.year, month=run.month))
        return out

    def explain(self, actor: User, payroll_item_id: uuid.UUID) -> MyPayExplained:
        """F2: this payslip's lines against the employee's previous visible payslip."""
        me = self._me(actor)
        mode = self._mode(me.company_id)
        visible = []
        for item, run in self.repo.finalized_items(me.company_id, me.id):
            item.payroll_run = run
            if payslip_visible(item, mode):
                visible.append((item, run))
        idx = next((i for i, (it, _) in enumerate(visible) if it.id == payroll_item_id), None)
        if idx is None:
            raise NotFoundError("Payslip not found.")
        cur, run = visible[idx]
        prev_pair = visible[idx + 1] if idx + 1 < len(visible) else None
        prev = prev_pair[0] if prev_pair else None
        lines = [
            MyPayLine(
                name=r["name"],
                kind=r["kind"],
                previous_amount=Decimal(r["previous_amount"]),
                current_amount=Decimal(r["current_amount"]),
                change=Decimal(r["change"]),
            )
            for r in _compare_lines(prev, cur)
        ]
        reasons: list[str] = []
        if prev is None:
            reasons.append("This is your first payslip here, so there is nothing to compare.")
        else:
            lop_now, lop_then = Decimal(cur.lop_days), Decimal(prev.lop_days)
            if lop_now != lop_then:
                reasons.append(
                    f"Loss-of-pay days went from {_fmt_days(lop_then)} to {_fmt_days(lop_now)}."
                )
            for ln in lines:
                if ln.change == 0:
                    continue
                if ln.previous_amount == 0:
                    reasons.append(f"New this month: {ln.name}.")
                elif ln.current_amount == 0:
                    reasons.append(f"Not on this month's payslip: {ln.name}.")
                else:
                    word = "went up" if ln.change > 0 else "went down"
                    reasons.append(f"{ln.name} {word}.")
        prev_run = prev_pair[1] if prev_pair else None
        return MyPayExplained(
            payroll_item_id=cur.id,
            year=run.year,
            month=run.month,
            gross=_q(Decimal(cur.gross_salary)),
            total_deductions=_q(Decimal(cur.total_deductions)),
            net=_q(Decimal(cur.net_salary)),
            lop_days=Decimal(cur.lop_days),
            previous_year=prev_run.year if prev_run else None,
            previous_month=prev_run.month if prev_run else None,
            previous_net=_q(Decimal(prev.net_salary)) if prev else None,
            previous_lop_days=Decimal(prev.lop_days) if prev else None,
            net_change=_q(Decimal(cur.net_salary) - Decimal(prev.net_salary)) if prev else None,
            lines=lines,
            reasons=reasons,
        )

    def structure(self, actor: User) -> MySalaryStructure:
        """F3: the employee's annual package by component, read-only."""
        from app.modules.payroll.service import EmployeeSalaryService

        me = self._me(actor)
        assert actor.company_id is not None
        salary, structure, earnings, deductions, _gross = EmployeeSalaryService(
            self.db
        ).get_current_salary(actor.company_id, me.id, actor)
        lines = []
        for c in [*earnings, *deductions]:
            kind = str(getattr(c.type, "value", c.type))
            # The structure resolves each component against the annual CTC.
            annual = None if c.amount is None else _q(Decimal(c.amount))
            lines.append(
                MyStructureLine(
                    code=c.code,
                    name=c.name,
                    type=kind,
                    annual_amount=annual,
                    monthly_amount=None if annual is None else _q(annual / _TWELVE),
                    note=_NOTES["statutory"] if c.amount is None else _NOTES.get(kind, ""),
                )
            )
        return MySalaryStructure(
            structure_name=structure.name,
            annual_ctc=_q(Decimal(salary.ctc)),
            effective_from=salary.effective_from,
            lines=lines,
        )

    def recoveries(self, actor: User) -> list[MyRecovery]:
        """F4: the employee's loans and advances being recovered, and which payslip each
        instalment came off. An instalment the net-pay floor made smaller is marked."""
        me = self._me(actor)
        recs = self.repo.recoveries(me.company_id, me.id)
        taken = self.repo.instalments(me.company_id, [r.id for r in recs])
        out = []
        for rec in recs:
            rows = [(adj, run) for adj, run in taken if adj.recovery_id == rec.id]
            instalments = []
            for n, (adj, run) in enumerate(rows):
                last = n == len(rows) - 1 and rec.outstanding == 0
                instalments.append(
                    MyRecoveryInstalment(
                        year=run.year,
                        month=run.month,
                        amount=_q(Decimal(adj.amount)),
                        reduced_by_net_pay_floor=(
                            Decimal(adj.amount) < Decimal(rec.instalment_amount) and not last
                        ),
                    )
                )
            out.append(
                MyRecovery(
                    kind=rec.origin_type,
                    total_amount=_q(Decimal(rec.total_amount)),
                    instalment_amount=_q(Decimal(rec.instalment_amount)),
                    recovered_to_date=_q(Decimal(rec.recovered_to_date)),
                    outstanding=_q(Decimal(rec.outstanding)),
                    floor_adjusted=bool(rec.floor_adjusted),
                    instalments=instalments,
                )
            )
        return out


def _fmt_days(d: Decimal) -> str:
    return str(d.normalize()) if d == d.to_integral() else str(d)
