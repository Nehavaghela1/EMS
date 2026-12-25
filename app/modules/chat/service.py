"""Chat business rules (package 7 rebuild). Queries live in ``repository``; this owns
every commit. Events are pushed only after the commit that makes them true.

Who may chat with whom follows the caller's ``hr.employees`` grant (the directory
scope): company reach → everyone; team or department reach → own department, own manager
and direct reports; own reach → own department and own manager. A message body never
appears in an error or an audit row.
"""

from __future__ import annotations

import logging
import unicodedata
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import event_stream
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.permission_catalogue import PermissionScope
from app.core.permissions import effective_permission
from app.core.time import utcnow
from app.modules.chat.models import (
    ChatAttachment,
    ChatMember,
    ChatMention,
    ChatMessage,
    ChatRead,
    ChatThread,
    ChatUserSettings,
)
from app.modules.chat.repository import ChatRepository
from app.modules.chat.schemas import (
    ChatAttachmentLink,
    ChatAttachmentOut,
    ChatMembersAdd,
    ChatMessageCreate,
    ChatMessageResponse,
    ChatMessageUpdate,
    ChatPerson,
    ChatSettingsResponse,
    ChatSettingsUpdate,
    ChatThreadCreate,
    ChatThreadResponse,
)
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.platform.service import AuditService, NotificationService

logger = logging.getLogger(__name__)

RETENTION_KEY = "chat.retention_days"
ATTACHMENT_LIMIT_KEY = "chat.attachment_max_mb"
SWEEP_BATCH = 500
_DONE = {"edit": "edited", "delete": "deleted"}
#: Package 23 (box 18, ``chat.group_creation``): which roles may start a group chat.
GROUP_CREATORS: dict[str, frozenset[UserRole] | None] = {
    "everyone": None,
    "managers_and_hr": frozenset({UserRole.manager, UserRole.hr_admin, UserRole.owner}),
    "hr_only": frozenset({UserRole.hr_admin, UserRole.owner}),
}
PEOPLE_LIMIT = 20


PREVIEW_CHARS = 80


def _is_extender(ch: str) -> bool:
    """A code point that belongs to the character before it (9A G3)."""
    cp = ord(ch)
    return (
        cp == 0x200D  # zero-width joiner
        or 0xFE00 <= cp <= 0xFE0F  # variation selectors
        or 0x1F3FB <= cp <= 0x1F3FF  # skin-tone modifiers
        or 0xE0020 <= cp <= 0xE007F  # tag characters (subdivision flags)
        or cp == 0x20E3  # keycap
        or unicodedata.category(ch) in ("Mn", "Me", "Mc")
    )


def _cut(text: str, limit: int = PREVIEW_CHARS) -> str:
    """At most ``limit`` code points, never splitting an emoji or accented letter.

    Steps back while the cut would leave a joiner or modifier behind, or land
    between two regional indicators of one flag.
    """
    if len(text) <= limit:
        return text
    n = limit
    while n > 0 and (_is_extender(text[n]) or text[n - 1] == "\u200d"):
        n -= 1
    # A flag is two regional indicators: do not keep an odd one.
    run = 0
    while run < n and 0x1F1E6 <= ord(text[n - 1 - run]) <= 0x1F1FF:
        run += 1
    if run % 2 == 1 and n < len(text) and 0x1F1E6 <= ord(text[n]) <= 0x1F1FF:
        n -= 1
    return text[:n]


def _name(emp: Employee) -> str:
    return f"{emp.first_name} {emp.last_name}".strip()


def avatar_of(emp: Employee) -> str | None:
    """The chat avatar IS the employee's profile photo, read from the employee record.
    Someone who keeps their photo to themselves shows none."""
    if emp.avatar_visibility == "only_me":
        return None
    return emp.avatar_url


def person(emp: Employee) -> ChatPerson:
    return ChatPerson(employee_id=emp.id, name=_name(emp), avatar_url=avatar_of(emp))


class Upload:
    """One file as the router read it. ``client_type`` is ignored on purpose: the type is
    taken from the bytes."""

    def __init__(self, name: str, data: bytes, client_type: str | None = None) -> None:
        self.name = name
        self.data = data
        self.client_type = client_type


