"""Pydantic schemas for User records."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_optional_email(value: str | None) -> str | None:
    """Apply lightweight email format validation without extra dependencies."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if "@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@"):
        raise ValueError("Invalid email address format.")
    local, _, domain = cleaned.partition("@")
    if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise ValueError("Invalid email address format.")
    return cleaned.lower()


def _strip_optional_text(value: str | None) -> str | None:
    """Trim whitespace and normalize empty strings to None."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class UserCreate(BaseModel):
    """Input schema for creating a user record."""

    firebase_uid: str | None = Field(default=None, min_length=1, max_length=128)
    email: str | None = Field(default=None, max_length=320)
    display_name: str | None = Field(default=None, max_length=100)
    memory_enabled: bool = False

    _normalize_firebase_uid = field_validator("firebase_uid", mode="before")(
        _strip_optional_text
    )
    _normalize_display_name = field_validator("display_name", mode="before")(
        _strip_optional_text
    )
    _validate_email = field_validator("email", mode="before")(_validate_optional_email)


class UserUpdate(BaseModel):
    """Input schema for updating mutable user fields."""

    email: str | None = Field(default=None, max_length=320)
    display_name: str | None = Field(default=None, max_length=100)
    memory_enabled: bool | None = None
    is_active: bool | None = None

    _normalize_display_name = field_validator("display_name", mode="before")(
        _strip_optional_text
    )
    _validate_email = field_validator("email", mode="before")(_validate_optional_email)


class UserResponse(BaseModel):
    """Output schema for a user record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    firebase_uid: str | None
    email: str | None
    display_name: str | None
    memory_enabled: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime
