import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.chat.models import ChatMember, ChatMessage, ChatThread
from app.modules.chat.schemas import (
    ChatMessageCreate,
    ChatMessageResponse,
    ChatMessageUpdate,
    ChatThreadCreate,
    ChatThreadResponse,
)
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.platform.service import AuditService


class ChatService:
    def __init__(self, db: Session):
        self.db = db

    def _me(self, company_id: uuid.UUID, user: User) -> Employee:
        emp = self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.user_id == user.id,
                Employee.deleted_at.is_(None),
            )
        )
        if emp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Employee profile not found"
            )
        return emp

    def _can_see_employee(
        self, company_id: uuid.UUID, actor: User, me: Employee, target: Employee
    ) -> bool:
        if actor.role in (UserRole.owner, UserRole.hr_admin):
            return True
        if target.id == me.id:
            return True
        if actor.role == UserRole.manager:
            return target.reporting_manager_id == me.id or (
                me.department_id is not None and target.department_id == me.department_id
            )
        # Regular employee: same department or own manager
        return target.id == me.reporting_manager_id or (
            me.department_id is not None and target.department_id == me.department_id
        )

    def _require_member(
        self, company_id: uuid.UUID, thread_id: uuid.UUID, emp_id: uuid.UUID
    ) -> tuple[ChatThread, ChatMember]:
        thread = self.db.scalar(
            select(ChatThread).where(
                ChatThread.id == thread_id,
                ChatThread.company_id == company_id,
                ChatThread.deleted_at.is_(None),
            )
        )
        if thread is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
        member = self.db.scalar(
            select(ChatMember).where(
                ChatMember.company_id == company_id,
                ChatMember.thread_id == thread_id,
                ChatMember.employee_id == emp_id,
                ChatMember.deleted_at.is_(None),
            )
        )
        if member is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
        return thread, member

    def _unread_count(self, company_id: uuid.UUID, thread_id: uuid.UUID, member: ChatMember) -> int:
        stmt = select(func.count(ChatMessage.id)).where(
            ChatMessage.company_id == company_id,
            ChatMessage.thread_id == thread_id,
            ChatMessage.sender_employee_id != member.employee_id,
            ChatMessage.deleted_at.is_(None),
        )
        if member.last_read_at is not None:
            stmt = stmt.where(ChatMessage.created_at > member.last_read_at)
        return int(self.db.scalar(stmt) or 0)

    def list_threads(self, company_id: uuid.UUID, user: User) -> list[ChatThreadResponse]:
        me = self._me(company_id, user)
        rows = self.db.execute(
            select(ChatThread, ChatMember)
            .join(ChatMember, ChatMember.thread_id == ChatThread.id)
            .where(
                ChatThread.company_id == company_id,
                ChatThread.deleted_at.is_(None),
                ChatMember.employee_id == me.id,
                ChatMember.deleted_at.is_(None),
            )
            .order_by(ChatThread.last_message_at.desc().nullslast(), ChatThread.created_at.desc())
        ).all()

        out: list[ChatThreadResponse] = []
        for thread, member in rows:
            m_ids = list(
                self.db.scalars(
                    select(ChatMember.employee_id).where(
                        ChatMember.thread_id == thread.id,
                        ChatMember.deleted_at.is_(None),
                    )
                ).all()
            )
            last_msg = self.db.scalar(
                select(ChatMessage)
                .where(
                    ChatMessage.thread_id == thread.id,
                    ChatMessage.deleted_at.is_(None),
                )
                .order_by(ChatMessage.created_at.desc())
                .limit(1)
            )
            out.append(
                ChatThreadResponse(
                    id=thread.id,
                    kind=thread.kind,
                    name=thread.name,
                    last_message_at=thread.last_message_at,
                    created_at=thread.created_at,
                    unread_count=self._unread_count(company_id, thread.id, member),
                    last_message_preview=last_msg.body[:80] if last_msg else None,
                    member_employee_ids=m_ids,
                )
            )
        return out

    def total_unread(self, company_id: uuid.UUID, user: User) -> int:
        return sum(t.unread_count for t in self.list_threads(company_id, user))

    def create_thread(
        self, company_id: uuid.UUID, user: User, data: ChatThreadCreate
    ) -> ChatThreadResponse:
        me = self._me(company_id, user)
        target_ids = [eid for eid in dict.fromkeys(data.member_employee_ids) if eid != me.id]
        if not target_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="At least one other member required"
            )

        targets = list(
            self.db.scalars(
                select(Employee).where(
                    Employee.company_id == company_id,
                    Employee.id.in_(target_ids),
                    Employee.deleted_at.is_(None),
                )
            ).all()
        )
        if len(targets) != len(target_ids):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

        for t in targets:
            if not self._can_see_employee(company_id, user, me, t):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cannot start chat with an employee outside your visibility scope",
                )

        now = datetime.now(UTC)
        pair_key: str | None = None
        if data.kind == "direct":
            if len(target_ids) != 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Direct chat requires exactly one other member",
                )
            other_id = target_ids[0]
            a, b = sorted([str(me.id), str(other_id)])
            pair_key = f"{a}:{b}"
            existing = self.db.scalar(
                select(ChatThread).where(
                    ChatThread.company_id == company_id,
                    ChatThread.kind == "direct",
                    ChatThread.direct_pair_key == pair_key,
                    ChatThread.deleted_at.is_(None),
                )
            )
            if existing is not None:
                return ChatThreadResponse(
                    id=existing.id,
                    kind=existing.kind,
                    name=existing.name,
                    last_message_at=existing.last_message_at,
                    created_at=existing.created_at,
                    unread_count=0,
                    member_employee_ids=[me.id, other_id],
                )

        thread = ChatThread(
            company_id=company_id,
            kind=data.kind,
            name=data.name.strip() if data.name else None,
            direct_pair_key=pair_key,
            created_by=me.id,
        )
        self.db.add(thread)
        try:
            self.db.flush()
        except IntegrityError:
            self.db.rollback()
            if pair_key is not None:
                existing = self.db.scalar(
                    select(ChatThread).where(
                        ChatThread.company_id == company_id,
                        ChatThread.kind == "direct",
                        ChatThread.direct_pair_key == pair_key,
                        ChatThread.deleted_at.is_(None),
                    )
                )
                if existing is not None:
                    return ChatThreadResponse(
                        id=existing.id,
                        kind=existing.kind,
                        name=existing.name,
                        last_message_at=existing.last_message_at,
                        created_at=existing.created_at,
                        unread_count=0,
                        member_employee_ids=[me.id, target_ids[0]],
                    )
            raise

        all_member_ids = [me.id, *target_ids]
        for eid in all_member_ids:
            self.db.add(
                ChatMember(
                    company_id=company_id,
                    thread_id=thread.id,
                    employee_id=eid,
                    joined_at=now,
                    last_read_at=now if eid == me.id else None,
                )
            )

        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="chat_thread.create",
            entity_type="chat_thread",
            entity_id=thread.id,
            details={"kind": thread.kind, "member_count": len(all_member_ids)},
        )
        self.db.commit()
        self.db.refresh(thread)
        return ChatThreadResponse(
            id=thread.id,
            kind=thread.kind,
            name=thread.name,
            last_message_at=thread.last_message_at,
            created_at=thread.created_at,
            unread_count=0,
            member_employee_ids=all_member_ids,
        )

    def list_messages(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID
    ) -> list[ChatMessageResponse]:
        me = self._me(company_id, user)
        _, member = self._require_member(company_id, thread_id, me.id)
        member.last_read_at = datetime.now(UTC)
        self.db.commit()

        rows = self.db.execute(
            select(ChatMessage, Employee)
            .join(Employee, Employee.id == ChatMessage.sender_employee_id)
            .where(
                ChatMessage.company_id == company_id,
                ChatMessage.thread_id == thread_id,
            )
            .order_by(ChatMessage.created_at.asc())
        ).all()
        out: list[ChatMessageResponse] = []
        for msg, sender in rows:
            is_del = msg.deleted_at is not None
            out.append(
                ChatMessageResponse(
                    id=msg.id,
                    thread_id=msg.thread_id,
                    sender_employee_id=msg.sender_employee_id,
                    sender_name=f"{sender.first_name} {sender.last_name}".strip(),
                    body="message deleted" if is_del else msg.body,
                    is_deleted=is_del,
                    created_at=msg.created_at,
                    edited_at=msg.edited_at,
                )
            )
        return out

    def send_message(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID, data: ChatMessageCreate
    ) -> ChatMessageResponse:
        me = self._me(company_id, user)
        thread, member = self._require_member(company_id, thread_id, me.id)
        now = datetime.now(UTC)
        msg = ChatMessage(
            company_id=company_id,
            thread_id=thread.id,
            sender_employee_id=me.id,
            body=data.body.strip(),
        )
        self.db.add(msg)
        thread.last_message_at = now
        member.last_read_at = now
        self.db.commit()
        self.db.refresh(msg)
        return ChatMessageResponse(
            id=msg.id,
            thread_id=msg.thread_id,
            sender_employee_id=msg.sender_employee_id,
            sender_name=f"{me.first_name} {me.last_name}".strip(),
            body=msg.body,
            is_deleted=False,
            created_at=msg.created_at,
            edited_at=msg.edited_at,
        )

    def edit_message(
        self,
        company_id: uuid.UUID,
        user: User,
        thread_id: uuid.UUID,
        message_id: uuid.UUID,
        data: ChatMessageUpdate,
    ) -> ChatMessageResponse:
        me = self._me(company_id, user)
        self._require_member(company_id, thread_id, me.id)
        msg = self.db.scalar(
            select(ChatMessage).where(
                ChatMessage.id == message_id,
                ChatMessage.thread_id == thread_id,
                ChatMessage.company_id == company_id,
                ChatMessage.deleted_at.is_(None),
            )
        )
        if msg is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
        if msg.sender_employee_id != me.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Cannot edit another user's message"
            )
        msg.body = data.body.strip()
        msg.edited_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(msg)
        return ChatMessageResponse(
            id=msg.id,
            thread_id=msg.thread_id,
            sender_employee_id=msg.sender_employee_id,
            sender_name=f"{me.first_name} {me.last_name}".strip(),
            body=msg.body,
            is_deleted=False,
            created_at=msg.created_at,
            edited_at=msg.edited_at,
        )

    def delete_message(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID, message_id: uuid.UUID
    ) -> ChatMessageResponse:
        me = self._me(company_id, user)
        self._require_member(company_id, thread_id, me.id)
        msg = self.db.scalar(
            select(ChatMessage).where(
                ChatMessage.id == message_id,
                ChatMessage.thread_id == thread_id,
                ChatMessage.company_id == company_id,
                ChatMessage.deleted_at.is_(None),
            )
        )
        if msg is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
        if msg.sender_employee_id != me.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete another user's message"
            )
        msg.deleted_at = datetime.now(UTC)
        msg.body = ""
        self.db.commit()
        self.db.refresh(msg)
        return ChatMessageResponse(
            id=msg.id,
            thread_id=msg.thread_id,
            sender_employee_id=msg.sender_employee_id,
            sender_name=f"{me.first_name} {me.last_name}".strip(),
            body="message deleted",
            is_deleted=True,
            created_at=msg.created_at,
            edited_at=msg.edited_at,
        )
