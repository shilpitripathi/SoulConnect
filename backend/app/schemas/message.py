"""Pydantic schemas for Message records."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.message import MessageRole


class MessageCreate(BaseModel):
    """Input schema for saving a message in a conversation."""

    role: MessageRole
    content: str = Field(min_length=1, max_length=10000)

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank-only messages."""
        if not isinstance(value, str):
            raise ValueError("Message content must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message content must not be empty or whitespace only.")
        return cleaned


class MessageResponse(BaseModel):
    """Output schema for a message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: MessageRole
    content: str
    created_at: datetime


class ChatMessageSendRequest(BaseModel):
    """Input schema for sending a user message in a conversation."""

    content: str = Field(min_length=1, max_length=10000)

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank-only messages."""
        if not isinstance(value, str):
            raise ValueError("Message content must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message content must not be empty or whitespace only.")
        return cleaned


class ChatTurnResponse(BaseModel):
    """Output schema returned after sending a message and generating a reply."""

    conversation_id: uuid.UUID
    user_message: MessageResponse
    assistant_message: MessageResponse
    ai_provider: str
    is_mock_response: bool
