"""chat: attachments, mentions, read state (package 7)

Revision ID: f4c8a2d6b1e3
Revises: e7b3c9a1d5f2
Create Date: 2026-12-19 09:00:00.000000

Three tenant tables, each with its RLS policy here. ``chat_reads`` starts from each
member's old ``chat_members.last_read_at`` so nobody's unread counts jump on upgrade; the
old column stays for one release.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "f4c8a2d6b1e3"
down_revision: str | Sequence[str] | None = "e7b3c9a1d5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "chat_attachments",
        *_base(),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_messages.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "file_object_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("file_objects.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("file_url", sa.String(length=500), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column(
            "uploaded_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    enable_rls("chat_attachments")

    op.create_table(
        "chat_mentions",
        *_base(),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_messages.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "mentioned_employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "message_id", "mentioned_employee_id", name="uq_chat_mentions_message_employee"
        ),
    )
    enable_rls("chat_mentions")

    op.create_table(
        "chat_reads",
        *_base(),
        sa.Column(
            "thread_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_threads.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "last_read_message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("thread_id", "employee_id", name="uq_chat_reads_thread_employee"),
    )
    enable_rls("chat_reads")

    # Carry each member's old read point over (FORCE RLS applies to the owner too).
    op.execute("SELECT set_config('app.is_platform_admin', 'on', true)")
    op.execute(
        """
        INSERT INTO chat_reads (id, company_id, thread_id, employee_id, last_read_at)
        SELECT gen_random_uuid(), m.company_id, m.thread_id, m.employee_id, m.last_read_at
        FROM chat_members m
        WHERE m.last_read_at IS NOT NULL AND m.deleted_at IS NULL
        """
    )
    op.execute("SELECT set_config('app.is_platform_admin', '', true)")


def downgrade() -> None:
    op.drop_table("chat_reads")
    op.drop_table("chat_mentions")
    op.drop_table("chat_attachments")
