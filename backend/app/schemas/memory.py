"""Pydantic schemas for user-controlled Memory records."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.memory import MemoryCategory, MemoryConsentStatus


def _clean_memory_content(value: str | None) -> str | None:
    """Trim whitespace and reject blank-only memory text."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Memory content must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Memory content must not be empty or whitespace only.")
    return cleaned


class MemoryCreate(BaseModel):
    """Input schema for creating a memory (defaults to pending and inactive)."""

    content: str = Field(min_length=1, max_length=2000)
    category: MemoryCategory
    source_message_id: uuid.UUID | None = None
    consent_status: MemoryConsentStatus = MemoryConsentStatus.PENDING
    is_active: bool = False

    _strip_content = field_validator("content", mode="before")(_clean_memory_content)

    @model_validator(mode="after")
    def enforce_consent_before_activation(self) -> "MemoryCreate":
        """Reject active memories unless explicit consent is granted."""
        if self.is_active and self.consent_status != MemoryConsentStatus.GRANTED:
            raise ValueError(
                "A memory cannot be active unless consent_status is 'granted'."
            )
        return self


class MemoryUpdate(BaseModel):
    """Input schema for editing or updating consent/activation on a memory."""

    content: str | None = Field(default=None, min_length=1, max_length=2000)
    category: MemoryCategory | None = None
    consent_status: MemoryConsentStatus | None = None
    is_active: bool | None = None

    _strip_content = field_validator("content", mode="before")(_clean_memory_content)

    @model_validator(mode="after")
    def validate_consent_and_activation_pair(self) -> "MemoryUpdate":
        """Reject contradictory consent_status and is_active updates."""
        if (
            self.is_active is True
            and self.consent_status is not None
            and self.consent_status != MemoryConsentStatus.GRANTED
        ):
            raise ValueError(
                "A memory cannot be active when consent_status is not 'granted'."
            )
        return self


class MemoryResponse(BaseModel):
    """Output schema for a memory."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    source_message_id: uuid.UUID | None
    content: str
    category: MemoryCategory
    consent_status: MemoryConsentStatus
    consented_at: datetime | None
    is_active: bool
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
