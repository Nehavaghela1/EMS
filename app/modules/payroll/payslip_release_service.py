"""Package 9 Part C (PAYRUN_SPEC P53): managing the payslips of a finalized run.

Release shows a payslip on the employee's own My Payslips; Hold Back is its exact opposite
and hides it again. Both are bulk and audited. A company either shows payslips as soon as
the run is finalized ("on_finalize", the behaviour before this package) or only once
released ("manual"); a held payslip is hidden under either.

C2: releasing a payslip by hand closes the run's unlock window under `until_paid`, in the
same transaction (`PayrunStepsService.unlock_run` refuses once any payslip was released).

C1: delivery is a channel interface. Email is implemented; SMS and WhatsApp are registered
but report themselves not configured, so the screen offers no button for them.
"""

from __future__ import annotations

import io
import uuid
import zipfile
from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.modules.identity.models import User
from app.modules.payroll.models import PayrollItem, PayrollRun, PayrollRunStatus
from app.modules.payroll.repository import (
    PaymentBatchRepository,
    PayslipReleaseRepository,
)
from app.modules.payroll.schemas import (
    PayslipActionResult,
    PayslipChannelOut,
    PayslipDeliveryResult,
    PayslipRow,
    PayslipSkipped,
)
from app.modules.platform.service import AuditService

RELEASED = "released"
HELD = "held"
ON_FINALIZE = "on_finalize"
FINAL = (PayrollRunStatus.approved, PayrollRunStatus.paid)
# A zip of payslip PDFs is built in the request; more than this is a background job.
GENERATE_LIMIT = 200


def payslip_visible(item: PayrollItem, release_mode: str) -> bool:
    """Whether the employee may see this payslip: a finalized run, not held back, and
    released by hand unless the company releases on finalize."""
    run = item.payroll_run
    if run is None or run.status not in FINAL:
        return False
    if item.payslip_state == HELD:
        return False
    if item.payslip_state == RELEASED:
        return True
    return release_mode == ON_FINALIZE


@dataclass
class DeliveryResult:
    sent: list[uuid.UUID] = field(default_factory=list)
    skipped: dict[uuid.UUID, str] = field(default_factory=dict)


