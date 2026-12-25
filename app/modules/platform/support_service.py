"""Support tickets (package 19, SETTINGS_SPEC S46–S52). Business rules only.

Three services, one per audience:

- :class:`SupportService` — a company admin raises tickets and follows their thread.
  Nothing it returns names where a ticket goes (S47).
- :class:`SupportDeliveryService` — sends a saved ticket to the destination the super
  admin configured, records the outcome, and retries failures (A3).
- :class:`SupportPlatformService` — the super admin's configuration and ticket desk
  (S48–S50, S52).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.time import utcnow
from app.modules.identity.models import User
from app.modules.platform.models import (
    SupportDestination,
    SupportTicket,
    SupportTicketMessage,
)
from app.modules.platform.support_repository import (
    SupportDestinationRepository,
    SupportTicketRepository,
)
from app.modules.platform.support_rules import (
    DEFAULT_BODY,
    DEFAULT_SUBJECT,
    SUPPORT_CATEGORIES,
    SUPPORT_PLACEHOLDERS,
    DestinationRow,
    redact_outbound,
    render_support_template,
    resolve_destination,
)
from app.modules.platform.support_schemas import (
    PlatformSupportTicketDetailOut,
    PlatformSupportTicketOut,
    SupportAttachmentOut,
    SupportCategoryOut,
    SupportConfigOut,
    SupportDestinationIn,
    SupportDestinationOut,
    SupportMessageOut,
    SupportPlaceholderOut,
    SupportTemplatePreviewOut,
    SupportTicketDetailOut,
    SupportTicketOut,
)

logger = logging.getLogger("app")

#: Attachments per ticket, and each one's size (the generic upload limit is 25 MB).
MAX_ATTACHMENTS = 5
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
#: A failed send is tried again this many times in all, at least this far apart.
MAX_DELIVERY_ATTEMPTS = 5
RETRY_AFTER = timedelta(minutes=10)


@dataclass
class SupportUpload:
    name: str
    data: bytes


def reference(number: int) -> str:
    return f"T-{number:05d}"


def _row(dest: SupportDestination | None) -> DestinationRow | None:
    if dest is None:
        return None
    return DestinationRow(
        email=dest.email,
        phone=dest.phone,
        subject_template=dest.subject_template,
        body_template=dest.body_template,
    )


class _Shared:
    def __init__(self, db: Session):
        self.db = db
        self.repo = SupportTicketRepository(db)

    def _messages(self, ticket: SupportTicket) -> list[SupportMessageOut]:
        rows = self.repo.messages(ticket.id)
        names = self.repo.user_names({r.author_id for r in rows if r.author_id})
        return [
            SupportMessageOut(
                id=r.id,
                side=r.side,  # type: ignore[arg-type]
                # The company sees "Support" for the product's side, never a person.
                author=names.get(r.author_id) if r.side == "company" and r.author_id else None,
                body=r.body,
                created_at=r.created_at,
            )
            for r in rows
        ]

    def _attachments(self, ticket: SupportTicket) -> list[SupportAttachmentOut]:
        ids = [uuid.UUID(str(i)) for i in ticket.attachment_file_ids or []]
        return [
            SupportAttachmentOut(id=f.id, file_name=f.file_name, file_size=f.file_size)
            for f in self.repo.files(ticket.company_id, ids)
        ]


class SupportService(_Shared):
    """The company admin's side (S46, S47, S51)."""

    @staticmethod
    def categories() -> list[SupportCategoryOut]:
        return [SupportCategoryOut(key=k, label=v) for k, v in SUPPORT_CATEGORIES.items()]

    def _out(self, t: SupportTicket, names: dict[uuid.UUID, str]) -> SupportTicketOut:
        return SupportTicketOut(
            id=t.id,
            number=t.number,
            reference=reference(t.number),
            subject=t.subject,
            category=t.category,
            category_label=SUPPORT_CATEGORIES.get(t.category, t.category),
            status=t.status,  # type: ignore[arg-type]
            raised_by=names.get(t.raised_by) if t.raised_by else None,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )

    def _detail(self, t: SupportTicket) -> SupportTicketDetailOut:
        names = self.repo.user_names({t.raised_by} if t.raised_by else set())
        return SupportTicketDetailOut(
            **self._out(t, names).model_dump(),
            description=t.description,
            attachments=self._attachments(t),
            messages=self._messages(t),
        )

    def list_tickets(self, actor: User, status: str | None = None) -> list[SupportTicketOut]:
        rows = self.repo.list_for_company(actor.company_id, status)
        names = self.repo.user_names({r.raised_by for r in rows if r.raised_by})
        return [self._out(r, names) for r in rows]

    def get_ticket(self, actor: User, ticket_id: uuid.UUID) -> SupportTicketDetailOut:
        ticket = self.repo.get(actor.company_id, ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket not found.")
        return self._detail(ticket)

    def raise_ticket(
        self,
        actor: User,
        *,
        subject: str,
        description: str,
        category: str,
        uploads: list[SupportUpload] | None = None,
    ) -> SupportTicketDetailOut:
        from app.core.upload_validation import validate_document_upload
        from app.modules.platform.service import AuditService, FileService

        subject = (subject or "").strip()
        description = (description or "").strip()
        if not subject:
            raise ValidationError("Write a subject.", details={"field": "subject"})
        if not description:
            raise ValidationError("Describe the problem.", details={"field": "description"})
        if category not in SUPPORT_CATEGORIES:
            raise ValidationError("Choose a category.", details={"field": "category"})
        uploads = uploads or []
        if len(uploads) > MAX_ATTACHMENTS:
            raise ValidationError(
                f"Attach at most {MAX_ATTACHMENTS} files.", details={"field": "files"}
            )
        for up in uploads:
            if len(up.data) > MAX_ATTACHMENT_BYTES:
                raise ValidationError(
                    "An attachment can be at most 10 MB.", details={"field": "files"}
                )
        checked = [validate_document_upload(up.name, up.data) for up in uploads]

        # Files first: FileService commits each stored upload on its own (as chat does).
        files = FileService(self.db)
        stored = [
            files.upload_file(actor.company_id, actor.id, up.name, kind, up.data, actor=actor)
            for up, (_name, _ext, kind) in zip(uploads, checked, strict=True)
        ]

        # A3: what the ticket keeps is already filtered, so no secret is ever stored or
        # sent. The outbound message is filtered again on the way out.
        ticket = SupportTicket(
            company_id=actor.company_id,
            number=self.repo.next_number(actor.company_id),
            subject=redact_outbound(subject)[:200],
            description=redact_outbound(description),
            category=category,
            status="open",
            raised_by=actor.id,
            attachment_file_ids=[str(f.id) for f in stored],
            delivery_status="pending",
            delivery_attempts=0,
        )
        self.repo.add(ticket)
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="SUPPORT_TICKET_RAISED",
            entity_type="support_ticket",
            entity_id=ticket.id,
            details={"number": ticket.number, "category": category, "files": len(stored)},
        )
        self.db.commit()
        self.db.refresh(ticket)
        _queue_delivery(ticket.id)
        return self._detail(ticket)

    def reply(self, actor: User, ticket_id: uuid.UUID, body: str) -> SupportTicketDetailOut:
        from app.modules.platform.service import AuditService

        ticket = self.repo.get(actor.company_id, ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket not found.")
        if ticket.status == "closed":
            raise ConflictError("This ticket is closed. Raise a new ticket instead.")
        self.repo.add(
            SupportTicketMessage(
                company_id=actor.company_id,
                ticket_id=ticket.id,
                author_id=actor.id,
                side="company",
                body=redact_outbound(body),
            )
        )
        if ticket.status in ("resolved", "waiting_on_company"):
            ticket.status = "open"
        ticket.updated_at = utcnow()
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="SUPPORT_TICKET_REPLIED",
            entity_type="support_ticket",
            entity_id=ticket.id,
            details={"side": "company"},
        )
        self.db.commit()
        return self._detail(ticket)


