"""CRUD service functions for Conversation records with ownership checks."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.user import User
from app.schemas.conversation import ConversationCreate, ConversationUpdate
from app.services.exceptions import NotFoundError, ValidationError


def _validate_pagination(limit: int, offset: int) -> None:
    if limit < 1 or limit > 100:
        raise ValidationError("limit must be between 1 and 100.")
    if offset < 0:
        raise ValidationError("offset must be zero or greater.")


def create_conversation(
    db: Session,
    user_id: uuid.UUID,
    payload: ConversationCreate,
) -> Conversation:
    """Create a new conversation owned by `user_id`."""
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")

    conversation = Conversation(user_id=user.id, title=payload.title)
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def get_conversation_for_user(
    db: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
) -> Conversation:
    """Retrieve a conversation strictly owned by `user_id`."""
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == user_id,
    )
    conversation = db.execute(stmt).scalar_one_or_none()
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    return conversation


def list_conversations_for_user(
    db: Session,
    user_id: uuid.UUID,
    *,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Conversation], int]:
    """List a user's conversations (most recently updated first) with pagination."""
    _validate_pagination(limit, offset)

    total_stmt = (
        select(func.count())
        .select_from(Conversation)
        .where(Conversation.user_id == user_id)
    )
    total = db.execute(total_stmt).scalar_one()

    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.execute(stmt).scalars().all())
    return items, total


def update_conversation(
    db: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
) -> Conversation:
    """Update a conversation owned by `user_id`."""
    conversation = get_conversation_for_user(db, user_id, conversation_id)
    if "title" in payload.model_fields_set:
        conversation.title = payload.title

    db.commit()
    db.refresh(conversation)
    return conversation


def delete_conversation(
    db: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
) -> None:
    """Delete a conversation (and its messages) owned by `user_id`."""
    conversation = get_conversation_for_user(db, user_id, conversation_id)
    db.delete(conversation)
    db.commit()
