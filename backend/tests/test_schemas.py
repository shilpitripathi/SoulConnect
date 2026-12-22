"""Unit tests for Pydantic schemas and validation rules."""

import uuid

import pytest
from pydantic import ValidationError

from app.models.memory import MemoryCategory, MemoryConsentStatus
from app.models.message import MessageRole
from app.schemas import (
    ConversationCreate,
    MemoryCreate,
    MemoryUpdate,
    MessageCreate,
    PaginationParams,
    UserCreate,
    UserUpdate,
)


def test_user_schema_normalizes_and_validates_email() -> None:
    """UserCreate/UserUpdate should strip whitespace, lowercase email, and reject bad email."""
    user = UserCreate(
        firebase_uid="  uid-123  ",
        email="  Alex@Example.COM ",
        display_name="  Alex  ",
    )
    assert user.firebase_uid == "uid-123"
    assert user.email == "alex@example.com"
    assert user.display_name == "Alex"
    assert user.memory_enabled is False

    for bad_email in ["not-an-email", "@example.com", "alex@", "alex@localhost"]:
        with pytest.raises(ValidationError):
            UserCreate(email=bad_email)

    update = UserUpdate(display_name="   ")
    assert update.display_name is None


def test_conversation_title_normalization() -> None:
    """Blank conversation titles should normalize to None."""
    conv = ConversationCreate(title="   ")
    assert conv.title is None

    conv2 = ConversationCreate(title="  Morning reflection  ")
    assert conv2.title == "Morning reflection"


def test_message_schema_rejects_blank_content() -> None:
    """MessageCreate must reject empty or whitespace-only messages."""
    msg = MessageCreate(role=MessageRole.USER, content="  Hello there  ")
    assert msg.content == "Hello there"

    with pytest.raises(ValidationError):
        MessageCreate(role=MessageRole.USER, content="   ")


def test_memory_create_enforces_consent_before_activation() -> None:
    """MemoryCreate defaults to pending/inactive and blocks unconsented activation."""
    pending = MemoryCreate(
        content="  Enjoys journaling at night  ",
        category=MemoryCategory.PREFERENCE,
    )
    assert pending.content == "Enjoys journaling at night"
    assert pending.consent_status == MemoryConsentStatus.PENDING
    assert pending.is_active is False

    for bad_status in (
        MemoryConsentStatus.PENDING,
        MemoryConsentStatus.REJECTED,
        MemoryConsentStatus.REVOKED,
    ):
        with pytest.raises(ValidationError):
            MemoryCreate(
                content="Should fail",
                category=MemoryCategory.GOAL,
                consent_status=bad_status,
                is_active=True,
            )

    granted = MemoryCreate(
        content="Preparing for a marathon",
        category=MemoryCategory.GOAL,
        consent_status=MemoryConsentStatus.GRANTED,
        is_active=True,
        source_message_id=uuid.uuid4(),
    )
    assert granted.is_active is True


def test_memory_update_rejects_blank_content_and_contradictory_flags() -> None:
    """MemoryUpdate must reject blank content and active+non-granted combinations."""
    with pytest.raises(ValidationError):
        MemoryUpdate(content="   ")

    for bad_status in (
        MemoryConsentStatus.PENDING,
        MemoryConsentStatus.REJECTED,
        MemoryConsentStatus.REVOKED,
    ):
        with pytest.raises(ValidationError):
            MemoryUpdate(consent_status=bad_status, is_active=True)


def test_pagination_bounds() -> None:
    """PaginationParams must enforce limit in [1, 100] and offset >= 0."""
    params = PaginationParams()
    assert params.limit == 20
    assert params.offset == 0

    with pytest.raises(ValidationError):
        PaginationParams(limit=0)
    with pytest.raises(ValidationError):
        PaginationParams(limit=101)
    with pytest.raises(ValidationError):
        PaginationParams(offset=-1)
