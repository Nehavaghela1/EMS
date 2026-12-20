"""Package 9 Part E (PAYROLL_SPEC L22): the payroll dashboard.

Read-only: it reports and links; it changes nothing. Every figure is computed here (Rule
13), including the chart series, and every figure respects the department and location
filter. Nothing is tied to one country: the statutory blocks are the company's configured
components, and a due date shows only when the company has set one.

Not shown because the product has no such thing yet (BLOCKERS B18): pay groups, business
units, expense bills apart from claims, tax declarations awaiting proof.
"""

from __future__ import annotations

import calendar
import uuid
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.core.timezone import company_today
from app.modules.hr.models import Employee
from app.modules.payroll.models import PayrollItem, PayrollRun
from app.modules.payroll.payment_batch_service import TAX_COMPONENT, money_sum, split_component
from app.modules.payroll.repository import (
    PayrollDashboardRepository,
    PayrollRunValidationRepository,
    StatutoryConfigRepository,
)
from app.modules.payroll.schemas import (
    DashboardComponent,
    DashboardCost,
    DashboardPeriod,
    DashboardPerson,
    DashboardRow,
    DashboardSlice,
    DashboardSplit,
    DashboardTrendPoint,
    DashboardWaiting,
    PayrollDashboard,
)

TREND_PERIODS = 12
_PAISA = Decimal("0.01")
_NONE = "Not set"


def _lines_total(item: PayrollItem, field: str) -> Decimal:
    return money_sum([Decimal(str(ln["amount"])) for ln in getattr(item, field) or []])


def _cost(items: list[PayrollItem]) -> DashboardCost:
    gross = money_sum([Decimal(i.gross_salary) for i in items])
    er = money_sum([_lines_total(i, "employer_contributions_json") for i in items])
    return DashboardCost(gross=gross, employer_contributions=er, total=money_sum([gross, er]))


def _name(emp: Employee) -> str:
    return " ".join(p for p in (emp.first_name, emp.last_name) if p)


def _due(year: int, month: int, day: int | None) -> date | None:
    """The given day of the month after the period, or None when the company set none."""
    if day is None:
        return None
    y, m = (year + 1, 1) if month == 12 else (year, month + 1)
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


