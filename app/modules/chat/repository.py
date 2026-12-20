"""Chat queries. No business rules, no commits (the service owns every commit)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.orm import Session

from app.modules.chat.models import (
    ChatAttachment,
    ChatMember,
    ChatMention,
    ChatMessage,
    ChatRead,
    ChatThread,
    ChatUserSettings,
)
from app.modules.hr.models import Employee
from app.modules.platform.models import FileObject


class ChatRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, row: object) -> None:
        self.db.add(row)

    def flush(self) -> None:
        self.db.flush()

    def delete(self, row: object) -> None:
        self.db.delete(row)

    def members_by_join(self, thread_id: uuid.UUID) -> list[ChatMember]:
        """A thread's members, longest-standing first."""
        return list(
            self.db.scalars(
                select(ChatMember)
                .where(ChatMember.thread_id == thread_id, ChatMember.deleted_at.is_(None))
                .order_by(ChatMember.joined_at, ChatMember.created_at)
            )
        )

    # -- people ------------------------------------------------------------------------

    def employee_for_user(self, company_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.user_id == user_id,
                Employee.deleted_at.is_(None),
            )
        )

    def employees(self, company_id: uuid.UUID, ids: list[uuid.UUID]) -> list[Employee]:
        if not ids:
            return []
        return list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.id.in_(ids),
                    Employee.deleted_at.is_(None),
                )
            ).all()
        )

    def reach_filter(
        self,
        me: Employee,
        *,
        whole_company: bool,
        reports: bool,
    ) -> list:
        """The WHERE clauses for the people ``me`` may chat with. Each wider reach adds to
        the narrower one: own department and own manager; then also direct reports;
        then everyone."""
        if whole_company:
            return []
        parts = [Employee.id == me.id]
        if me.reporting_manager_id is not None:
            parts.append(Employee.id == me.reporting_manager_id)
        if me.department_id is not None:
            parts.append(Employee.department_id == me.department_id)
        if reports:
            parts.append(Employee.reporting_manager_id == me.id)
        return [or_(*parts)]

    def people(
        self,
        company_id: uuid.UUID,
        reach: list,
        *,
        q: str | None,
        exclude: uuid.UUID,
        limit: int,
    ) -> list[Employee]:
        stmt: Select = select(Employee).where(
            Employee.company_id == company_id,
            Employee.deleted_at.is_(None),
            Employee.is_active.is_(True),
            Employee.id != exclude,
            *reach,
        )
        if q:
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            stmt = stmt.where(
                or_(
                    func.concat(Employee.first_name, " ", Employee.last_name).ilike(
                        like, escape="\\"
                    ),
                    Employee.employee_code.ilike(like, escape="\\"),
                )
            )
        return list(
            self.db.scalars(stmt.order_by(Employee.first_name, Employee.last_name).limit(limit))
        )

    def in_reach(self, company_id: uuid.UUID, reach: list, employee_id: uuid.UUID) -> bool:
        return (
            self.db.scalar(
                select(func.count(Employee.id)).where(
                    Employee.company_id == company_id,
                    Employee.id == employee_id,
                    Employee.deleted_at.is_(None),
                    *reach,
                )
            )
            or 0
        ) > 0

    # -- threads -----------------------------------------------------------------------

    def thread(self, company_id: uuid.UUID, thread_id: uuid.UUID) -> ChatThread | None:
        return self.db.scalar(
            select(ChatThread).where(
                ChatThread.id == thread_id,
                ChatThread.company_id == company_id,
                ChatThread.deleted_at.is_(None),
            )
        )

    def direct_thread(self, company_id: uuid.UUID, pair_key: str) -> ChatThread | None:
        return self.db.scalar(
            select(ChatThread).where(
                ChatThread.company_id == company_id,
                ChatThread.kind == "direct",
                ChatThread.direct_pair_key == pair_key,
                ChatThread.deleted_at.is_(None),
            )
        )

    def member(
        self, company_id: uuid.UUID, thread_id: uuid.UUID, employee_id: uuid.UUID
    ) -> ChatMember | None:
        return self.db.scalar(
            select(ChatMember).where(
                ChatMember.company_id == company_id,
                ChatMember.thread_id == thread_id,
                ChatMember.employee_id == employee_id,
                ChatMember.deleted_at.is_(None),
            )
        )

    def member_ids(self, thread_id: uuid.UUID) -> list[uuid.UUID]:
        return list(
            self.db.scalars(
                select(ChatMember.employee_id).where(
                    ChatMember.thread_id == thread_id, ChatMember.deleted_at.is_(None)
                )
            )
        )

    def threads_for(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> list[ChatThread]:
        return list(
            self.db.scalars(
                select(ChatThread)
                .join(ChatMember, ChatMember.thread_id == ChatThread.id)
                .where(
                    ChatThread.company_id == company_id,
                    ChatThread.deleted_at.is_(None),
                    ChatMember.employee_id == employee_id,
                    ChatMember.deleted_at.is_(None),
                )
                .order_by(
                    ChatThread.last_message_at.desc().nullslast(), ChatThread.created_at.desc()
                )
            )
        )

    def last_message(self, thread_id: uuid.UUID) -> ChatMessage | None:
        return self.db.scalar(
            select(ChatMessage)
            .where(ChatMessage.thread_id == thread_id, ChatMessage.deleted_at.is_(None))
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(1)
        )

    # -- messages ----------------------------------------------------------------------

    def message(
        self, company_id: uuid.UUID, thread_id: uuid.UUID, message_id: uuid.UUID
    ) -> ChatMessage | None:
        return self.db.scalar(
            select(ChatMessage).where(
                ChatMessage.id == message_id,
                ChatMessage.thread_id == thread_id,
                ChatMessage.company_id == company_id,
                ChatMessage.deleted_at.is_(None),
            )
        )

    def messages(self, company_id: uuid.UUID, thread_id: uuid.UUID) -> list[ChatMessage]:
        return list(
            self.db.scalars(
                select(ChatMessage)
                .where(ChatMessage.company_id == company_id, ChatMessage.thread_id == thread_id)
                .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
            )
        )

    def attachments(self, message_ids: list[uuid.UUID]) -> list[ChatAttachment]:
        if not message_ids:
            return []
        return list(
            self.db.scalars(
                select(ChatAttachment)
                .where(ChatAttachment.message_id.in_(message_ids))
                .order_by(ChatAttachment.created_at)
            )
        )

    def attachment(self, company_id: uuid.UUID, attachment_id: uuid.UUID) -> ChatAttachment | None:
        return self.db.scalar(
            select(ChatAttachment).where(
                ChatAttachment.id == attachment_id, ChatAttachment.company_id == company_id
            )
        )

    def message_by_id(self, company_id: uuid.UUID, message_id: uuid.UUID) -> ChatMessage | None:
        return self.db.scalar(
            select(ChatMessage).where(
                ChatMessage.id == message_id,
                ChatMessage.company_id == company_id,
                ChatMessage.deleted_at.is_(None),
            )
        )

    def mentions(self, message_ids: list[uuid.UUID]) -> list[ChatMention]:
        if not message_ids:
            return []
        return list(
            self.db.scalars(select(ChatMention).where(ChatMention.message_id.in_(message_ids)))
        )

    # -- read state --------------------------------------------------------------------

    def read(self, thread_id: uuid.UUID, employee_id: uuid.UUID) -> ChatRead | None:
        return self.db.scalar(
            select(ChatRead).where(
                ChatRead.thread_id == thread_id, ChatRead.employee_id == employee_id
            )
        )

    def unread_count(
        self, company_id: uuid.UUID, thread_id: uuid.UUID, employee_id: uuid.UUID
    ) -> int:
        """Messages from others after the member's read point. Derived, never stored."""
        read = self.read(thread_id, employee_id)
        stmt = select(func.count(ChatMessage.id)).where(
            ChatMessage.company_id == company_id,
            ChatMessage.thread_id == thread_id,
            ChatMessage.sender_employee_id != employee_id,
            ChatMessage.deleted_at.is_(None),
        )
        if read is not None:
            stmt = stmt.where(ChatMessage.created_at > read.last_read_at)
        return int(self.db.scalar(stmt) or 0)

    # -- retention ---------------------------------------------------------------------

    def expired_message_ids(
        self, company_id: uuid.UUID, cutoff: datetime, limit: int
    ) -> list[uuid.UUID]:
        return list(
            self.db.scalars(
                select(ChatMessage.id)
                .where(ChatMessage.company_id == company_id, ChatMessage.created_at < cutoff)
                .limit(limit)
            )
        )

    def count_attachments(self, message_ids: list[uuid.UUID]) -> int:
        stmt = select(func.count(ChatAttachment.id)).where(
            ChatAttachment.message_id.in_(message_ids)
        )
        return int(self.db.scalar(stmt) or 0)

    def count_mentions(self, message_ids: list[uuid.UUID]) -> int:
        stmt = select(func.count(ChatMention.id)).where(ChatMention.message_id.in_(message_ids))
        return int(self.db.scalar(stmt) or 0)

    def files_for_messages(self, message_ids: list[uuid.UUID]) -> list[FileObject]:
        return list(
            self.db.scalars(
                select(FileObject)
                .join(ChatAttachment, ChatAttachment.file_object_id == FileObject.id)
                .where(ChatAttachment.message_id.in_(message_ids))
            )
        )

    def delete_messages(self, message_ids: list[uuid.UUID]) -> None:
        """Hard delete. Attachments and mentions go with them (ON DELETE CASCADE); a read
        point that named one falls back to its time (SET NULL)."""
        self.db.execute(delete(ChatMessage).where(ChatMessage.id.in_(message_ids)))

    def delete_files(self, file_ids: list[uuid.UUID]) -> None:
        if file_ids:
            self.db.execute(delete(FileObject).where(FileObject.id.in_(file_ids)))

    # 9A G5 ------------------------------------------------------------------
    def settings_for(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> ChatUserSettings | None:
        return self.db.scalars(
            select(ChatUserSettings).where(
                ChatUserSettings.company_id == company_id,
                ChatUserSettings.employee_id == employee_id,
                ChatUserSettings.deleted_at.is_(None),
            )
        ).first()
