"""Pydantic schemas for Conversation records."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.message import MessageResponse


def _normalize_title(value: str | None) -> str | None:
    """Trim whitespace and normalize blank titles to None."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class ConversationCreate(BaseModel):
    """Input schema for creating a conversation."""

    title: str | None = Field(default=None, max_length=200)

    _clean_title = field_validator("title", mode="before")(_normalize_title)


class ConversationUpdate(BaseModel):
    """Input schema for updating a conversation."""

    title: str | None = Field(default=None, max_length=200)

    _clean_title = field_validator("title", mode="before")(_normalize_title)


class ConversationResponse(BaseModel):
    """Output schema for a conversation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(ConversationResponse):
    """Output schema for a conversation together with paginated messages."""

    messages: list[MessageResponse]
    total_messages: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    has_more: bool