class PayrollDashboardService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = PayrollDashboardRepository(db)

    def _slices(
        self, rows: list[tuple[PayrollItem, Employee, str | None, str | None]], by: str
    ) -> list[DashboardSlice]:
        groups: dict[tuple[uuid.UUID | None, str], list[PayrollItem]] = defaultdict(list)
        for item, emp, dept, loc in rows:
            if by == "department":
                key = (emp.department_id, dept or _NONE)
            else:
                key = (emp.location_id, loc or _NONE)
            groups[key].append(item)
        out = [
            DashboardSlice(
                id=key[0], name=key[1], total_cost=_cost(items).total, headcount=len(items)
            )
            for key, items in groups.items()
        ]
        return sorted(out, key=lambda s: (-s.total_cost, s.name))

    def dashboard(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID | None,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
    ) -> PayrollDashboard:
        run = self.repo.run(company_id, run_id)
        if run is None:
            if run_id is not None:
                raise NotFoundError("Payroll run not found.")
            return PayrollDashboard(
                period=None,
                waiting=[],
                trend=[],
                by_department=[],
                by_location=[],
                split=None,
                statutory=[],
                joiners=[],
                leavers=[],
            )
        from app.modules.payroll.payrun_steps_service import PayrunStepsService

        steps_svc = PayrunStepsService(self.db)
        rows = self.repo.items(company_id, [run.id], department_id, location_id)
        items = [r[0] for r in rows]
        people = self.repo.employees(company_id, department_id, location_id)
        ids = {e.id for e in people}
        first = date(run.year, run.month, 1)
        last = date(run.year, run.month, calendar.monthrange(run.year, run.month)[1])
        eligible = [
            e
            for e in people
            if e.hire_date <= last
            and (e.is_active or (e.last_working_date is not None and e.last_working_date >= first))
        ]
        steps = steps_svc.get_steps(company_id, run.id)["steps"]
        period = DashboardPeriod(
            run_id=run.id,
            year=run.year,
            month=run.month,
            period_start=first,
            period_end=last,
            status=str(getattr(run.status, "value", run.status)),
            steps_done=sum(1 for s in steps if s["completed"]),
            steps_total=len(steps),
            employees_in_run=len(items),
            processed=len(items),
            eligible=len(eligible),
            cost=_cost(items),
        )

        # Band 2: what is waiting, zero shown as zero.
        run_type = str(getattr(run.run_type, "value", run.run_type))
        findings = PayrollRunValidationRepository(self.db).for_period(
            company_id, run.year, run.month, run_type
        )
        filtered = department_id is not None or location_id is not None

        def mine(v: object) -> bool:
            emp_id = getattr(v, "employee_id", None)
            return emp_id in ids if emp_id is not None else not filtered

        cannot = sum(
            1 for v in findings if v.severity == "error" and v.overridden_at is None and mine(v)
        )
        overrides = sum(1 for v in findings if v.overridden_at is not None and mine(v))
        fnf_due = sum(
            1
            for e in people
            if e.last_working_date is not None
            and first <= e.last_working_date <= last
            and e.fnf_settled_at is None
        )
        waiting = [
            DashboardWaiting(
                key="cannot_process",
                label="Salaries that cannot process",
                count=cannot,
                link="/payroll/run",
            ),
            DashboardWaiting(
                key="claims",
                label="Claims awaiting approval",
                count=self.repo.pending_claims(company_id, ids),
                link="/payroll/reimbursements",
            ),
            DashboardWaiting(
                key="fnf_due",
                label="F&F settlements due this period",
                count=fnf_due,
                link="/payroll/fnf",
            ),
            DashboardWaiting(
                key="on_hold",
                label="Employees on hold",
                count=self.repo.holds(company_id, first, ids),
                link="/payroll/inputs",
            ),
            DashboardWaiting(
                key="overrides",
                label="Overrides entered this period",
                count=overrides,
                link="/payroll/run",
            ),
        ]

        # Band 3: the last twelve periods, oldest first.
        recent = self.repo.recent_runs(company_id, run.year, run.month, TREND_PERIODS)
        by_run: dict[uuid.UUID, list[PayrollItem]] = defaultdict(list)
        for item, *_ in self.repo.items(
            company_id, [r.id for r in recent], department_id, location_id
        ):
            by_run[item.payroll_run_id].append(item)
        trend = []
        for r in sorted(recent, key=lambda x: (x.year, x.month)):
            its = by_run.get(r.id, [])
            total = _cost(its).total
            per_head = (
                (total / len(its)).quantize(_PAISA, rounding=ROUND_HALF_UP)
                if its
                else Decimal("0.00")
            )
            trend.append(
                DashboardTrendPoint(
                    run_id=r.id,
                    year=r.year,
                    month=r.month,
                    total_cost=total,
                    headcount=len(its),
                    cost_per_head=per_head,
                )
            )

        # Band 4 and band 6: configured components only.
        cfg = StatutoryConfigRepository(self.db).get_by_company(company_id)
        due_days = (cfg.statutory_due_days if cfg else None) or {}
        today = company_today(self.db, company_id)
        statutory = []
        for component in steps_svc.configured_components(company_id):
            shares = [split_component(i, component) for i in items]
            amount = money_sum([money_sum([s[0], s[1], s[2]]) for s in shares])
            due = _due(run.year, run.month, due_days.get(component))
            statutory.append(
                DashboardComponent(
                    component=component,
                    amount=amount,
                    employees=sum(1 for s in shares if s[3]),
                    due_date=due,
                    overdue=due is not None and due < today,
                )
            )
        split = DashboardSplit(
            earnings=money_sum([_lines_total(i, "earnings_json") for i in items]),
            deductions=money_sum([_lines_total(i, "deductions_json") for i in items]),
            contributions=money_sum(
                [_lines_total(i, "employer_contributions_json") for i in items]
            ),
        )

        # Band 5: joiners and leavers (the movement itself is the net-salary review).
        joiners = [
            DashboardPerson(
                employee_id=e.id, employee_code=e.employee_code, name=_name(e), on=e.hire_date
            )
            for e in people
            if first <= e.hire_date <= last
        ]
        leavers = [
            DashboardPerson(
                employee_id=e.id,
                employee_code=e.employee_code,
                name=_name(e),
                on=e.last_working_date,
            )
            for e in people
            if e.last_working_date is not None and first <= e.last_working_date <= last
        ]
        return PayrollDashboard(
            period=period,
            waiting=waiting,
            trend=trend,
            by_department=self._slices(rows, "department"),
            by_location=self._slices(rows, "location"),
            split=split,
            statutory=[s for s in statutory if s.component != TAX_COMPONENT]
            + [s for s in statutory if s.component == TAX_COMPONENT],
            joiners=sorted(joiners, key=lambda p: (p.on, p.employee_code)),
            leavers=sorted(leavers, key=lambda p: (p.on, p.employee_code)),
        )

    def rows(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
    ) -> list[DashboardRow]:
        """The rows behind a chart: one per employee of the run, under the same filter."""
        run: PayrollRun | None = self.repo.run(company_id, run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        out = []
        for item, emp, dept, loc in self.repo.items(
            company_id, [run.id], department_id, location_id
        ):
            cost = _cost([item])
            out.append(
                DashboardRow(
                    employee_id=emp.id,
                    employee_code=emp.employee_code,
                    name=_name(emp),
                    department=dept,
                    location=loc,
                    gross=cost.gross,
                    employer_contributions=cost.employer_contributions,
                    total_cost=cost.total,
                )
            )
        return out
