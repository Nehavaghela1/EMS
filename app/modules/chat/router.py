import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.dependencies import get_tenant_db, require_permission
from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.rate_limit import get_user_or_ip_key, limiter
from app.modules.chat.schemas import (
    ChatMessageCreate,
    ChatMessageResponse,
    ChatMessageUpdate,
    ChatThreadCreate,
    ChatThreadResponse,
)
from app.modules.chat.service import ChatService
from app.modules.identity.models import User

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/threads", response_model=list[ChatThreadResponse])
def list_threads(
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).list_threads(user.company_id, user)


@router.get("/unread-count")
def get_unread_count(
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return {"unread_count": ChatService(db).total_unread(user.company_id, user)}


@router.post("/threads", response_model=ChatThreadResponse, status_code=201)
def create_thread(
    data: ChatThreadCreate,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).create_thread(user.company_id, user, data)


@router.get("/threads/{thread_id}/messages", response_model=list[ChatMessageResponse])
def list_messages(
    thread_id: uuid.UUID,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).list_messages(user.company_id, user, thread_id)


@router.post("/threads/{thread_id}/messages", response_model=ChatMessageResponse, status_code=201)
@limiter.limit("60/minute", key_func=get_user_or_ip_key)
def send_message(
    request: Request,
    thread_id: uuid.UUID,
    data: ChatMessageCreate,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).send_message(user.company_id, user, thread_id, data)


@router.put("/threads/{thread_id}/messages/{message_id}", response_model=ChatMessageResponse)
def edit_message(
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    data: ChatMessageUpdate,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).edit_message(user.company_id, user, thread_id, message_id, data)


@router.delete("/threads/{thread_id}/messages/{message_id}", response_model=ChatMessageResponse)
def delete_message(
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    user: User = Depends(
        require_permission("hr.employees", PermissionLevel.view, PermissionScope.own)
    ),
    db: Session = Depends(get_tenant_db),
):
    return ChatService(db).delete_message(user.company_id, user, thread_id, message_id)