def _queue_delivery(ticket_id: uuid.UUID) -> None:
    """Hand the send to the worker. If the queue itself is down the ticket is still
    saved as ``pending`` and the retry sweep sends it later (A3)."""
    try:
        from app.workers.tasks.platform import deliver_support_ticket_task

        deliver_support_ticket_task.delay(str(ticket_id))
    except Exception:  # noqa: BLE001 — the ticket is already saved; the sweep retries it
        logger.warning("support_delivery_not_queued", extra={"ticket_id": str(ticket_id)})


class SupportDeliveryService(_Shared):
    """Sends a saved ticket (A3). Runs in a platform-admin session (the worker's)."""

    def __init__(self, db: Session):
        super().__init__(db)
        self.dest = SupportDestinationRepository(db)

    def compose(self, ticket: SupportTicket) -> tuple[str | None, str, str]:
        """The address and the filtered subject and body for ``ticket``."""
        destination = resolve_destination(
            _row(self.dest.platform()), _row(self.dest.for_company(ticket.company_id))
        )
        company = self.repo.company(ticket.company_id)
        actor = self.repo.user(ticket.raised_by)
        names = self.repo.user_names({ticket.raised_by} if ticket.raised_by else set())
        actor_text = ""
        if actor is not None:
            name = names.get(actor.id, "")
            actor_text = f"{name} <{actor.email}>" if name and name != actor.email else actor.email
        values = {
            "company": company.name if company else "",
            "actor": actor_text,
            "category": SUPPORT_CATEGORIES.get(ticket.category, ticket.category),
            "subject": ticket.subject,
            "body": ticket.description,
            "ticket_id": reference(ticket.number),
        }
        safe = {k: redact_outbound(v) for k, v in values.items()}
        subject = render_support_template(destination.subject_template, safe)
        body = render_support_template(destination.body_template, safe)
        files = self._attachments(ticket)
        if files:
            body += "\n\nAttachments (open them from the platform's support desk):\n" + "\n".join(
                f"- {redact_outbound(f.file_name)}" for f in files
            )
        # A3, enforced last: nothing outbound escapes the filter, whatever the template.
        return (
            destination.email,
            redact_outbound(subject).replace("\n", " ")[:250],
            redact_outbound(body),
        )

    def deliver(self, ticket_id: uuid.UUID) -> str:
        """Try to send one ticket now. Returns the new delivery status."""
        from app.core.email import send_email

        ticket = self.repo.get_any(ticket_id)
        if ticket is None or ticket.delivery_status == "sent":
            return ticket.delivery_status if ticket else "missing"
        to, subject, body = self.compose(ticket)
        ticket.delivery_attempts += 1
        ticket.last_attempt_at = utcnow()
        if not to:
            ticket.delivery_status = "failed"
            ticket.delivery_error = "No support email address is set on the platform."
        else:
            try:
                send_email(to=to, subject=subject, text_body=body, html_body=_html(body))
            except Exception as exc:  # noqa: BLE001 — every failure is recorded, then retried
                ticket.delivery_status = "failed"
                # The class name only: a provider's message can echo the address or a key.
                ticket.delivery_error = f"The send failed ({type(exc).__name__}). It is retried."
            else:
                ticket.delivery_status = "sent"
                ticket.delivery_error = None
                ticket.delivered_at = utcnow()
        self.db.commit()
        return ticket.delivery_status

    def retry_due(self) -> int:
        """The sweep: send every pending or failed ticket that is due again."""
        due = self.repo.due_for_retry(MAX_DELIVERY_ATTEMPTS, utcnow() - RETRY_AFTER)
        for ticket_id in due:
            self.deliver(ticket_id)
        return len(due)


