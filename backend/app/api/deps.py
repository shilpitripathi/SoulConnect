"""Shared FastAPI dependencies (database session, auth interface, local dev user)."""

from collections.abc import Generator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.ai import AIConfigurationError, AIProvider, get_ai_provider
from app.core.auth import (
    AuthNotConfiguredError,
    InvalidAuthTokenError,
    verify_firebase_token,
)
from app.core.config import get_settings
from app.db.session import get_session_local
from app.knowledge import KnowledgeRetriever, get_default_retriever
from app.models.auth_session import AuthSession
from app.models.user import User
from app.schemas.user import UserCreate
from app.services.auth_service import InvalidAuthSessionError, resolve_auth_session
from app.services.exceptions import ConflictError
from app.services.user_service import (
    create_user,
    get_user_by_email,
    get_user_by_firebase_uid,
)

bearer_scheme = HTTPBearer(auto_error=False)

# Strictly for local development before Firebase Auth is implemented.
DEV_USER_EMAIL = "dev-local@soulconnect.local"
DEV_USER_DISPLAY_NAME = "Local Dev User"
ALLOWED_DEV_ENVS = frozenset({"development", "local", "test"})


def get_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy database session and close it after the request."""
    session_local = get_session_local()
    db = session_local()
    try:
        yield db
    finally:
        db.close()


def get_ai_provider_dep() -> AIProvider:
    """Provide the active AIProvider (easy to override in tests or future swaps)."""
    try:
        return get_ai_provider()
    except AIConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI provider is not properly configured on the server.",
        ) from exc


def get_knowledge_retriever_dep() -> KnowledgeRetriever:
    """Provide the Wisdom Knowledge Engine retriever (swappable in tests/future RAG)."""
    return get_default_retriever()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated user from a verified Firebase Bearer token.

    This dependency enforces real bearer authentication and fails closed:
    - Missing bearer token -> 401 Unauthorized.
    - Firebase Auth not yet configured -> 501 Not Implemented.
    - Invalid/expired token -> 401 Unauthorized.
    - Verified token with no matching local user -> 401 Unauthorized.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        identity = verify_firebase_token(credentials.credentials)
    except AuthNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=str(exc),
        ) from exc
    except InvalidAuthTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = get_user_by_firebase_uid(db, identity.firebase_uid)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


def get_auth_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthSession:
    """Validate an `Authorization: Bearer <token>` email/password session.

    Always fails closed with 401 when missing, malformed, revoked, expired,
    or attached to an inactive user.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return resolve_auth_session(db, credentials.credentials)
    except InvalidAuthSessionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_authenticated_user(
    auth_session: AuthSession = Depends(get_auth_session),
) -> User:
    """Resolve the authenticated User from a validated AuthSession."""
    return auth_session.user


def get_dev_user(db: Session = Depends(get_db)) -> User:
    """Return a temporary local development user (NEVER enabled in production).

    Kept strictly for local development on non-migrated endpoints (memories)
    until they switch to authenticated access.
    """
    settings = get_settings()
    if settings.app_env.lower() not in ALLOWED_DEV_ENVS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Temporary development user access is disabled outside local development.",
        )

    user = get_user_by_email(db, DEV_USER_EMAIL)
    if user is not None:
        return user

    try:
        return create_user(
            db,
            UserCreate(
                email=DEV_USER_EMAIL,
                display_name=DEV_USER_DISPLAY_NAME,
                memory_enabled=False,
            ),
        )
    except ConflictError:
        # Handle concurrent first-request creation cleanly.
        existing = get_user_by_email(db, DEV_USER_EMAIL)
        if existing is not None:
            return existing
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to resolve temporary development user.",
        )
