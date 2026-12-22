"""CRUD service functions for Message records with ownership checks."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.message import Message
from app.schemas.message import MessageCreate
from app.services.conversation_service import (
    _validate_pagination,
    get_conversation_for_user,
)
from app.services.exceptions import NotFoundError


def create_message(
    db: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: MessageCreate,
) -> Message:
    """Save a message inside a conversation owned by `user_id`."""
    conversation = get_conversation_for_user(db, user_id, conversation_id)

    now = datetime.now(timezone.utc)
    message = Message(
        conversation_id=conversation.id,
        role=payload.role,
        content=payload.content,
        created_at=now,
    )
    conversation.updated_at = now

    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def get_message_for_user(
    db: Session,
    user_id: uuid.UUID,
    message_id: uuid.UUID,
) -> Message:
    """Retrieve a single message only if its parent conversation belongs to `user_id`."""
    stmt = (
        select(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Message.id == message_id,
            Conversation.user_id == user_id,
        )
    )
    message = db.execute(stmt).scalar_one_or_none()
    if message is None:
        raise NotFoundError("Message not found.")
    return message


def list_messages_for_conversation(
    db: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Message], int]:
    """List messages in a user-owned conversation in chronological order."""
    _validate_pagination(limit, offset)
    conversation = get_conversation_for_user(db, user_id, conversation_id)

    total_stmt = (
        select(func.count())
        .select_from(Message)
        .where(Message.conversation_id == conversation.id)
    )
    total = db.execute(total_stmt).scalar_one()

    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.execute(stmt).scalars().all())
    return items, total