def _html(body: str) -> str:
    from html import escape

    return '<pre style="font-family:inherit;white-space:pre-wrap">' + escape(body) + "</pre>"


class SupportPlatformService(_Shared):
    """The super admin's support configuration and desk (S48–S50, S52)."""

    def __init__(self, db: Session):
        super().__init__(db)
        self.dest = SupportDestinationRepository(db)

    # -- configuration ----------------------------------------------------------------

    @staticmethod
    def _dest_out(
        row: SupportDestination | None, company_name: str | None = None
    ) -> SupportDestinationOut:
        return SupportDestinationOut(
            company_id=row.company_id if row else None,
            company_name=company_name,
            email=row.email if row else None,
            phone=row.phone if row else None,
            subject_template=row.subject_template if row else None,
            body_template=row.body_template if row else None,
            updated_at=row.updated_at if row else None,
        )

    def config(self) -> SupportConfigOut:
        return SupportConfigOut(
            platform=self._dest_out(self.dest.platform()),
            overrides=[self._dest_out(r, name) for r, name in self.dest.overrides()],
            placeholders=[
                SupportPlaceholderOut(name=k, description=v)
                for k, v in SUPPORT_PLACEHOLDERS.items()
            ],
            default_subject=DEFAULT_SUBJECT,
            default_body=DEFAULT_BODY,
        )

    def _apply(self, row: SupportDestination, data: SupportDestinationIn, actor: User) -> None:
        row.email = str(data.email) if data.email else None
        row.phone = data.phone
        row.subject_template = data.subject_template
        row.body_template = data.body_template
        row.updated_by = actor.id
        row.updated_at = utcnow()

    def set_platform(self, actor: User, data: SupportDestinationIn) -> SupportConfigOut:
        from app.modules.platform.service import AuditService

        row = self.dest.platform()
        if row is None:
            row = SupportDestination(company_id=None)
            self.dest.add(row)
        self._apply(row, data, actor)
        AuditService(self.db).record(
            company_id=None,
            actor=actor,
            action="SUPPORT_DESTINATION_SET",
            entity_type="support_destination",
            entity_id=row.id,
            details={"scope": "platform"},
        )
        self.db.commit()
        return self.config()

    def set_override(
        self, actor: User, company_id: uuid.UUID, data: SupportDestinationIn
    ) -> SupportConfigOut:
        from app.modules.platform.service import AuditService

        if not self.dest.company_exists(company_id):
            raise NotFoundError("Company not found.")
        row = self.dest.for_company(company_id)
        if row is None:
            row = SupportDestination(company_id=company_id)
            self.dest.add(row)
        self._apply(row, data, actor)
        AuditService(self.db).record(
            company_id=None,
            actor=actor,
            action="SUPPORT_DESTINATION_SET",
            entity_type="support_destination",
            entity_id=row.id,
            details={"scope": "company", "company_id": str(company_id)},
        )
        self.db.commit()
        return self.config()

    def remove_override(self, actor: User, company_id: uuid.UUID) -> SupportConfigOut:
        from app.modules.platform.service import AuditService

        row = self.dest.for_company(company_id)
        if row is None:
            raise NotFoundError("This company has no override.")
        self.dest.delete(row)
        AuditService(self.db).record(
            company_id=None,
            actor=actor,
            action="SUPPORT_DESTINATION_REMOVED",
            entity_type="support_destination",
            entity_id=None,
            details={"scope": "company", "company_id": str(company_id)},
        )
        self.db.commit()
        return self.config()

    @staticmethod
    def preview(subject_template: str, body_template: str) -> SupportTemplatePreviewOut:
        sample = {
            "company": "Acme Pvt Ltd",
            "actor": "Asha Rao <asha@acme.example>",
            "category": SUPPORT_CATEGORIES["problem"],
            "subject": "Payslip does not open",
            "body": "When I click Download on the March payslip nothing happens.",
            "ticket_id": reference(42),
        }
        return SupportTemplatePreviewOut(
            subject=render_support_template(subject_template or DEFAULT_SUBJECT, sample),
            body=render_support_template(body_template or DEFAULT_BODY, sample),
        )

    # -- the desk ---------------------------------------------------------------------

    def _platform_out(
        self, t: SupportTicket, company_name: str, names: dict[uuid.UUID, str]
    ) -> PlatformSupportTicketOut:
        return PlatformSupportTicketOut(
            id=t.id,
            company_id=t.company_id,
            company_name=company_name,
            number=t.number,
            reference=reference(t.number),
            subject=t.subject,
            category=t.category,
            status=t.status,  # type: ignore[arg-type]
            raised_by=names.get(t.raised_by) if t.raised_by else None,
            delivery_status=t.delivery_status,  # type: ignore[arg-type]
            delivery_attempts=t.delivery_attempts,
            delivery_error=t.delivery_error,
            last_attempt_at=t.last_attempt_at,
            delivered_at=t.delivered_at,
            created_at=t.created_at,
        )

    def list_tickets(
        self, delivery_status: str | None = None, status: str | None = None
    ) -> list[PlatformSupportTicketOut]:
        rows = self.repo.list_all(delivery_status, status)
        names = self.repo.user_names({t.raised_by for t, _ in rows if t.raised_by})
        return [self._platform_out(t, name, names) for t, name in rows]

    def _ticket(self, ticket_id: uuid.UUID) -> SupportTicket:
        ticket = self.repo.get_any(ticket_id)
        if ticket is None:
            raise NotFoundError("Ticket not found.")
        return ticket

    def get_ticket(self, ticket_id: uuid.UUID) -> PlatformSupportTicketDetailOut:
        t = self._ticket(ticket_id)
        company = self.repo.company(t.company_id)
        names = self.repo.user_names({t.raised_by} if t.raised_by else set())
        return PlatformSupportTicketDetailOut(
            **self._platform_out(t, company.name if company else "", names).model_dump(),
            description=t.description,
            attachments=self._attachments(t),
            messages=self._messages(t),
        )

    def reply(self, actor: User, ticket_id: uuid.UUID, body: str) -> PlatformSupportTicketDetailOut:
        from app.modules.platform.service import AuditService

        t = self._ticket(ticket_id)
        if t.status == "closed":
            raise ConflictError("This ticket is closed.")
        self.repo.add(
            SupportTicketMessage(
                company_id=t.company_id,
                ticket_id=t.id,
                author_id=actor.id,
                side="support",
                body=redact_outbound(body),
            )
        )
        if t.status == "open":
            t.status = "in_progress"
        t.updated_at = utcnow()
        AuditService(self.db).record(
            company_id=t.company_id,
            actor=actor,
            action="SUPPORT_TICKET_REPLIED",
            entity_type="support_ticket",
            entity_id=t.id,
            details={"side": "support"},
        )
        self.db.commit()
        return self.get_ticket(t.id)

    def set_status(
        self, actor: User, ticket_id: uuid.UUID, status: str
    ) -> PlatformSupportTicketDetailOut:
        from app.modules.platform.service import AuditService

        t = self._ticket(ticket_id)
        before = t.status
        t.status = status
        t.updated_at = utcnow()
        AuditService(self.db).record(
            company_id=t.company_id,
            actor=actor,
            action="SUPPORT_TICKET_STATUS_CHANGED",
            entity_type="support_ticket",
            entity_id=t.id,
            details={"from": before, "to": status},
        )
        self.db.commit()
        return self.get_ticket(t.id)

    def retry(self, actor: User, ticket_id: uuid.UUID) -> PlatformSupportTicketDetailOut:
        t = self._ticket(ticket_id)
        if t.delivery_status == "sent":
            raise ConflictError("This ticket was already sent.")
        SupportDeliveryService(self.db).deliver(t.id)
        return self.get_ticket(t.id)
