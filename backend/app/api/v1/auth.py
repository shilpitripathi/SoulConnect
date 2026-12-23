"""Version 1 email/password authentication endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_auth_session, get_db
from app.core.config import get_settings
from app.core.google_auth import (
    GoogleAuthNotConfiguredError,
    InvalidGoogleTokenError,
    verify_google_id_token,
)
from app.models.auth_session import AuthSession
from app.schemas.auth import (
    AuthSessionResponse,
    AuthUserResponse,
    GoogleAuthRequest,
    LoginRequest,
    RegisterRequest,
)
from app.services import auth_service
from app.services.auth_service import InvalidCredentialsError
from app.services.exceptions import ConflictError

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new account",
)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Register a user with Argon2id password hashing and start a session."""
    settings = get_settings()
    try:
        user, session_row, raw_token = auth_service.register_user_and_create_session(
            db,
            payload,
            ttl_days=settings.auth_session_ttl_days,
        )
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    response.headers["Cache-Control"] = "no-store"
    return AuthSessionResponse(
        access_token=raw_token,
        expires_at=session_row.expires_at,
        user=AuthUserResponse.model_validate(user),
    )


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    summary="Log in with email and password",
)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Authenticate an existing user and issue an opaque bearer session token."""
    settings = get_settings()
    try:
        user, session_row, raw_token = auth_service.login_user_and_create_session(
            db,
            payload,
            ttl_days=settings.auth_session_ttl_days,
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    response.headers["Cache-Control"] = "no-store"
    return AuthSessionResponse(
        access_token=raw_token,
        expires_at=session_row.expires_at,
        user=AuthUserResponse.model_validate(user),
    )


@router.post(
    "/google",
    response_model=AuthSessionResponse,
    summary="Sign in or register using a Google ID token",
)
def google_sign_in(
    payload: GoogleAuthRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Verify a Google Identity Services ID token and issue a SoulConnect session."""
    settings = get_settings()
    try:
        identity = verify_google_id_token(
            payload.credential,
            client_id=settings.google_client_id,
        )
    except GoogleAuthNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except InvalidGoogleTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    try:
        user, session_row, raw_token = (
            auth_service.authenticate_google_user_and_create_session(
                db,
                identity,
                ttl_days=settings.auth_session_ttl_days,
            )
        )
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    response.headers["Cache-Control"] = "no-store"
    return AuthSessionResponse(
        access_token=raw_token,
        expires_at=session_row.expires_at,
        user=AuthUserResponse.model_validate(user),
    )


@router.get(
    "/me",
    response_model=AuthUserResponse,
    summary="Get the authenticated user profile",
)
def get_me(
    response: Response,
    auth_session: AuthSession = Depends(get_auth_session),
) -> AuthUserResponse:
    """Return safe profile details for the currently authenticated user."""
    response.headers["Cache-Control"] = "no-store"
    return AuthUserResponse.model_validate(auth_session.user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Log out and revoke the current session",
)
def logout(
    auth_session: AuthSession = Depends(get_auth_session),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke the active bearer session token server-side."""
    auth_service.revoke_auth_session(db, auth_session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
