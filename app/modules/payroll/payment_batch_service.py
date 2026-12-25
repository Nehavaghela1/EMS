"""Package 9 Part B (PAYRUN_SPEC P50-P52): paying an approved run in one or more batches.

A batch groups payment lines of one approved run and is paid from the company's payout
account. Its total is the exact sum of its lines (Decimal, ROUND_HALF_UP to the paisa).
Marking a batch paid is the point of no return: its people are paid and, under the
company's `until_paid` unlock window (D1), the run can no longer be unlocked
(`PayrunStepsService.unlock_run` refuses, naming the batch).

Lives beside `payrun_steps_service.py` so mutation testing can target it on its own.
"""

from __future__ import annotations

import io
import uuid
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.modules.identity.models import User
from app.modules.payroll.models import (
    PayrollItem,
    PayrollPaymentBatch,
    PayrollRun,
    PayrollRunPayment,
    PayrollRunStatus,
)
from app.modules.payroll.payslip_engine import TAX_LINE_CODE
from app.modules.payroll.repository import PaymentBatchRepository
from app.modules.payroll.schemas import (
    ContributionSummary,
    ContributionSummaryRow,
    OutcomeContribution,
    OutcomePayables,
    OutcomeTax,
    PaymentBatchCreate,
    PaymentBatchDetail,
    PaymentBatchEmployee,
    PaymentBatchInstruction,
    PaymentBatchOut,
    PaymentBatchPending,
    PaymentBatchPendingLine,
    PaymentBatchUpdate,
    RunOutcome,
)
from app.modules.payroll.xlsx_export import generate_table_xlsx
from app.modules.platform.service import AuditService

_PAISA = Decimal("0.01")
PAID = "paid"
NOT_PAID = "not_paid"
STATEMENT_FORMATS = ("xlsx", "pdf")
# The income-tax line code the payslip engine writes (payslip_engine.TAX_LINE_CODE).
TAX_COMPONENT = TAX_LINE_CODE
XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def money_sum(amounts: list[Decimal]) -> Decimal:
    """The exact total of some payment amounts, to the paisa, half-up."""
    total = sum(amounts, Decimal("0"))
    return total.quantize(_PAISA, rounding=ROUND_HALF_UP)


def split_component(item: PayrollItem, component: str) -> tuple[Decimal, Decimal, Decimal, bool]:
    """One employee's employee share, employer share and other charges of a component, read
    from the pay lines the engine wrote (`{CODE}`/`{CODE}_EE`, `{CODE}_ER`, anything else).
    The last value says whether the component touched this employee at all."""
    ee: list[Decimal] = []
    er: list[Decimal] = []
    other: list[Decimal] = []
    found = False
    for ln in [*(item.deductions_json or []), *(item.employer_contributions_json or [])]:
        code = str(ln.get("code", ""))
        if code != component and not code.startswith(f"{component}_"):
            continue
        amount = Decimal(str(ln["amount"]))
        found = found or amount != 0
        if code == component or code.endswith("_EE"):
            ee.append(amount)
        elif code.endswith("_ER"):
            er.append(amount)
        else:
            other.append(amount)
    return money_sum(ee), money_sum(er), money_sum(other), found


def masked(last4: str | None) -> str:
    return f"XXXX{last4}" if last4 else ""


