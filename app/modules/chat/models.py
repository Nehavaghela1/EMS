import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


class ChatThread(TenantBase):
    __tablename__ = "chat_threads"
    __table_args__ = (
        Index(
            "uq_chat_threads_direct_pair",
            "company_id",
            "direct_pair_key",
            unique=True,
            postgresql_where=text("kind = 'direct' AND deleted_at IS NULL"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # "direct" | "group"
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    direct_pair_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatMember(TenantBase):
    __tablename__ = "chat_members"
    __table_args__ = (
        UniqueConstraint("thread_id", "employee_id", name="uq_chat_members_thread_emp"),
    )

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatMessage(TenantBase):
    __tablename__ = "chat_messages"

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatAttachment(TenantBase):
    """Package 7: a file sent with a message. Tied to the message, not the thread: deleting
    the message row deletes this row (ON DELETE CASCADE). The bytes are a FileObject
    stored under a random name; ``file_url`` is the chat link route, never a storage path."""

    __tablename__ = "chat_attachments"

    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_object_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("file_objects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_url: Mapped[str] = mapped_column(String(500), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )


class ChatMention(TenantBase):
    __tablename__ = "chat_mentions"
    __table_args__ = (
        UniqueConstraint(
            "message_id", "mentioned_employee_id", name="uq_chat_mentions_message_employee"
        ),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mentioned_employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatRead(TenantBase):
    """How far one member has read one thread. Unread counts are derived from it, never
    stored."""

    __tablename__ = "chat_reads"
    __table_args__ = (
        UniqueConstraint("thread_id", "employee_id", name="uq_chat_reads_thread_employee"),
    )

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    last_read_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True
    )
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ChatUserSettings(TenantBase):
    """RLS: Yes. One person's chat display choices (9A G5). No row means the plain theme."""

    __tablename__ = "chat_user_settings"
    __table_args__ = (UniqueConstraint("employee_id", name="uq_chat_user_settings_employee"),)

    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    theme: Mapped[str] = mapped_column(String(30), nullable=False, server_default="plain")
