"""Support tickets and the platform's support destinations (package 19). Queries only:
no business rules, no commits."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.hr.models import Employee
from app.modules.identity.models import Company, User
from app.modules.platform.models import (
    FileObject,
    SupportDestination,
    SupportTicket,
    SupportTicketMessage,
)


class SupportTicketRepository:
    def __init__(self, db: Session):
        self.db = db

    # -- one company's tickets (the company routes) -----------------------------------

    def next_number(self, company_id: uuid.UUID) -> int:
        current = self.db.scalar(
            select(func.coalesce(func.max(SupportTicket.number), 0)).where(
                SupportTicket.company_id == company_id
            )
        )
        return int(current or 0) + 1

    def add(self, row: SupportTicket | SupportTicketMessage) -> None:
        self.db.add(row)
        self.db.flush()

    def get(self, company_id: uuid.UUID, ticket_id: uuid.UUID) -> SupportTicket | None:
        return self.db.scalar(
            select(SupportTicket).where(
                SupportTicket.id == ticket_id,
                SupportTicket.company_id == company_id,
                SupportTicket.deleted_at.is_(None),
            )
        )

    def list_for_company(
        self, company_id: uuid.UUID, status: str | None = None
    ) -> list[SupportTicket]:
        query = select(SupportTicket).where(
            SupportTicket.company_id == company_id, SupportTicket.deleted_at.is_(None)
        )
        if status:
            query = query.where(SupportTicket.status == status)
        return list(self.db.scalars(query.order_by(SupportTicket.number.desc())))

    def messages(self, ticket_id: uuid.UUID) -> list[SupportTicketMessage]:
        return list(
            self.db.scalars(
                select(SupportTicketMessage)
                .where(
                    SupportTicketMessage.ticket_id == ticket_id,
                    SupportTicketMessage.deleted_at.is_(None),
                )
                .order_by(SupportTicketMessage.created_at, SupportTicketMessage.id)
            )
        )

    def files(self, company_id: uuid.UUID, ids: list[uuid.UUID]) -> list[FileObject]:
        if not ids:
            return []
        return list(
            self.db.scalars(
                select(FileObject).where(
                    FileObject.company_id == company_id, FileObject.id.in_(ids)
                )
            )
        )

    def user_names(self, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not ids:
            return {}
        rows = self.db.execute(
            select(User.id, User.email, Employee.first_name, Employee.last_name)
            .outerjoin(Employee, Employee.user_id == User.id)
            .where(User.id.in_(ids))
        ).all()
        out: dict[uuid.UUID, str] = {}
        for r in rows:
            name = " ".join(p for p in (r.first_name, r.last_name) if p)
            out[r.id] = name or r.email
        return out

    def user(self, user_id: uuid.UUID | None) -> User | None:
        return self.db.get(User, user_id) if user_id else None

    def company(self, company_id: uuid.UUID) -> Company | None:
        return self.db.get(Company, company_id)

    # -- every company (super admin session, platform-admin RLS context) --------------

    def get_any(self, ticket_id: uuid.UUID) -> SupportTicket | None:
        return self.db.scalar(
            select(SupportTicket).where(
                SupportTicket.id == ticket_id, SupportTicket.deleted_at.is_(None)
            )
        )

    def list_all(
        self, delivery_status: str | None = None, status: str | None = None
    ) -> list[tuple[SupportTicket, str]]:
        query = (
            select(SupportTicket, Company.name)
            .join(Company, Company.id == SupportTicket.company_id)
            .where(SupportTicket.deleted_at.is_(None))
        )
        if delivery_status:
            query = query.where(SupportTicket.delivery_status == delivery_status)
        if status:
            query = query.where(SupportTicket.status == status)
        rows = self.db.execute(query.order_by(SupportTicket.created_at.desc()).limit(500)).all()
        return [(r[0], r[1]) for r in rows]

    def due_for_retry(self, max_attempts: int, before: datetime) -> list[uuid.UUID]:
        return list(
            self.db.scalars(
                select(SupportTicket.id).where(
                    SupportTicket.deleted_at.is_(None),
                    SupportTicket.delivery_status.in_(("pending", "failed")),
                    SupportTicket.delivery_attempts < max_attempts,
                    (SupportTicket.last_attempt_at.is_(None))
                    | (SupportTicket.last_attempt_at < before),
                )
            )
        )


class SupportDestinationRepository:
    """Platform configuration. Only the super admin's routes and the delivery task call
    this; nothing a company can call reaches it (S47, A3)."""

    def __init__(self, db: Session):
        self.db = db

    def platform(self) -> SupportDestination | None:
        return self.db.scalar(
            select(SupportDestination)
            .where(SupportDestination.company_id.is_(None))
            .order_by(SupportDestination.created_at)
            .limit(1)
        )

    def for_company(self, company_id: uuid.UUID) -> SupportDestination | None:
        return self.db.scalar(
            select(SupportDestination).where(SupportDestination.company_id == company_id)
        )

    def overrides(self) -> list[tuple[SupportDestination, str]]:
        rows = self.db.execute(
            select(SupportDestination, Company.name)
            .join(Company, Company.id == SupportDestination.company_id)
            .order_by(Company.name)
        ).all()
        return [(r[0], r[1]) for r in rows]

    def add(self, row: SupportDestination) -> None:
        self.db.add(row)
        self.db.flush()

    def delete(self, row: SupportDestination) -> None:
        self.db.delete(row)
        self.db.flush()

    def company_exists(self, company_id: uuid.UUID) -> bool:
        return self.db.get(Company, company_id) is not None