class PaymentBatchService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = PaymentBatchRepository(db)
        self.audit = AuditService(db)

    # --- reading -------------------------------------------------------------------

    def _run(self, company_id: uuid.UUID, run_id: uuid.UUID) -> PayrollRun:
        run = self.repo.run(company_id, run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        return run

    def _batch(
        self, company_id: uuid.UUID, run_id: uuid.UUID, batch_id: uuid.UUID
    ) -> PayrollPaymentBatch:
        self._run(company_id, run_id)
        batch = self.repo.get(company_id, run_id, batch_id)
        if batch is None:
            raise NotFoundError("Payment batch not found.")
        return batch

    @staticmethod
    def _payable(line: PayrollRunPayment, item: PayrollItem | None) -> bool:
        """Waiting to be paid: in the payment file, in no batch, not on hold, not paid."""
        return (
            item is not None
            and line.excluded_reason is None
            and line.batch_id is None
            and not item.on_hold
            and item.payment_status != PAID
        )

    def _state(
        self, company_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[list[PayrollRunPayment], dict[uuid.UUID, PayrollItem]]:
        lines = self.repo.lines(company_id, run_id)
        items = {i.employee_id: i for i in self.repo.items(company_id, run_id)}
        return lines, items

    def pending(self, company_id: uuid.UUID, run_id: uuid.UUID) -> PaymentBatchPending:
        self._run(company_id, run_id)
        lines, items = self._state(company_id, run_id)
        waiting = [ln for ln in lines if self._payable(ln, items.get(ln.employee_id))]
        people = self.repo.employees(company_id, [ln.employee_id for ln in waiting])
        return PaymentBatchPending(
            amount=money_sum([ln.amount for ln in waiting]),
            employees=len(waiting),
            lines=[
                PaymentBatchPendingLine(
                    employee_id=ln.employee_id,
                    employee_code=ln.employee_code,
                    name=_name(people.get(ln.employee_id)),
                    amount=ln.amount,
                )
                for ln in waiting
            ],
        )

    def _out(self, batch: PayrollPaymentBatch, count: int) -> PaymentBatchOut:
        return PaymentBatchOut(
            id=batch.id,
            payroll_run_id=batch.payroll_run_id,
            name=batch.name,
            description=batch.description,
            account_bank_name=batch.account_bank_name,
            account_last4=batch.account_last4,
            account_ifsc=batch.account_ifsc,
            status=batch.status,
            total_amount=batch.total_amount,
            employee_count=count,
            marked_paid_at=batch.marked_paid_at,
            created_at=batch.created_at,
        )

    def list_batches(self, company_id: uuid.UUID, run_id: uuid.UUID) -> list[PaymentBatchOut]:
        self._run(company_id, run_id)
        lines = self.repo.lines(company_id, run_id)
        counts: dict[uuid.UUID, int] = defaultdict(int)
        for ln in lines:
            if ln.batch_id is not None:
                counts[ln.batch_id] += 1
        return [self._out(b, counts[b.id]) for b in self.repo.batches(company_id, run_id)]

    def _members(
        self, company_id: uuid.UUID, run_id: uuid.UUID, batch: PayrollPaymentBatch
    ) -> list[PayrollRunPayment]:
        return [ln for ln in self.repo.lines(company_id, run_id) if ln.batch_id == batch.id]

    def detail(
        self, company_id: uuid.UUID, run_id: uuid.UUID, batch_id: uuid.UUID
    ) -> PaymentBatchDetail:
        batch = self._batch(company_id, run_id, batch_id)
        members = self._members(company_id, run_id, batch)
        people = self.repo.employees(company_id, [ln.employee_id for ln in members])
        by_bank: dict[str, list[Decimal]] = defaultdict(list)
        for ln in members:
            by_bank[ln.bank_name or "Unknown bank"].append(ln.amount)
        out = self._out(batch, len(members))
        return PaymentBatchDetail(
            **out.model_dump(),
            instructions=[
                PaymentBatchInstruction(bank_name=name, amount=money_sum(amts), employees=len(amts))
                for name, amts in sorted(by_bank.items())
            ],
            employees=[
                PaymentBatchEmployee(
                    employee_id=ln.employee_id,
                    employee_code=ln.employee_code,
                    name=_name(people.get(ln.employee_id)),
                    bank_name=ln.bank_name,
                    account_last4=ln.account_last4,
                    ifsc_code=ln.ifsc_code,
                    amount=ln.amount,
                )
                for ln in members
            ],
        )

    def outcome(self, company_id: uuid.UUID, run_id: uuid.UUID) -> RunOutcome:
        """P49: the outcome of a finalized run. Payables from the run's payment lines, tax
        and one block per configured statutory component from the pay items."""
        from app.modules.payroll.payrun_steps_service import PayrunStepsService

        run = self._run(company_id, run_id)
        if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError("The payroll outcome is shown once the run is finalized.")
        lines, _ = self._state(company_id, run_id)
        paid = [ln for ln in lines if ln.excluded_reason is None]
        left = [ln for ln in lines if ln.excluded_reason is not None]
        bank = money_sum([ln.amount for ln in paid])
        payables = OutcomePayables(
            bank_transfer=bank,
            bank_transfer_employees=len(paid),
            left_out_employees=len(left),
            left_out_amount=money_sum([ln.amount for ln in left]),
            total=bank,
        )
        items = self.repo.items(company_id, run_id)
        configured = PayrunStepsService(self.db).configured_components(company_id)
        tax: OutcomeTax | None = None
        contributions: list[OutcomeContribution] = []
        for component in configured:
            shares = [split_component(item, component) for item in items]
            ee = [s[0] for s in shares]
            er = [s[1] for s in shares]
            other = [s[2] for s in shares]
            people = sum(1 for s in shares if s[3])
            if component == TAX_COMPONENT:
                tax = OutcomeTax(amount=money_sum(ee + er + other), employees=people)
                continue
            contributions.append(
                OutcomeContribution(
                    component=component,
                    employee_share=money_sum(ee),
                    employer_share=money_sum(er),
                    other_charges=money_sum(other),
                    total=money_sum(ee + er + other),
                    employees=people,
                )
            )
        return RunOutcome(
            run_id=run.id,
            year=run.year,
            month=run.month,
            payables=payables,
            tax=tax,
            contributions=contributions,
        )

    def contribution_summary(
        self, company_id: uuid.UUID, run_id: uuid.UUID, component: str
    ) -> ContributionSummary:
        """P49 "View Summary": one configured component, employee by employee."""
        from app.modules.payroll.payrun_steps_service import PayrunStepsService

        run = self._run(company_id, run_id)
        if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError("The payroll outcome is shown once the run is finalized.")
        if component not in PayrunStepsService(self.db).configured_components(company_id):
            raise NotFoundError("This statutory component is not configured.")
        items = self.repo.items(company_id, run_id)
        people = self.repo.employees(company_id, [it.employee_id for it in items])
        rows: list[ContributionSummaryRow] = []
        for item in items:
            ee, er, other, found = split_component(item, component)
            if not found:
                continue
            emp = people.get(item.employee_id)
            rows.append(
                ContributionSummaryRow(
                    employee_id=item.employee_id,
                    employee_code=emp.employee_code if emp else "",
                    name=_name(emp),
                    employee_share=ee,
                    employer_share=er,
                    other_charges=other,
                    total=money_sum([ee, er, other]),
                )
            )
        rows.sort(key=lambda r: (r.employee_code, r.name))
        return ContributionSummary(
            component=component,
            employee_share=money_sum([r.employee_share for r in rows]),
            employer_share=money_sum([r.employer_share for r in rows]),
            other_charges=money_sum([r.other_charges for r in rows]),
            total=money_sum([r.total for r in rows]),
            rows=rows,
        )

    # --- changing ------------------------------------------------------------------

    def create(self, actor: User, run_id: uuid.UUID, data: PaymentBatchCreate) -> PaymentBatchOut:
        company_id = actor.company_id
        assert company_id is not None
        run = self._run(company_id, run_id)
        if run.status not in (PayrollRunStatus.approved, PayrollRunStatus.paid):
            raise ConflictError("Payment batches are made once the run is finalized.")
        cfg = self.repo.config(company_id)
        if cfg is None or not cfg.payout_enabled or not cfg.payout_account_last4:
            raise ConflictError("Set up the company payout account before making a payment batch.")
        lines, items = self._state(company_id, run_id)
        if data.employee_ids is None:
            chosen = [ln for ln in lines if self._payable(ln, items.get(ln.employee_id))]
            if not chosen:
                raise ConflictError("Nothing in this run is waiting to be paid.")
        else:
            by_employee = {ln.employee_id: ln for ln in lines}
            chosen = []
            for employee_id in dict.fromkeys(data.employee_ids):
                line = by_employee.get(employee_id)
                if line is None:
                    raise NotFoundError("Employee not found in this run.")
                if not self._payable(line, items.get(employee_id)):
                    raise ConflictError(
                        f"{line.employee_code} cannot go in a batch: their salary is already "
                        "batched, paid, on hold or left out of the payment file.",
                        details={"employee_id": str(employee_id)},
                    )
                chosen.append(line)
        total = money_sum([ln.amount for ln in chosen])
        batch = PayrollPaymentBatch(
            company_id=company_id,
            payroll_run_id=run.id,
            name=data.name,
            description=data.description or None,
            account_bank_name=cfg.payout_bank_name,
            account_last4=cfg.payout_account_last4,
            account_ifsc=cfg.payout_ifsc_code,
            status=NOT_PAID,
            total_amount=total,
            created_by=actor.id,
        )
        self.repo.add(batch)
        for ln in chosen:
            ln.batch_id = batch.id
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYMENT_BATCH_CREATED",
            entity_type="payroll_payment_batch",
            entity_id=batch.id,
            details={
                "run_id": str(run.id),
                "name": batch.name,
                "employees": len(chosen),
                "total_amount": str(total),
            },
        )
        self.db.commit()
        self.db.refresh(batch)
        return self._out(batch, len(chosen))

    def _unpaid(
        self, company_id: uuid.UUID, run_id: uuid.UUID, batch_id: uuid.UUID
    ) -> PayrollPaymentBatch:
        batch = self._batch(company_id, run_id, batch_id)
        if batch.status == PAID:
            raise ConflictError("This batch is marked paid; it can no longer be changed.")
        return batch

    def update(
        self, actor: User, run_id: uuid.UUID, batch_id: uuid.UUID, data: PaymentBatchUpdate
    ) -> PaymentBatchOut:
        company_id = actor.company_id
        assert company_id is not None
        batch = self._unpaid(company_id, run_id, batch_id)
        changed = []
        if "name" in data.model_fields_set:
            if not data.name:
                raise ValidationError("A batch needs a name.", details={"field": "name"})
            batch.name = data.name
            changed.append("name")
        if "description" in data.model_fields_set:
            batch.description = data.description or None
            changed.append("description")
        batch.updated_at = utcnow()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYMENT_BATCH_UPDATED",
            entity_type="payroll_payment_batch",
            entity_id=batch.id,
            details={"fields_changed": changed},
        )
        self.db.commit()
        return self._out(batch, len(self._members(company_id, run_id, batch)))

    def delete(self, actor: User, run_id: uuid.UUID, batch_id: uuid.UUID) -> None:
        company_id = actor.company_id
        assert company_id is not None
        batch = self._unpaid(company_id, run_id, batch_id)
        for ln in self._members(company_id, run_id, batch):
            ln.batch_id = None
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYMENT_BATCH_DELETED",
            entity_type="payroll_payment_batch",
            entity_id=batch.id,
            details={"run_id": str(run_id), "name": batch.name},
        )
        self.repo.delete(batch)
        self.db.commit()

    def mark_paid(self, actor: User, run_id: uuid.UUID, batch_id: uuid.UUID) -> PaymentBatchOut:
        """One transaction: the batch and its people are paid, the unlock window closes
        (under `until_paid`; `unlock_run` reads the paid batch), and the audit row."""
        company_id = actor.company_id
        assert company_id is not None
        batch = self._batch(company_id, run_id, batch_id)
        if batch.status == PAID:
            raise ConflictError("This batch is already marked paid.")
        run = self._run(company_id, run_id)
        members = self._members(company_id, run_id, batch)
        items = {i.employee_id: i for i in self.repo.items(company_id, run_id)}
        today = utcnow().date()
        for ln in members:
            item = items.get(ln.employee_id)
            if item is None:
                raise NotFoundError("Payroll item not found.")
            if item.on_hold:
                raise ConflictError(
                    f"{ln.employee_code}'s salary was put on hold after batching; release the "
                    "hold or delete the batch first.",
                    details={"employee_id": str(ln.employee_id)},
                )
            item.payment_status = PAID
            item.paid_on = today
        now = utcnow()
        batch.status = PAID
        batch.marked_paid_by = actor.id
        batch.marked_paid_at = now
        batch.updated_at = now
        if all(i.payment_status == PAID for i in items.values()):
            run.status = PayrollRunStatus.paid
        from app.modules.identity.service import SettingsService

        window = SettingsService(self.db).value(company_id, "payroll.unlock_window")
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYMENT_BATCH_MARKED_PAID",
            entity_type="payroll_payment_batch",
            entity_id=batch.id,
            details={
                "run_id": str(run_id),
                "name": batch.name,
                "employees": len(members),
                "total_amount": str(batch.total_amount),
                "unlock_window_closed": window == "until_paid",
            },
        )
        self.db.commit()
        return self._out(batch, len(members))

    # --- statements ----------------------------------------------------------------

    def statement(
        self, company_id: uuid.UUID, run_id: uuid.UUID, batch_id: uuid.UUID, fmt: str
    ) -> tuple[bytes, str, str]:
        if fmt not in STATEMENT_FORMATS:
            raise ValidationError("Choose xlsx or pdf.", details={"field": "format"})
        run = self._run(company_id, run_id)
        detail = self.detail(company_id, run_id, batch_id)
        title = [
            f"Payment batch: {detail.name}",
            f"Pay period: {run.month:02d}/{run.year}",
            f"Paid from: {detail.account_bank_name or ''} {masked(detail.account_last4)}".strip(),
            f"Total: {detail.total_amount}  Employees: {detail.employee_count}",
        ]
        headers = ["Employee code", "Name", "Bank", "Account", "IFSC", "Amount"]
        rows = [
            [
                e.employee_code,
                e.name,
                e.bank_name or "",
                masked(e.account_last4),
                e.ifsc_code or "",
                str(e.amount),
            ]
            for e in detail.employees
        ]
        rows.append(["", "", "", "", "Total", str(detail.total_amount)])
        stem = f"payment-batch-{run.year}-{run.month:02d}"
        if fmt == "xlsx":
            sheet = generate_table_xlsx("Payment batch", title, headers, rows)
            return sheet, XLSX_MEDIA, f"{stem}.xlsx"
        return _table_pdf(title, headers, rows), "application/pdf", f"{stem}.pdf"


def _name(employee: object | None) -> str:
    if employee is None:
        return ""
    first = getattr(employee, "first_name", "") or ""
    last = getattr(employee, "last_name", "") or ""
    return f"{first} {last}".strip()


def _table_pdf(title: list[str], headers: list[str], rows: list[list[str]]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), title=title[0] if title else "")
    styles = getSampleStyleSheet()
    story: list = [Paragraph(_pdf_escape(line), styles["Normal"]) for line in title]
    story.append(Spacer(1, 12))
    table = Table([headers, *rows], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.grey),
                ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    return buf.getvalue()


def _pdf_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
