"""User-controlled Memory ORM model."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.message import Message
    from app.models.user import User


class MemoryCategory(str, Enum):
    """High-level categories for user-controlled memories."""

    PREFERENCE = "preference"
    LIFE_EVENT = "life_event"
    GOAL = "goal"
    BOUNDARY = "boundary"
    EMOTIONAL_PATTERN = "emotional_pattern"
    RELATIONSHIP = "relationship"
    OTHER = "other"


class MemoryConsentStatus(str, Enum):
    """Explicit consent lifecycle state for a memory item."""

    PENDING = "pending"
    GRANTED = "granted"
    REJECTED = "rejected"
    REVOKED = "revoked"


class Memory(Base):
    """A privacy-first memory owned and controlled by a user.

    Database constraints enforce that a memory cannot be active unless explicit
    consent has been granted (`consent_status = 'granted'`) and it has not been
    soft-deleted (`deleted_at IS NULL`). Users can later view, edit (`content`,
    `category`), deactivate (`is_active = False`), soft-delete (`deleted_at`),
    or permanently delete their memories.
    """

    __tablename__ = "memories"
    __table_args__ = (
        CheckConstraint(
            "NOT is_active OR consent_status = 'granted'",
            name="active_requires_consent",
        ),
        CheckConstraint(
            "deleted_at IS NULL OR NOT is_active",
            name="deleted_not_active",
        ),
        Index(
            "ix_memories_user_id_active_consent",
            "user_id",
            "is_active",
            "consent_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[MemoryCategory] = mapped_column(
        SAEnum(
            MemoryCategory,
            name="memory_category",
            native_enum=False,
            create_constraint=True,
            length=50,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        index=True,
    )
    consent_status: Mapped[MemoryConsentStatus] = mapped_column(
        SAEnum(
            MemoryConsentStatus,
            name="memory_consent_status",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        default=MemoryConsentStatus.PENDING,
        server_default=text("'pending'"),
        index=True,
    )
    consented_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        index=True,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped[User] = relationship(back_populates="memories")
    source_message: Mapped[Message | None] = relationship()
