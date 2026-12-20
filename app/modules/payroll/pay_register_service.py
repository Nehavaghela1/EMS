"""Package 9 Part D (PAYRUN_SPEC P54): the pay register of a finalized run.

One row per employee, every pay component the run wrote as its own column (earnings,
deductions, employer contributions, in the order the run first wrote them), and a last
column with every warning raised for that employee during the run: validation-log
warnings, overridden errors (with who-said-why reason), a statutory override that changed
how the employee was computed, and a salary hold. Money is the run's own Decimal figures,
never recomputed here. Bank details never appear.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.modules.identity.models import User
from app.modules.payroll.models import PayrollItem, PayrollRunStatus
from app.modules.payroll.payment_batch_service import XLSX_MEDIA, money_sum
from app.modules.payroll.repository import (
    PaymentBatchRepository,
    PayrollHoldRepository,
    PayrollRunValidationRepository,
    StatutoryOverrideRepository,
)
from app.modules.payroll.xlsx_export import generate_table_xlsx
from app.modules.platform.service import AuditService

REGISTER_MEDIA = XLSX_MEDIA
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def _columns(items: list[PayrollItem], field: str) -> list[tuple[str, str]]:
    """Every (code, label) the run wrote under one kind of line, first-seen order."""
    seen: dict[str, str] = {}
    for item in items:
        for ln in getattr(item, field) or []:
            code = str(ln.get("code", ""))
            if code and code not in seen:
                seen[code] = str(ln.get("name") or code)
    return list(seen.items())


def _amount(item: PayrollItem, field: str, code: str) -> Decimal:
    return money_sum(
        [Decimal(str(ln["amount"])) for ln in getattr(item, field) or [] if ln.get("code") == code]
    )


def _override_text(row: object) -> str | None:
    parts: list[str] = []
    for attr, label in (("pf_enabled", "PF"), ("esi_enabled", "ESI"), ("pt_enabled", "PT")):
        value = getattr(row, attr, None)
        if value is not None:
            parts.append(f"{label} {'on' if value else 'off'}")
    regime = getattr(row, "tax_regime", None)
    if regime:
        parts.append(f"tax regime {regime}")
    if not parts:
        return None
    note = getattr(row, "note", None)
    return "Statutory override: " + ", ".join(parts) + (f" ({note})" if note else "")


class PayRegisterService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = PaymentBatchRepository(db)

    def table(
        self, company_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[str, list[str], list[list[str]]]:
        """(period label, headers, rows) of the register. Rows sorted by employee number."""
        run = self.repo.run(company_id, run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError("The pay register is ready once the run is finalized.")
        items = self.repo.items(company_id, run_id)
        people = self.repo.employees(company_id, [it.employee_id for it in items])
        earn = _columns(items, "earnings_json")
        ded = _columns(items, "deductions_json")
        er = _columns(items, "employer_contributions_json")

        warnings: dict[uuid.UUID, list[str]] = {}
        run_type = getattr(run.run_type, "value", str(run.run_type))
        for v in PayrollRunValidationRepository(self.db).for_period(
            company_id, run.year, run.month, run_type
        ):
            if v.employee_id is None:
                continue
            if v.severity == "warning":
                warnings.setdefault(v.employee_id, []).append(v.message)
            elif v.overridden_at is not None:
                warnings.setdefault(v.employee_id, []).append(
                    f"Overridden: {v.message} Reason: {v.override_reason or '—'}"
                )
        in_run = {it.employee_id for it in items}
        for row in StatutoryOverrideRepository(self.db).list_all(company_id):
            text = _override_text(row)
            if text and row.employee_id in in_run:
                warnings.setdefault(row.employee_id, []).append(text)
        for hold in PayrollHoldRepository(self.db).list_month(
            company_id, date(run.year, run.month, 1)
        ):
            if hold.released_at is None:
                warnings.setdefault(hold.employee_id, []).append(f"Salary on hold: {hold.reason}")

        headers = [
            "Employee Number",
            "Employee Name",
            "Working Days",
            "LOP Days",
            *[label for _, label in earn],
            "Gross",
            *[label for _, label in ded],
            "Total Deductions",
            "Net Pay",
            *[label for _, label in er],
            "Employer Cost",
            "Warnings",
        ]
        rows: list[list[str]] = []
        for it in items:
            emp = people.get(it.employee_id)
            code = emp.employee_code if emp else ""
            name = " ".join(
                p for p in (getattr(emp, "first_name", ""), getattr(emp, "last_name", "")) if p
            )
            rows.append(
                [
                    code,
                    name,
                    str(it.working_days),
                    str(it.lop_days),
                    *[str(_amount(it, "earnings_json", c)) for c, _ in earn],
                    str(it.gross_salary),
                    *[str(_amount(it, "deductions_json", c)) for c, _ in ded],
                    str(it.total_deductions),
                    str(it.net_salary),
                    *[str(_amount(it, "employer_contributions_json", c)) for c, _ in er],
                    str(it.employer_cost),
                    " | ".join(warnings.get(it.employee_id, [])),
                ]
            )
        rows.sort(key=lambda r: (r[0], r[1]))
        return f"{_MONTHS[run.month - 1]} {run.year}", headers, rows

    def xlsx(self, actor: User, run_id: uuid.UUID) -> tuple[str, bytes]:
        """The register as Excel. Every salary of the period leaves the system here, so
        the download is audited (who, which run, how many rows) in its own commit."""
        company_id = actor.company_id
        assert company_id is not None
        period, headers, rows = self.table(company_id, run_id)
        content = generate_table_xlsx("Pay Register", [f"Pay Register — {period}"], headers, rows)
        AuditService(self.db).record(
            company_id=company_id,
            actor=actor,
            action="PAY_REGISTER_EXPORTED",
            entity_type="payroll_run",
            entity_id=run_id,
            details={"rows": len(rows), "period": period},
        )
        self.db.commit()
        return f"pay-register-{period.replace(' ', '-').lower()}.xlsx", content
