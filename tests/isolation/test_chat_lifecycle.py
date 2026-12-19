"""RLS isolation for the package 7 chat tables: chat_attachments, chat_mentions,
chat_reads (prompt section 6, test 11)."""

import uuid
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.chat.models import (
    ChatAttachment,
    ChatMember,
    ChatMention,
    ChatMessage,
    ChatRead,
    ChatThread,
)
from app.modules.hr.models import Employee
from app.modules.platform.models import FileObject
from tests.conftest import TenantContext

TABLES = (ChatAttachment, ChatMention, ChatRead)


def _seed(db: Session, cid: uuid.UUID) -> ChatThread:
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    emp = Employee(
        company_id=cid,
        employee_code=f"I{uuid.uuid4().hex[:6]}",
        first_name="I",
        last_name="So",
        email=f"{uuid.uuid4().hex[:6]}@iso.test",
        hire_date=date(2024, 1, 1),
    )
    db.add(emp)
    db.flush()
    thread = ChatThread(company_id=cid, kind="group", name="Iso", created_by=emp.id)
    db.add(thread)
    db.flush()
    db.add(ChatMember(company_id=cid, thread_id=thread.id, employee_id=emp.id, joined_at=utcnow()))
    msg = ChatMessage(company_id=cid, thread_id=thread.id, sender_employee_id=emp.id, body="b")
    fobj = FileObject(
        company_id=cid,
        file_name="a.png",
        file_type="image/png",
        file_size=1,
        storage_path="/nowhere/a.png",
    )
    db.add_all([msg, fobj])
    db.flush()
    db.add_all(
        [
            ChatAttachment(
                company_id=cid,
                message_id=msg.id,
                file_object_id=fobj.id,
                file_url="/chat/attachments/x/link",
                file_name="a.png",
                mime_type="image/png",
                size_bytes=1,
                uploaded_by=emp.id,
            ),
            ChatMention(company_id=cid, message_id=msg.id, mentioned_employee_id=emp.id),
            ChatRead(
                company_id=cid,
                thread_id=thread.id,
                employee_id=emp.id,
                last_read_message_id=msg.id,
                last_read_at=utcnow(),
            ),
        ]
    )
    db.commit()
    return thread


def test_another_tenant_sees_none_of_the_rows(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _seed(db, company_a.company_id)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert [db.query(t).count() for t in TABLES] == [1, 1, 1]

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert [db.query(t).count() for t in TABLES] == [0, 0, 0]
    assert db.query(ChatMessage).count() == 0


def test_the_platform_flag_reads_every_chat_table(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    _seed(db, company_a.company_id)
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=True)
    for table in ("chat_attachments", "chat_mentions", "chat_reads"):
        n = db.execute(
            text(f"SELECT count(*) FROM {table} WHERE company_id = :c"),
            {"c": company_a.company_id},
        ).scalar()
        assert n == 1, table


def test_a_tenant_cannot_write_a_read_point_for_another(
    db: Session, company_a: TenantContext, company_b: TenantContext
):
    thread = _seed(db, company_a.company_id)
    member = db.query(ChatMember).filter(ChatMember.thread_id == thread.id).one()
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(
        ChatRead(
            company_id=company_a.company_id,
            thread_id=thread.id,
            employee_id=member.employee_id,
            last_read_at=utcnow(),
        )
    )
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
