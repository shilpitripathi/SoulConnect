"""Authentication interface reserved for future Firebase Admin integration.

This module intentionally does NOT perform fake authentication or accept
unverified tokens. Firebase ID token verification will be plugged in here in
the Firebase Authentication milestone using `FIREBASE_PROJECT_ID` and
`FIREBASE_CREDENTIALS_PATH` from `app.core.config.Settings`.
"""

from dataclasses import dataclass
from typing import Protocol


class AuthNotConfiguredError(RuntimeError):
    """Raised when authentication is invoked before Firebase Auth is implemented."""


class InvalidAuthTokenError(ValueError):
    """Raised when a bearer token is invalid, expired, or malformed."""


@dataclass(frozen=True)
class AuthenticatedIdentity:
    """Verified identity extracted from a Firebase ID token."""

    firebase_uid: str
    email: str | None = None
    display_name: str | None = None


class TokenVerifier(Protocol):
    """Interface for verifying external bearer ID tokens."""

    def verify_id_token(self, token: str) -> AuthenticatedIdentity:
        """Verify a raw ID token and return the authenticated identity."""
        ...


def verify_firebase_token(token: str) -> AuthenticatedIdentity:
    """Placeholder Firebase ID token verifier (not yet implemented).

    Always raises `AuthNotConfiguredError` until the Firebase Auth milestone
    is implemented—never trusts or mocks tokens.
    """
    _ = token
    raise AuthNotConfiguredError(
        "Firebase authentication is not configured yet. "
        "Personal-data endpoints remain disabled until token verification is enabled."
    )
