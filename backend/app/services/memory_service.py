"""CRUD service functions for user-controlled Memory records and consent rules."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.memory import Memory, MemoryCategory, MemoryConsentStatus
from app.models.message import Message
from app.models.user import User
from app.schemas.memory import MemoryCreate, MemoryUpdate
from app.services.conversation_service import _validate_pagination
from app.services.exceptions import (
    ConsentViolationError,
    NotFoundError,
    ValidationError,
)


def _ensure_source_message_owned_by_user(
    db: Session,
    user_id: uuid.UUID,
    source_message_id: uuid.UUID,
) -> None:
    """Verify `source_message_id` belongs to a conversation owned by `user_id`."""
    stmt = (
        select(Message.id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Message.id == source_message_id,
            Conversation.user_id == user_id,
        )
    )
    if db.execute(stmt).scalar_one_or_none() is None:
        raise ValidationError("source_message_id does not belong to this user.")


def create_memory(
    db: Session,
    user_id: uuid.UUID,
    payload: MemoryCreate,
) -> Memory:
    """Create a memory for `user_id`, enforcing explicit consent before activation."""
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")

    if payload.source_message_id is not None:
        _ensure_source_message_owned_by_user(db, user.id, payload.source_message_id)

    if payload.is_active and payload.consent_status != MemoryConsentStatus.GRANTED:
        raise ConsentViolationError(
            "A memory cannot be active without explicit granted consent."
        )

    consented_at = (
        datetime.now(timezone.utc)
        if payload.consent_status == MemoryConsentStatus.GRANTED
        else None
    )

    memory = Memory(
        user_id=user.id,
        source_message_id=payload.source_message_id,
        content=payload.content,
        category=payload.category,
        consent_status=payload.consent_status,
        consented_at=consented_at,
        is_active=payload.is_active,
    )
    db.add(memory)
    db.commit()
    db.refresh(memory)
    return memory


def get_memory_for_user(
    db: Session,
    user_id: uuid.UUID,
    memory_id: uuid.UUID,
    *,
    include_deleted: bool = False,
) -> Memory:
    """Retrieve a single memory owned by `user_id`."""
    conditions = [
        Memory.id == memory_id,
        Memory.user_id == user_id,
    ]
    if not include_deleted:
        conditions.append(Memory.deleted_at.is_(None))

    stmt = select(Memory).where(*conditions)
    memory = db.execute(stmt).scalar_one_or_none()
    if memory is None:
        raise NotFoundError("Memory not found.")
    return memory


def list_memories_for_user(
    db: Session,
    user_id: uuid.UUID,
    *,
    category: MemoryCategory | None = None,
    consent_status: MemoryConsentStatus | None = None,
    active_only: bool = False,
    include_deleted: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Memory], int]:
    """List memories owned by `user_id` with optional filters and pagination."""
    _validate_pagination(limit, offset)

    conditions = [Memory.user_id == user_id]
    if not include_deleted:
        conditions.append(Memory.deleted_at.is_(None))
    if category is not None:
        conditions.append(Memory.category == category)
    if consent_status is not None:
        conditions.append(Memory.consent_status == consent_status)
    if active_only:
        conditions.append(Memory.is_active.is_(True))
        conditions.append(Memory.consent_status == MemoryConsentStatus.GRANTED)

    total_stmt = select(func.count()).select_from(Memory).where(*conditions)
    total = db.execute(total_stmt).scalar_one()

    stmt = (
        select(Memory)
        .where(*conditions)
        .order_by(Memory.updated_at.desc(), Memory.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.execute(stmt).scalars().all())
    return items, total


def get_active_memories_for_user(db: Session, user_id: uuid.UUID) -> list[Memory]:
    """Return ONLY consented, active, non-deleted memories when user opted in.

    If `user.memory_enabled` is False, always returns an empty list regardless
    of individual memory flags.
    """
    user = db.get(User, user_id)
    if user is None or not user.memory_enabled:
        return []

    stmt = (
        select(Memory)
        .where(
            Memory.user_id == user.id,
            Memory.consent_status == MemoryConsentStatus.GRANTED,
            Memory.is_active.is_(True),
            Memory.deleted_at.is_(None),
        )
        .order_by(Memory.updated_at.desc(), Memory.created_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


def update_memory(
    db: Session,
    user_id: uuid.UUID,
    memory_id: uuid.UUID,
    payload: MemoryUpdate,
) -> Memory:
    """Update a user's non-deleted memory while enforcing consent invariants."""
    memory = get_memory_for_user(db, user_id, memory_id)
    fields_set = payload.model_fields_set

    if "content" in fields_set and payload.content is not None:
        memory.content = payload.content
    if "category" in fields_set and payload.category is not None:
        memory.category = payload.category

    new_consent = (
        payload.consent_status
        if "consent_status" in fields_set and payload.consent_status is not None
        else memory.consent_status
    )

    if "is_active" in fields_set and payload.is_active is True:
        if new_consent != MemoryConsentStatus.GRANTED:
            raise ConsentViolationError(
                "A memory cannot be activated without explicit granted consent."
            )

    if "consent_status" in fields_set and payload.consent_status is not None:
        memory.consent_status = payload.consent_status
        if payload.consent_status == MemoryConsentStatus.GRANTED:
            if memory.consented_at is None:
                memory.consented_at = datetime.now(timezone.utc)
        else:
            # Pending, rejected, or revoked memories must never stay active.
            memory.is_active = False

    if "is_active" in fields_set and payload.is_active is not None:
        memory.is_active = payload.is_active

    db.commit()
    db.refresh(memory)
    return memory