class PayslipChannel(Protocol):
    key: str
    label: str

    def is_configured(self, company_id: uuid.UUID) -> bool: ...

    def send(
        self, actor: User, run_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> DeliveryResult: ...


class EmailPayslipChannel:
    key = "email"
    label = "Send Payslips by email"

    def __init__(self, db: Session):
        self.db = db

    def is_configured(self, company_id: uuid.UUID) -> bool:
        return True

    def send(self, actor: User, run_id: uuid.UUID, employee_ids: list[uuid.UUID]) -> DeliveryResult:
        from app.modules.payroll.service import PayrollRunService

        assert actor.company_id is not None
        res = PayrollRunService(self.db).send_payslips(
            actor.company_id, run_id, employee_ids, actor
        )
        out = DeliveryResult()
        for r in res.recipients:
            if r.status == "queued":
                out.sent.append(r.employee_id)
            else:
                out.skipped[r.employee_id] = r.reason or "Not sent"
        return out


class _NoProviderChannel:
    """A channel with no provider yet: registered so adding one needs no screen change."""

    key = ""
    label = ""

    def __init__(self, db: Session):
        self.db = db

    def is_configured(self, company_id: uuid.UUID) -> bool:
        return False

    def send(self, actor: User, run_id: uuid.UUID, employee_ids: list[uuid.UUID]) -> DeliveryResult:
        raise ConflictError(f"{self.label} is not set up for this company.")


class SmsPayslipChannel(_NoProviderChannel):
    key = "sms"
    label = "Send Payslips by SMS"


class WhatsappPayslipChannel(_NoProviderChannel):
    key = "whatsapp"
    label = "Send Payslips on WhatsApp"


CHANNELS: tuple[type[EmailPayslipChannel] | type[_NoProviderChannel], ...] = (
    EmailPayslipChannel,
    SmsPayslipChannel,
    WhatsappPayslipChannel,
)


class PayslipReleaseService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = PayslipReleaseRepository(db)
        self.runs = PaymentBatchRepository(db)
        self.audit = AuditService(db)

    def _run(self, company_id: uuid.UUID, run_id: uuid.UUID) -> PayrollRun:
        run = self.runs.run(company_id, run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status not in FINAL:
            raise ConflictError("Payslips are managed once the run is finalized.")
        return run

    def _mode(self, company_id: uuid.UUID) -> str:
        cfg = self.runs.config(company_id)
        return cfg.payslip_release if cfg else ON_FINALIZE

    def rows(
        self,
        company_id: uuid.UUID,
        run_id: uuid.UUID,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
        search: str | None,
    ) -> list[PayslipRow]:
        run = self._run(company_id, run_id)
        mode = self._mode(company_id)
        out: list[PayslipRow] = []
        for item, emp, dept, loc in self.repo.rows(
            company_id,
            run_id,
            department_id=department_id,
            location_id=location_id,
            search=(search or "").strip()[:100] or None,
        ):
            item.payroll_run = run
            out.append(
                PayslipRow(
                    employee_id=emp.id,
                    payroll_item_id=item.id,
                    employee_code=emp.employee_code,
                    name=" ".join(p for p in (emp.first_name, emp.last_name) if p),
                    department=dept,
                    location=loc,
                    year=run.year,
                    month=run.month,
                    active=bool(emp.is_active),
                    released=payslip_visible(item, mode),
                    held=item.payslip_state == HELD,
                    email_sent=item.payslip_emailed_at is not None,
                )
            )
        return out

    def _change(
        self, actor: User, run_id: uuid.UUID, employee_ids: list[uuid.UUID], to: str
    ) -> PayslipActionResult:
        company_id = actor.company_id
        assert company_id is not None
        self._run(company_id, run_id)
        if not employee_ids:
            raise ValidationError("Choose at least one employee.")
        wanted = list(dict.fromkeys(employee_ids))
        items = self.repo.items(company_id, run_id, wanted)
        if len(items) != len(wanted):
            raise NotFoundError("An employee chosen is not in this run.")
        now = utcnow()
        for item in items:
            item.payslip_state = to
            if to == RELEASED:
                item.payslip_released_at = now
                item.payslip_released_by = actor.id
        from app.modules.identity.service import SettingsService

        window = SettingsService(self.db).value(company_id, "payroll.unlock_window")
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYSLIPS_RELEASED" if to == RELEASED else "PAYSLIPS_HELD_BACK",
            entity_type="payroll_run",
            entity_id=run_id,
            details={
                "count": len(items),
                "employee_ids": [str(i.employee_id) for i in items],
                **({"unlock_window_closed": window == "until_paid"} if to == RELEASED else {}),
            },
        )
        self.db.commit()
        return PayslipActionResult(updated=len(items))

    def release(
        self, actor: User, run_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> PayslipActionResult:
        return self._change(actor, run_id, employee_ids, RELEASED)

    def hold_back(
        self, actor: User, run_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> PayslipActionResult:
        return self._change(actor, run_id, employee_ids, HELD)

    def channels(self, company_id: uuid.UUID) -> list[PayslipChannelOut]:
        """Only the channels that are set up for this company: the screen renders one
        button per entry and nothing for the others (Rule 14)."""
        out = []
        for cls in CHANNELS:
            ch = cls(self.db)
            if ch.is_configured(company_id):
                out.append(PayslipChannelOut(key=ch.key, label=ch.label))
        return out

    def deliver(
        self, actor: User, run_id: uuid.UUID, channel: str, employee_ids: list[uuid.UUID]
    ) -> PayslipDeliveryResult:
        company_id = actor.company_id
        assert company_id is not None
        self._run(company_id, run_id)
        if not employee_ids:
            raise ValidationError("Choose at least one employee.")
        found = next((cls(self.db) for cls in CHANNELS if cls.key == channel), None)
        if found is None:
            raise NotFoundError("No such delivery channel.")
        if not found.is_configured(company_id):
            raise ConflictError(f"{found.label} is not set up for this company.")
        res = found.send(actor, run_id, list(dict.fromkeys(employee_ids)))
        return PayslipDeliveryResult(
            channel=channel,
            sent=len(res.sent),
            skipped=[PayslipSkipped(employee_id=k, reason=v) for k, v in res.skipped.items()],
        )

    def generate(
        self, actor: User, run_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> tuple[str, bytes]:
        """The chosen payslips as PDFs in one zip, for HR. Audited."""
        from app.modules.payroll.service import PayslipService

        company_id = actor.company_id
        assert company_id is not None
        run = self._run(company_id, run_id)
        wanted = list(dict.fromkeys(employee_ids))
        if not wanted:
            raise ValidationError("Choose at least one employee.")
        if len(wanted) > GENERATE_LIMIT:
            raise ValidationError(f"Choose at most {GENERATE_LIMIT} payslips at a time.")
        items = self.repo.items(company_id, run_id, wanted)
        if len(items) != len(wanted):
            raise NotFoundError("An employee chosen is not in this run.")
        payslips = PayslipService(self.db)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for item in items:
                content, name = payslips.export_payslip_pdf(actor, item.id, item.employee_id)
                zf.writestr(name, content)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PAYSLIPS_GENERATED",
            entity_type="payroll_run",
            entity_id=run_id,
            details={"count": len(items)},
        )
        self.db.commit()
        return f"payslips-{run.year}-{run.month:02d}.zip", buf.getvalue()
