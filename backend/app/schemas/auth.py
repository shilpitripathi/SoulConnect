"""Pydantic schemas for email/password authentication endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _normalize_required_email(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Email must be a string.")
    cleaned = value.strip().lower()
    if not cleaned or "@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@"):
        raise ValueError("Please enter a valid email address.")
    local, _, domain = cleaned.partition("@")
    if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise ValueError("Please enter a valid email address.")
    return cleaned


def _normalize_optional_name(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Display name must be a string.")
    cleaned = value.strip()
    return cleaned or None


class RegisterRequest(BaseModel):
    """Input schema for creating an email/password account."""

    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=100)

    _validate_email = field_validator("email", mode="before")(_normalize_required_email)
    _clean_name = field_validator("display_name", mode="before")(_normalize_optional_name)


class LoginRequest(BaseModel):
    """Input schema for authenticating with email and password."""

    email: str = Field(max_length=320)
    password: str = Field(min_length=1, max_length=128)

    _validate_email = field_validator("email", mode="before")(_normalize_required_email)


class GoogleAuthRequest(BaseModel):
    """Input schema containing the Google Identity Services ID token."""

    credential: str = Field(min_length=1, max_length=8192)

    @field_validator("credential", mode="before")
    @classmethod
    def strip_credential(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Google ID token is required.")
        return value.strip()


class AuthUserResponse(BaseModel):
    """Safe public representation of the authenticated user (never includes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str | None
    display_name: str | None
    created_at: datetime


class AuthSessionResponse(BaseModel):
    """Issued on successful login or registration."""

    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: AuthUserResponse