class ChatService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ChatRepository(db)

    # -- who ---------------------------------------------------------------------------

    def _me(self, company_id: uuid.UUID, user: User) -> Employee:
        emp = self.repo.employee_for_user(company_id, user.id)
        if emp is None:
            raise NotFoundError("Employee profile not found.")
        return emp

    def my_employee_id(self, user: User) -> uuid.UUID:
        return self._me(user.company_id, user).id

    def _reach(self, user: User, me: Employee) -> list:
        grant = effective_permission(
            self.db, company_id=me.company_id, role=user.role, key="hr.employees"
        )
        return self.repo.reach_filter(
            me,
            whole_company=grant.scope == PermissionScope.company,
            reports=grant.scope
            in (PermissionScope.team, PermissionScope.department, PermissionScope.location),
        )

    def people(self, user: User, q: str | None) -> list[ChatPerson]:
        """The colleague picker (new chat and @ mentions): only people the caller's
        directory reach covers."""
        me = self._me(user.company_id, user)
        term = (q or "").strip()[:100] or None
        rows = self.repo.people(
            user.company_id, self._reach(user, me), q=term, exclude=me.id, limit=PEOPLE_LIMIT
        )
        return [person(e) for e in rows]

    def _require_member(
        self, company_id: uuid.UUID, thread_id: uuid.UUID, emp_id: uuid.UUID
    ) -> tuple[ChatThread, ChatMember]:
        """Missing, another company's, and not a member all look the same: 404."""
        thread = self.repo.thread(company_id, thread_id)
        member = self.repo.member(company_id, thread_id, emp_id) if thread else None
        if thread is None or member is None:
            raise NotFoundError("Thread not found.")
        return thread, member

    # -- threads -----------------------------------------------------------------------

    def _thread_out(
        self, company_id: uuid.UUID, thread: ChatThread, me: Employee
    ) -> ChatThreadResponse:
        ids = self.repo.member_ids(thread.id)
        members = self.repo.employees(company_id, ids)
        last = self.repo.last_message(thread.id)
        read = self.repo.read(thread.id, me.id)
        return ChatThreadResponse(
            id=thread.id,
            kind=thread.kind,
            name=thread.name,
            last_message_at=thread.last_message_at,
            created_at=thread.created_at,
            unread_count=self.repo.unread_count(company_id, thread.id, me.id),
            last_message_preview=_cut(last.body) if last else None,
            member_employee_ids=ids,
            members=[person(e) for e in members],
            created_by=thread.created_by,
            last_read_message_id=read.last_read_message_id if read else None,
            last_read_at=read.last_read_at if read else None,
        )

    def list_threads(self, company_id: uuid.UUID, user: User) -> list[ChatThreadResponse]:
        me = self._me(company_id, user)
        return [
            self._thread_out(company_id, t, me) for t in self.repo.threads_for(company_id, me.id)
        ]

    def total_unread(self, company_id: uuid.UUID, user: User) -> int:
        me = self._me(company_id, user)
        return sum(
            self.repo.unread_count(company_id, t.id, me.id)
            for t in self.repo.threads_for(company_id, me.id)
        )

    def create_thread(
        self, company_id: uuid.UUID, user: User, data: ChatThreadCreate
    ) -> ChatThreadResponse:
        me = self._me(company_id, user)
        if data.kind == "group":
            # Package 23 (box 18): who may start a group chat.
            allowed = GROUP_CREATORS[self._setting(company_id, "chat.group_creation")]
            if allowed is not None and user.role not in allowed:
                raise ForbiddenError("Your company lets only some people start a group chat.")
        target_ids = [eid for eid in dict.fromkeys(data.member_employee_ids) if eid != me.id]
        if not target_ids:
            raise ValidationError("Choose at least one other person.")
        targets = self.repo.employees(company_id, target_ids)
        if len(targets) != len(target_ids):
            raise NotFoundError("Employee not found.")
        reach = self._reach(user, me)
        for t in targets:
            if not self.repo.in_reach(company_id, reach, t.id):
                raise ForbiddenError(
                    "You can only start a chat with people your directory access covers."
                )

        now = utcnow()
        pair_key: str | None = None
        if data.kind == "direct":
            if len(target_ids) != 1:
                raise ValidationError("A direct chat has exactly one other person.")
            a, b = sorted([str(me.id), str(target_ids[0])])
            pair_key = f"{a}:{b}"
            existing = self.repo.direct_thread(company_id, pair_key)
            if existing is not None:
                return self._thread_out(company_id, existing, me)

        thread = ChatThread(
            company_id=company_id,
            kind=data.kind,
            name=data.name.strip() if data.name else None,
            direct_pair_key=pair_key,
            created_by=me.id,
        )
        self.repo.add(thread)
        try:
            self.repo.flush()
        except IntegrityError:
            self.db.rollback()
            existing = self.repo.direct_thread(company_id, pair_key) if pair_key else None
            if existing is None:
                raise ConflictError("That chat already exists.") from None
            return self._thread_out(company_id, existing, me)

        all_ids = [me.id, *target_ids]
        for eid in all_ids:
            self.repo.add(
                ChatMember(
                    company_id=company_id, thread_id=thread.id, employee_id=eid, joined_at=now
                )
            )
        self.repo.add(
            ChatRead(
                company_id=company_id, thread_id=thread.id, employee_id=me.id, last_read_at=now
            )
        )
        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="chat_thread.create",
            entity_type="chat_thread",
            entity_id=thread.id,
            details={"kind": thread.kind, "member_count": len(all_ids)},
        )
        self.db.commit()
        self.db.refresh(thread)
        return self._thread_out(company_id, thread, me)

    # -- group members (9A G2) ---------------------------------------------------------

    def _group_i_manage(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID
    ) -> tuple[ChatThread, Employee]:
        """A group the caller is in (else 404) and manages (else 403)."""
        me = self._me(company_id, user)
        thread, _ = self._require_member(company_id, thread_id, me.id)
        if thread.kind != "group":
            raise ConflictError("Members can only be changed in a group chat.")
        if thread.created_by != me.id:
            raise ForbiddenError("Only the person who manages this group can change its members.")
        return thread, me

    def add_members(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID, data: ChatMembersAdd
    ) -> ChatThreadResponse:
        thread, me = self._group_i_manage(company_id, user, thread_id)
        current = set(self.repo.member_ids(thread.id))
        new_ids = [e for e in dict.fromkeys(data.member_employee_ids) if e not in current]
        targets = self.repo.employees(company_id, new_ids)
        if len(targets) != len(new_ids):
            raise NotFoundError("Employee not found.")
        reach = self._reach(user, me)
        for t in targets:
            if not self.repo.in_reach(company_id, reach, t.id):
                raise ForbiddenError("You can only add people your directory access covers.")
        now = utcnow()
        for eid in new_ids:
            self.repo.add(
                ChatMember(
                    company_id=company_id, thread_id=thread.id, employee_id=eid, joined_at=now
                )
            )
        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="chat_thread.members_added",
            entity_type="chat_thread",
            entity_id=thread.id,
            details={"added_count": len(new_ids)},
        )
        self.db.commit()
        return self._thread_out(company_id, thread, me)

    def remove_member(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID, employee_id: uuid.UUID
    ) -> ChatThreadResponse:
        thread, me = self._group_i_manage(company_id, user, thread_id)
        if employee_id == me.id:
            raise ValidationError("To leave the group, use Leave group.")
        row = self.repo.member(company_id, thread.id, employee_id)
        if row is None:
            raise NotFoundError("That person is not in this group.")
        # A hard delete: the (thread, employee) pair is unique, so a soft-deleted row
        # would stop the person being added back later.
        self.repo.delete(row)
        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="chat_thread.member_removed",
            entity_type="chat_thread",
            entity_id=thread.id,
            details={},
        )
        self.db.commit()
        return self._thread_out(company_id, thread, me)

    def leave_group(self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID) -> None:
        me = self._me(company_id, user)
        thread, row = self._require_member(company_id, thread_id, me.id)
        if thread.kind != "group":
            raise ConflictError("You can only leave a group chat.")
        self.repo.delete(row)
        self.repo.flush()
        remaining = self.repo.members_by_join(thread.id)
        if not remaining:
            thread.deleted_at = utcnow()
        elif thread.created_by == me.id:
            # The longest-standing member takes over managing the group.
            thread.created_by = remaining[0].employee_id
        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="chat_thread.left",
            entity_type="chat_thread",
            entity_id=thread.id,
            details={"closed": not remaining},
        )
        self.db.commit()

    # -- messages ----------------------------------------------------------------------

    def _messages_out(
        self, company_id: uuid.UUID, msgs: list[ChatMessage]
    ) -> list[ChatMessageResponse]:
        ids = [m.id for m in msgs]
        sender_ids = list({m.sender_employee_id for m in msgs})
        senders = {e.id: e for e in self.repo.employees(company_id, sender_ids)}
        files: dict[uuid.UUID, list[ChatAttachmentOut]] = {}
        for a in self.repo.attachments(ids):
            files.setdefault(a.message_id, []).append(ChatAttachmentOut.model_validate(a))
        mentioned: dict[uuid.UUID, list[uuid.UUID]] = {}
        for mn in self.repo.mentions(ids):
            mentioned.setdefault(mn.message_id, []).append(mn.mentioned_employee_id)
        out = []
        for m in msgs:
            sender = senders.get(m.sender_employee_id)
            gone = m.deleted_at is not None
            out.append(
                ChatMessageResponse(
                    id=m.id,
                    thread_id=m.thread_id,
                    sender_employee_id=m.sender_employee_id,
                    sender_name=_name(sender) if sender else None,
                    sender_avatar_url=avatar_of(sender) if sender else None,
                    body="message deleted" if gone else m.body,
                    is_deleted=gone,
                    created_at=m.created_at,
                    edited_at=m.edited_at,
                    attachments=[] if gone else files.get(m.id, []),
                    mention_employee_ids=[] if gone else mentioned.get(m.id, []),
                )
            )
        return out

    def _mark_read(
        self,
        company_id: uuid.UUID,
        thread_id: uuid.UUID,
        me: Employee,
        upto: ChatMessage | None,
    ) -> None:
        """Move the read point forward to ``upto`` (or to now when the thread is empty).
        Never backwards: reading an older part again changes nothing."""
        when = upto.created_at if upto is not None else utcnow()
        read = self.repo.read(thread_id, me.id)
        if read is None:
            self.repo.add(
                ChatRead(
                    company_id=company_id,
                    thread_id=thread_id,
                    employee_id=me.id,
                    last_read_message_id=upto.id if upto else None,
                    last_read_at=when,
                )
            )
        elif when > read.last_read_at:
            read.last_read_at = when
            read.last_read_message_id = upto.id if upto else read.last_read_message_id

    def list_messages(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID
    ) -> list[ChatMessageResponse]:
        """Opening a thread reads all of it."""
        me = self._me(company_id, user)
        self._require_member(company_id, thread_id, me.id)
        msgs = self.repo.messages(company_id, thread_id)
        self._mark_read(company_id, thread_id, me, msgs[-1] if msgs else None)
        self.db.commit()
        return self._messages_out(company_id, msgs)

    def mark_read(
        self,
        company_id: uuid.UUID,
        user: User,
        thread_id: uuid.UUID,
        message_id: uuid.UUID | None,
    ) -> int:
        """Read up to one message (or all). Returns the thread's unread count after."""
        me = self._me(company_id, user)
        self._require_member(company_id, thread_id, me.id)
        if message_id is None:
            upto = self.repo.last_message(thread_id)
        else:
            upto = self.repo.message(company_id, thread_id, message_id)
            if upto is None:
                raise NotFoundError("Message not found.")
        self._mark_read(company_id, thread_id, me, upto)
        self.db.commit()
        return self.repo.unread_count(company_id, thread_id, me.id)

    def _attachment_limit(self, company_id: uuid.UUID) -> tuple[int, int]:
        from app.modules.identity.service import SettingsService

        mb = int(SettingsService(self.db).value(company_id, ATTACHMENT_LIMIT_KEY))
        return mb, mb * 1024 * 1024

    def check_uploads(
        self, company_id: uuid.UUID, uploads: list[Upload]
    ) -> list[tuple[str, str, str]]:
        """Size and type, from the bytes. The type the client claims is never used."""
        from app.core.upload_validation import validate_document_upload

        mb, limit = self._attachment_limit(company_id)
        checked = []
        for up in uploads:
            if len(up.data) > limit:
                raise ValidationError(
                    f"A chat attachment can be at most {mb} MB.",
                    details={"field": "files", "limit_mb": mb},
                )
            checked.append(validate_document_upload(up.name, up.data))
        return checked

    def send_message(
        self,
        company_id: uuid.UUID,
        user: User,
        thread_id: uuid.UUID,
        data: ChatMessageCreate,
        uploads: list[Upload] | None = None,
    ) -> ChatMessageResponse:
        from app.modules.platform.service import FileService

        me = self._me(company_id, user)
        thread, _ = self._require_member(company_id, thread_id, me.id)
        uploads = uploads or []
        checked = self.check_uploads(company_id, uploads)
        member_ids = self.repo.member_ids(thread.id)
        mention_ids = [e for e in dict.fromkeys(data.mention_employee_ids) if e != me.id]
        if any(e not in member_ids for e in mention_ids):
            raise ValidationError(
                "You can only mention people in this conversation.",
                details={"field": "mention_employee_ids"},
            )

        # Files first: FileService commits each stored upload on its own.
        files = FileService(self.db)
        stored = [
            (files.upload_file(company_id, user.id, up.name, kind, up.data, actor=user), name, kind)
            for up, (name, _ext, kind) in zip(uploads, checked, strict=True)
        ]

        now = utcnow()
        msg = ChatMessage(
            company_id=company_id,
            thread_id=thread.id,
            sender_employee_id=me.id,
            body=data.body.strip(),
            # The app clock, not the transaction's now(): two messages in one instant
            # must still order, because read points compare times.
            created_at=now,
        )
        self.repo.add(msg)
        self.repo.flush()
        for fobj, name, kind in stored:
            att = ChatAttachment(
                company_id=company_id,
                message_id=msg.id,
                file_object_id=fobj.id,
                file_url="",
                file_name=name,
                mime_type=kind,
                size_bytes=fobj.file_size,
                uploaded_by=me.id,
            )
            self.repo.add(att)
            self.repo.flush()
            att.file_url = f"/chat/attachments/{att.id}/link"
        for eid in mention_ids:
            self.repo.add(
                ChatMention(company_id=company_id, message_id=msg.id, mentioned_employee_id=eid)
            )
        for emp in self.repo.employees(company_id, mention_ids):
            if emp.user_id is not None:
                NotificationService(self.db).notify(
                    company_id=company_id,
                    user_id=emp.user_id,
                    type="chat_mention",
                    title=f"{_name(me)} mentioned you",
                    message=f"{_name(me)} mentioned you in a chat.",
                    action_url=f"/chat?thread={thread.id}",
                    entity_type="chat_thread",
                    entity_id=thread.id,
                )
        thread.last_message_at = now
        self.repo.flush()
        self._mark_read(company_id, thread.id, me, msg)
        self.db.commit()
        self.db.refresh(msg)
        out = self._messages_out(company_id, [msg])[0]
        event_stream.publish(
            company_id,
            [e for e in member_ids if e != me.id],
            {
                "type": "chat.message",
                "thread_id": str(thread.id),
                "thread_name": thread.name,
                "message_id": str(msg.id),
                "sender_employee_id": str(me.id),
                "sender_name": _name(me),
                "sender_avatar_url": avatar_of(me),
                "preview": _cut(out.body),
                "mentioned": [str(e) for e in mention_ids],
            },
        )
        return out

    def typing(self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID) -> None:
        me = self._me(company_id, user)
        self._require_member(company_id, thread_id, me.id)
        event_stream.publish(
            company_id,
            [e for e in self.repo.member_ids(thread_id) if e != me.id],
            {"type": "chat.typing", "thread_id": str(thread_id), "name": _name(me)},
        )

    def _own_message(
        self,
        company_id: uuid.UUID,
        user: User,
        thread_id: uuid.UUID,
        message_id: uuid.UUID,
        verb: str,
    ) -> ChatMessage:
        me = self._me(company_id, user)
        self._require_member(company_id, thread_id, me.id)
        msg = self.repo.message(company_id, thread_id, message_id)
        if msg is None:
            raise NotFoundError("Message not found.")
        if msg.sender_employee_id != me.id:
            raise ForbiddenError(f"You can only {verb} your own messages.")
        # Package 23 (box 18): chat.edit_window_minutes / chat.delete_window_minutes.
        window = self._setting(company_id, f"chat.{verb}_window_minutes")
        if window == "never":
            raise ForbiddenError(f"Messages cannot be {_DONE[verb]} in this company once sent.")
        if window != "always" and utcnow() > msg.created_at + timedelta(minutes=int(window)):
            raise ForbiddenError(
                f"A message can only be {_DONE[verb]} within {window} minutes of sending it."
            )
        return msg

    def _setting(self, company_id: uuid.UUID, key: str) -> Any:
        from app.modules.identity.service import SettingsService

        return SettingsService(self.db).value(company_id, key)

    def _changed(self, company_id: uuid.UUID, msg: ChatMessage, kind: str) -> None:
        event_stream.publish(
            company_id,
            [e for e in self.repo.member_ids(msg.thread_id) if e != msg.sender_employee_id],
            {"type": kind, "thread_id": str(msg.thread_id), "message_id": str(msg.id)},
        )

    def edit_message(
        self,
        company_id: uuid.UUID,
        user: User,
        thread_id: uuid.UUID,
        message_id: uuid.UUID,
        data: ChatMessageUpdate,
    ) -> ChatMessageResponse:
        msg = self._own_message(company_id, user, thread_id, message_id, "edit")
        msg.body = data.body.strip()
        msg.edited_at = utcnow()
        self.db.commit()
        self.db.refresh(msg)
        self._changed(company_id, msg, "chat.edited")
        return self._messages_out(company_id, [msg])[0]

    def delete_message(
        self, company_id: uuid.UUID, user: User, thread_id: uuid.UUID, message_id: uuid.UUID
    ) -> ChatMessageResponse:
        msg = self._own_message(company_id, user, thread_id, message_id, "delete")
        msg.deleted_at = utcnow()
        msg.body = ""
        self.db.commit()
        self.db.refresh(msg)
        self._changed(company_id, msg, "chat.deleted")
        return self._messages_out(company_id, [msg])[0]

    # -- files -------------------------------------------------------------------------

    def attachment_link(
        self, company_id: uuid.UUID, user: User, attachment_id: uuid.UUID
    ) -> ChatAttachmentLink:
        """A signed, short-lived download link, for members of the message's thread only."""
        from app.modules.platform.service import SIGNED_URL_TTL_SECONDS, FileService

        me = self._me(company_id, user)
        att = self.repo.attachment(company_id, attachment_id)
        msg = self.repo.message_by_id(company_id, att.message_id) if att else None
        if att is None or msg is None or self.repo.member(company_id, msg.thread_id, me.id) is None:
            raise NotFoundError("Attachment not found.")
        return ChatAttachmentLink(
            url=FileService(self.db).build_signed_url(company_id, att.file_object_id),
            expires_in_seconds=SIGNED_URL_TTL_SECONDS,
        )

    # -- retention ---------------------------------------------------------------------

    def sweep_retention(self, company_id: uuid.UUID) -> dict[str, Any]:
        """Permanently delete this company's messages older than its retention window, with
        their attachments (rows and stored files) and mentions. Returns what it removed."""
        from app.modules.identity.service import SettingsService

        days = int(SettingsService(self.db).value(company_id, RETENTION_KEY))
        cutoff = utcnow() - timedelta(days=days)
        removed = {"messages": 0, "attachments": 0, "mentions": 0, "files": 0}
        while ids := self.repo.expired_message_ids(company_id, cutoff, SWEEP_BATCH):
            stored = self.repo.files_for_messages(ids)
            removed["attachments"] += self.repo.count_attachments(ids)
            removed["mentions"] += self.repo.count_mentions(ids)
            removed["messages"] += len(ids)
            paths = [f.storage_path for f in stored]
            self.repo.delete_messages(ids)
            self.repo.delete_files([f.id for f in stored])
            self.db.commit()
            for p in paths:
                try:
                    Path(p).unlink(missing_ok=True)
                except OSError:
                    logger.warning(
                        "chat_retention_file_left", extra={"company_id": str(company_id)}
                    )
            removed["files"] += len(paths)
        return {"retention_days": days, **removed}

    # 9A G5: per-person chat theme -----------------------------------------------
    def my_settings(self, user: User) -> ChatSettingsResponse:
        me = self._me(user.company_id, user)
        row = self.repo.settings_for(user.company_id, me.id)
        theme = row.theme if row else "plain"
        # Package 23 (box 18): a background the company took off the list shows as plain.
        if theme not in self._themes(user.company_id):
            theme = "plain"
        return ChatSettingsResponse.model_validate(
            {"theme": theme, "available_themes": self._theme_list(user.company_id)}
        )

    def _themes(self, company_id: uuid.UUID) -> set[str]:
        return set(self._theme_list(company_id))

    def _theme_list(self, company_id: uuid.UUID) -> list[str]:
        return ["plain", *self._setting(company_id, "chat.allowed_themes")]

    def update_my_settings(self, user: User, data: ChatSettingsUpdate) -> ChatSettingsResponse:
        me = self._me(user.company_id, user)
        if data.theme not in self._themes(user.company_id):
            raise ValidationError(
                "Your company does not offer that chat background.", details={"field": "theme"}
            )
        row = self.repo.settings_for(user.company_id, me.id)
        if row is None:
            row = ChatUserSettings(company_id=user.company_id, employee_id=me.id, theme=data.theme)
            self.repo.add(row)
        else:
            row.theme = data.theme
        self.db.commit()
        return ChatSettingsResponse.model_validate(
            {"theme": row.theme, "available_themes": self._theme_list(user.company_id)}
        )