def grant_consent_and_activate_memory(
    db: Session,
    user_id: uuid.UUID,
    memory_id: uuid.UUID,
) -> Memory:
    """Record explicit consent and activate a non-deleted memory."""
    memory = get_memory_for_user(db, user_id, memory_id)
    memory.consent_status = MemoryConsentStatus.GRANTED
    if memory.consented_at is None:
        memory.consented_at = datetime.now(timezone.utc)
    memory.is_active = True
    db.commit()
    db.refresh(memory)
    return memory


def activate_memory(
    db: Session,
    user_id: uuid.UUID,
    memory_id: uuid.UUID,
) -> Memory:
    """Activate an existing memory ONLY if explicit consent was already granted."""
    memory = get_memory_for_user(db, user_id, memory_id)
    if memory.consent_status != MemoryConsentStatus.GRANTED:
        raise ConsentViolationError(
            "Cannot activate a memory whose consent_status is not 'granted'."
        )
    memory.is_active = True
    db.commit()
    db.refresh(memory)
    return memory


def deactivate_memory(
    db: Session,
    user_id: uuid.UUID,
    memory_id: uuid.UUID,
) -> Memory:
    """Deactivate a memory without revoking consent or deleting it."""
    memory = get_memory_for_user(db, user_id, memory_id)
    memory.is_active = False
    db.commit()
    db.refresh(memory)
    return memory


def revoke_memory_consent(
    db: Session,
    user_id: uuid.UUID,
    memory_id: uuid.UUID,
) -> Memory:
    """Revoke consent for a memory and ensure it is immediately deactivated."""
    memory = get_memory_for_user(db, user_id, memory_id)
    memory.consent_status = MemoryConsentStatus.REVOKED
    memory.is_active = False
    db.commit()
    db.refresh(memory)
    return memory


def delete_memory(
    db: Session,
    user_id: uuid.UUID,
    memory_id: uuid.UUID,
    *,
    hard_delete: bool = False,
) -> Memory | None:
    """Soft-delete (default) or permanently delete a user's memory."""
    memory = get_memory_for_user(
        db,
        user_id,
        memory_id,
        include_deleted=hard_delete,
    )
    if hard_delete:
        db.delete(memory)
        db.commit()
        return None

    memory.is_active = False
    memory.deleted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(memory)
    return memory
