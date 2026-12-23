"""Official Google Identity Services ID token verification helper.

Verifies Google ID tokens strictly on the backend using `google-auth`
(`google.oauth2.id_token.verify_oauth2_token`) with the configured Web Client ID
audience. Never requires or uses a Google Client Secret.
"""

from dataclasses import dataclass

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

_VALID_GOOGLE_ISSUERS = frozenset(
    {
        "https://accounts.google.com",
        "accounts.google.com",
    }
)


class GoogleAuthNotConfiguredError(RuntimeError):
    """Raised when GOOGLE_CLIENT_ID is not configured on the backend."""


class InvalidGoogleTokenError(ValueError):
    """Raised when a Google ID token is malformed, expired, wrong audience, or untrusted."""


@dataclass(frozen=True)
class VerifiedGoogleIdentity:
    """Verified account attributes extracted from a Google ID token."""

    sub: str
    email: str | None
    email_verified: bool
    display_name: str | None


def verify_google_id_token(
    raw_token: str,
    *,
    client_id: str,
    request_adapter: object | None = None,
) -> VerifiedGoogleIdentity:
    """Verify a Google ID token and return its stable `sub` identity.

    Uses Google's official `verify_oauth2_token` check (signature, expiry, and
    audience) plus an explicit issuer check and email verification check.
    """
    audience = client_id.strip()
    if not audience:
        raise GoogleAuthNotConfiguredError(
            "Google Sign-In is not configured on the server."
        )

    cleaned = raw_token.strip()
    if not cleaned:
        raise InvalidGoogleTokenError("Missing Google ID token.")

    adapter = request_adapter if request_adapter is not None else google_requests.Request()
    try:
        claims = id_token.verify_oauth2_token(cleaned, adapter, audience)
    except ValueError as exc:
        raise InvalidGoogleTokenError("Invalid or expired Google Sign-In token.") from exc
    except Exception as exc:
        raise InvalidGoogleTokenError("Could not verify Google Sign-In token.") from exc

    if not isinstance(claims, dict):
        raise InvalidGoogleTokenError("Invalid Google Sign-In token payload.")

    issuer = claims.get("iss")
    if issuer not in _VALID_GOOGLE_ISSUERS:
        raise InvalidGoogleTokenError("Untrusted Google Sign-In token issuer.")

    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise InvalidGoogleTokenError("Google Sign-In token is missing account identifier.")

    raw_email = claims.get("email")
    email = (
        raw_email.strip().lower()
        if isinstance(raw_email, str) and raw_email.strip()
        else None
    )
    email_verified = bool(claims.get("email_verified", False))

    if email is not None and not email_verified:
        raise InvalidGoogleTokenError("Google account email is not verified.")

    raw_name = claims.get("name")
    display_name = (
        raw_name.strip()[:100]
        if isinstance(raw_name, str) and raw_name.strip()
        else None
    )

    return VerifiedGoogleIdentity(
        sub=sub.strip(),
        email=email,
        email_verified=email_verified,
        display_name=display_name,
    )
