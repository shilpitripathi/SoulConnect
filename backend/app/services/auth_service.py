"""Authentication service for email/password registration, login, and sessions."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.google_auth import VerifiedGoogleIdentity
from app.core.security import DUMMY_PASSWORD_HASH, hash_password, verify_password
from app.models.auth_session import AuthSession
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.exceptions import ConflictError
from app.services.user_service import get_user_by_email, get_user_by_google_sub

_TOKEN_BYTES = 32  # 256 bits of CSPRNG entropy
_MIN_TOKEN_LEN = 24
_MAX_TOKEN_LEN = 128
_LAST_USED_UPDATE_INTERVAL = timedelta(minutes=5)


class InvalidCredentialsError(ValueError):
    """Raised on wrong email/password without revealing which field failed."""


class InvalidAuthSessionError(ValueError):
    """Raised when a bearer session token is missing, invalid, revoked, or expired."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def hash_session_token(raw_token: str) -> str:
    """Return the lowercase SHA-256 hex digest of an opaque bearer session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_well_formed_session_token(raw_token: str) -> bool:
    return (
        isinstance(raw_token, str)
        and _MIN_TOKEN_LEN <= len(raw_token) <= _MAX_TOKEN_LEN
        and raw_token.isascii()
        and all(c.isalnum() or c in "-_" for c in raw_token)
    )


def _issue_session(db: Session, user: User, ttl_days: int) -> tuple[AuthSession, str]:
    now = _utc_now()
    raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
    session_row = AuthSession(
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        expires_at=now + timedelta(days=ttl_days),
        last_used_at=now,
    )
    db.add(session_row)
    db.commit()
    db.refresh(session_row)
    return session_row, raw_token


def register_user_and_create_session(
    db: Session,
    payload: RegisterRequest,
    *,
    ttl_days: int = 7,
) -> tuple[User, AuthSession, str]:
    """Create a new User with an Argon2id password hash and issue an AuthSession."""
    existing = get_user_by_email(db, payload.email)
    if existing is not None:
        raise ConflictError("An account with this email already exists.")

    user = User(
        firebase_uid=None,
        email=payload.email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        memory_enabled=False,
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("An account with this email already exists.") from exc

    session_row, raw_token = _issue_session(db, user, ttl_days)
    db.refresh(user)
    return user, session_row, raw_token


def login_user_and_create_session(
    db: Session,
    payload: LoginRequest,
    *,
    ttl_days: int = 7,
) -> tuple[User, AuthSession, str]:
    """Authenticate an existing user via Argon2id and issue a new AuthSession."""
    user = get_user_by_email(db, payload.email)
    if user is None or not user.password_hash:
        # Run a dummy Argon2id check so non-existent emails do not return instantly.
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        raise InvalidCredentialsError("Invalid email or password.")

    if not verify_password(payload.password, user.password_hash):
        raise InvalidCredentialsError("Invalid email or password.")

    if not user.is_active:
        raise InvalidCredentialsError("This account is inactive.")

    session_row, raw_token = _issue_session(db, user, ttl_days)
    return user, session_row, raw_token


def authenticate_google_user_and_create_session(
    db: Session,
    identity: VerifiedGoogleIdentity,
    *,
    ttl_days: int = 7,
) -> tuple[User, AuthSession, str]:
    """Find or create a User by Google `sub` and issue an AuthSession.

    Safe linking rules:
    1. Match by immutable `google_sub` first.
    2. Otherwise, if Google verified the email (`email_verified=True`), link to
       an existing user with that email (without overwriting existing data or
       password_hash) — never hijack an account with an unverified email.
    3. Otherwise create a fresh User record with `memory_enabled=False`.
    """
    user = get_user_by_google_sub(db, identity.sub)

    if user is None and identity.email and identity.email_verified:
        existing_by_email = get_user_by_email(db, identity.email)
        if existing_by_email is not None:
            if (
                existing_by_email.google_sub is not None
                and existing_by_email.google_sub != identity.sub
            ):
                raise ConflictError(
                    "This email is already linked to a different Google account."
                )
            existing_by_email.google_sub = identity.sub
            if not existing_by_email.display_name and identity.display_name:
                existing_by_email.display_name = identity.display_name
            try:
                db.flush()
            except IntegrityError as exc:
                db.rollback()
                raise ConflictError("Could not link Google account.") from exc
            user = existing_by_email

    if user is None:
        user = User(
            firebase_uid=None,
            google_sub=identity.sub,
            email=identity.email,
            password_hash=None,
            display_name=identity.display_name,
            memory_enabled=False,
            is_active=True,
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("An account with these credentials already exists.") from exc

    if not user.is_active:
        raise InvalidCredentialsError("This account is inactive.")

    session_row, raw_token = _issue_session(db, user, ttl_days)
    db.refresh(user)
    return user, session_row, raw_token


def resolve_auth_session(db: Session, raw_token: str) -> AuthSession:
    """Validate an opaque bearer token and return its active AuthSession."""
    cleaned = raw_token.strip()
    if not is_well_formed_session_token(cleaned):
        raise InvalidAuthSessionError("Invalid or expired session.")

    expected_hash = hash_session_token(cleaned)
    stmt = select(AuthSession).where(AuthSession.token_hash == expected_hash)
    session_row = db.execute(stmt).scalar_one_or_none()

    if session_row is None or not hmac.compare_digest(
        session_row.token_hash, expected_hash
    ):
        raise InvalidAuthSessionError("Invalid or expired session.")

    if session_row.revoked_at is not None:
        raise InvalidAuthSessionError("Session has been logged out.")

    now = _utc_now()
    if _as_utc(session_row.expires_at) <= now:
        raise InvalidAuthSessionError("Session has expired.")

    user = session_row.user
    if user is None or not user.is_active:
        raise InvalidAuthSessionError("Account is inactive.")

    if now - _as_utc(session_row.last_used_at) >= _LAST_USED_UPDATE_INTERVAL:
        session_row.last_used_at = now
        db.commit()
        db.refresh(session_row)

    return session_row


def revoke_auth_session(db: Session, session_row: AuthSession) -> None:
    """Immediately revoke an active AuthSession (logout)."""
    if session_row.revoked_at is None:
        session_row.revoked_at = _utc_now()
        db.commit()
