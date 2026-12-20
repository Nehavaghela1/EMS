import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.core import event_stream
from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.core.upload_validation import read_upload_file_capped
from app.modules.chat.schemas import (
    ChatAttachmentLink,
    ChatMembersAdd,
    ChatMessageCreate,
    ChatMessageResponse,
    ChatMessageUpdate,
    ChatPerson,
    ChatReadIn,
    ChatSettingsResponse,
    ChatSettingsUpdate,
    ChatThreadCreate,
    ChatThreadResponse,
)
from app.modules.chat.service import ChatService, Upload
from app.modules.identity.models import User

router = APIRouter(prefix="/chat", tags=["chat"])

# Every user gets chat (package 7, 2.7): the guard is the lowest directory grant, and
# who may be messaged is decided by that grant's reach inside the service.
_anyone = require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)


@router.get("/people", response_model=list[ChatPerson])
def list_chat_people(
    q: str | None = Query(default=None, max_length=100),
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).people(user, q)


@router.get("/settings", response_model=ChatSettingsResponse)
def get_chat_settings(user: User = Depends(_anyone), db: Session = Depends(get_tenant_db)):
    """9A G5: the signed-in person's own chat theme."""
    return ChatService(db).my_settings(user)


@router.put("/settings", response_model=ChatSettingsResponse)
def update_chat_settings(
    data: ChatSettingsUpdate, user: User = Depends(_anyone), db: Session = Depends(get_tenant_db)
):
    return ChatService(db).update_my_settings(user, data)


@router.get("/threads", response_model=list[ChatThreadResponse])
def list_threads(user: User = Depends(_anyone), db: Session = Depends(get_tenant_db)):
    return ChatService(db).list_threads(user.company_id, user)


@router.get("/unread-count")
def get_unread_count(user: User = Depends(_anyone), db: Session = Depends(get_tenant_db)):
    return {"unread_count": ChatService(db).total_unread(user.company_id, user)}


@router.post("/threads", response_model=ChatThreadResponse, status_code=201)
def create_thread(
    data: ChatThreadCreate,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).create_thread(user.company_id, user, data)


@router.post("/threads/{thread_id}/members", response_model=ChatThreadResponse)
def add_group_members(
    thread_id: uuid.UUID,
    data: ChatMembersAdd,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    """9A G2: the group's manager adds people."""
    return ChatService(db).add_members(user.company_id, user, thread_id, data)


@router.delete("/threads/{thread_id}/members/{employee_id}", response_model=ChatThreadResponse)
def remove_group_member(
    thread_id: uuid.UUID,
    employee_id: uuid.UUID,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    """9A G2: the group's manager removes someone."""
    return ChatService(db).remove_member(user.company_id, user, thread_id, employee_id)


@router.post("/threads/{thread_id}/leave", status_code=204)
def leave_group(
    thread_id: uuid.UUID,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
) -> Response:
    """9A G2: any member leaves a group."""
    ChatService(db).leave_group(user.company_id, user, thread_id)
    return Response(status_code=204)


@router.get("/threads/{thread_id}/messages", response_model=list[ChatMessageResponse])
def list_messages(
    thread_id: uuid.UUID,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).list_messages(user.company_id, user, thread_id)


@router.post("/threads/{thread_id}/messages", response_model=ChatMessageResponse, status_code=201)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def send_message(
    request: Request,
    thread_id: uuid.UUID,
    data: ChatMessageCreate,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).send_message(user.company_id, user, thread_id, data)


@router.post(
    "/threads/{thread_id}/messages/upload",
    response_model=ChatMessageResponse,
    status_code=201,
)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
async def send_message_with_files(
    request: Request,
    thread_id: uuid.UUID,
    body: str = Form(..., min_length=1, max_length=4000),
    mention_employee_ids: list[uuid.UUID] = Form(default_factory=list),
    files: list[UploadFile] = File(...),
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    uploads = [
        Upload(f.filename or "file", await read_upload_file_capped(f), f.content_type)
        for f in files
    ]
    data = ChatMessageCreate(body=body, mention_employee_ids=mention_employee_ids)
    return ChatService(db).send_message(user.company_id, user, thread_id, data, uploads)


@router.post("/threads/{thread_id}/read")
def mark_thread_read(
    thread_id: uuid.UUID,
    data: ChatReadIn,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    unread = ChatService(db).mark_read(user.company_id, user, thread_id, data.message_id)
    return {"thread_id": thread_id, "unread_count": unread}


@router.post("/threads/{thread_id}/typing", status_code=204)
@limiter.limit("30/minute", key_func=get_user_or_ip_key)
def send_typing(
    request: Request,
    thread_id: uuid.UUID,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    ChatService(db).typing(user.company_id, user, thread_id)


@router.put("/threads/{thread_id}/messages/{message_id}", response_model=ChatMessageResponse)
def edit_message(
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    data: ChatMessageUpdate,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).edit_message(user.company_id, user, thread_id, message_id, data)


@router.delete("/threads/{thread_id}/messages/{message_id}", response_model=ChatMessageResponse)
def delete_message(
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).delete_message(user.company_id, user, thread_id, message_id)


@router.get("/attachments/{attachment_id}/link", response_model=ChatAttachmentLink)
def get_attachment_link(
    attachment_id: uuid.UUID,
    user: User = Depends(_anyone),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).attachment_link(user.company_id, user, attachment_id)


@router.get("/stream")
def chat_stream(user: User = Depends(_anyone), db: Session = Depends(get_tenant_db)):
    """Server-sent events for the signed-in person (new messages, edits, typing). The
    company and the person come from the verified token, never from the request."""
    me = ChatService(db).my_employee_id(user)
    return StreamingResponse(
        event_stream.event_source(user.company_id, me),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
