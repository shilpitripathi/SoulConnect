"""Tests for Google Identity Services ID token verification and /api/v1/auth/google.

No real Google credentials, network calls, or PostgreSQL instance required.
"""

import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.google_auth import (
    GoogleAuthNotConfiguredError,
    InvalidGoogleTokenError,
    verify_google_id_token,
)
from app.db.base import Base
from app.main import create_app
from app.models import AuthSession, User
from app.services import auth_service, conversation_service
from app.services.exceptions import NotFoundError


class _InMemoryGoogleStore:
    """Minimal in-memory fake DB supporting User (email/google_sub) and AuthSession."""

    def __init__(self) -> None:
        self.users_by_id: dict[uuid.UUID, User] = {}
        self.users_by_email: dict[str, User] = {}
        self.users_by_google_sub: dict[str, User] = {}
        self.sessions: dict[str, AuthSession] = {}
        self.conversations: dict[uuid.UUID, SimpleNamespace] = {}

    def add(self, obj: object) -> None:
        now = datetime.now(timezone.utc)
        if isinstance(obj, User):
            if obj.id is None:
                obj.id = uuid.uuid4()
            if obj.created_at is None:
                obj.created_at = now
            self.users_by_id[obj.id] = obj
            if obj.email:
                self.users_by_email[obj.email] = obj
            if obj.google_sub:
                self.users_by_google_sub[obj.google_sub] = obj
        elif isinstance(obj, AuthSession):
            if obj.id is None:
                obj.id = uuid.uuid4()
            obj.user = self.users_by_id[obj.user_id]
            self.sessions[obj.token_hash] = obj

    def flush(self) -> None:
        # Mirror newly assigned google_sub values into lookup index.
        for user in self.users_by_id.values():
            if user.google_sub:
                self.users_by_google_sub[user.google_sub] = user

    def commit(self) -> None:
        self.flush()

    def rollback(self) -> None:
        pass

    def refresh(self, _obj: object) -> None:
        pass

    def execute(self, stmt):
        compiled = stmt.compile()
        token_hash = next(iter(compiled.params.values()), None)
        found = self.sessions.get(token_hash) if isinstance(token_hash, str) else None
        return SimpleNamespace(scalar_one_or_none=lambda: found)


def _wire_store(monkeypatch: pytest.MonkeyPatch, store: _InMemoryGoogleStore) -> None:
    monkeypatch.setattr(
        auth_service,
        "get_user_by_email",
        lambda _db, email: store.users_by_email.get(email.strip().lower()),
    )
    monkeypatch.setattr(
        auth_service,
        "get_user_by_google_sub",
        lambda _db, sub: store.users_by_google_sub.get(sub),
    )

    def _create_conv(_db, user_id: uuid.UUID, payload):
        now = datetime.now(timezone.utc)
        conv = SimpleNamespace(
            id=uuid.uuid4(),
            user_id=user_id,
            title=payload.title,
            created_at=now,
            updated_at=now,
        )
        store.conversations[conv.id] = conv
        return conv

    def _get_conv(_db, user_id: uuid.UUID, conv_id: uuid.UUID):
        conv = store.conversations.get(conv_id)
        if conv is None or conv.user_id != user_id:
            raise NotFoundError("Conversation not found.")
        return conv

    monkeypatch.setattr(conversation_service, "create_conversation", _create_conv)
    monkeypatch.setattr(conversation_service, "get_conversation_for_user", _get_conv)
    monkeypatch.setattr(
        conversation_service,
        "list_conversations_for_user",
        lambda _db, uid, limit=20, offset=0: (
            [c for c in store.conversations.values() if c.user_id == uid],
            len([c for c in store.conversations.values() if c.user_id == uid]),
        ),
    )


def _make_client(store: _InMemoryGoogleStore) -> TestClient:
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_db] = lambda: (yield store)
    return TestClient(app)


def test_google_sub_column_and_migration_are_additive() -> None:
    """User model includes nullable unique google_sub and migration chains cleanly."""
    col = Base.metadata.tables["users"].c["google_sub"]
    assert col.nullable is True

    migration = (
        Path(__file__).resolve().parent.parent
        / "alembic"
        / "versions"
        / "d3b7f40e8a12_add_google_sub_to_users.py"
    )
    text = migration.read_text(encoding="utf-8")
    assert 'down_revision: Union[str, Sequence[str], None] = "c7e2a91b4f08"' in text
    assert '"google_sub"' in text
    assert "nullable=True" in text


def test_verify_google_id_token_valid_and_failure_cases() -> None:
    """Unit tests covering valid claims, missing config, issuer, sub, and email_verified."""
    with pytest.raises(GoogleAuthNotConfiguredError):
        verify_google_id_token("token", client_id="", request_adapter=object())

    with pytest.raises(InvalidGoogleTokenError):
        verify_google_id_token("   ", client_id="client-id", request_adapter=object())

    valid_claims = {
        "iss": "https://accounts.google.com",
        "sub": "109876543210987654321",
        "email": "Maya@Example.com",
        "email_verified": True,
        "name": "Maya Rao",
    }
    with patch(
        "app.core.google_auth.id_token.verify_oauth2_token",
        return_value=valid_claims,
    ) as mock_verify:
        identity = verify_google_id_token(
            "valid-jwt",
            client_id="my-web-client-id.apps.googleusercontent.com",
            request_adapter=object(),
        )
        assert identity.sub == "109876543210987654321"
        assert identity.email == "maya@example.com"
        assert identity.email_verified is True
        assert identity.display_name == "Maya Rao"
        assert mock_verify.call_args.args[2] == "my-web-client-id.apps.googleusercontent.com"

    # Bad signature / audience / expiry
    with patch(
        "app.core.google_auth.id_token.verify_oauth2_token",
        side_effect=ValueError("Token expired"),
    ):
        with pytest.raises(InvalidGoogleTokenError):
            verify_google_id_token("expired-jwt", client_id="cid", request_adapter=object())

    # Untrusted issuer
    with patch(
        "app.core.google_auth.id_token.verify_oauth2_token",
        return_value={**valid_claims, "iss": "https://evil.example.com"},
    ):
        with pytest.raises(InvalidGoogleTokenError):
            verify_google_id_token("bad-iss", client_id="cid", request_adapter=object())

    # Missing sub
    with patch(
        "app.core.google_auth.id_token.verify_oauth2_token",
        return_value={**valid_claims, "sub": ""},
    ):
        with pytest.raises(InvalidGoogleTokenError):
            verify_google_id_token("no-sub", client_id="cid", request_adapter=object())

    # Unverified email
    with patch(
        "app.core.google_auth.id_token.verify_oauth2_token",
        return_value={**valid_claims, "email_verified": False},
    ):
        with pytest.raises(InvalidGoogleTokenError):
            verify_google_id_token("unverified", client_id="cid", request_adapter=object())


def test_google_endpoint_creates_reuses_and_links_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/auth/google creates user, matches by sub across email change, and links safely."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-web-client.apps.googleusercontent.com")
    get_settings.cache_clear()
    store = _InMemoryGoogleStore()
    _wire_store(monkeypatch, store)

    try:
        with _make_client(store) as client:
            # 1. First Google sign-in -> creates user and returns SoulConnect Bearer token
            claims_v1 = {
                "iss": "https://accounts.google.com",
                "sub": "google-sub-111",
                "email": "priya@example.com",
                "email_verified": True,
                "name": "Priya",
            }
            with patch(
                "app.core.google_auth.id_token.verify_oauth2_token",
                return_value=claims_v1,
            ):
                res1 = client.post(
                    "/api/v1/auth/google",
                    json={"credential": "fake-google-id-token-1"},
                )
            assert res1.status_code == 200
            assert res1.headers["cache-control"] == "no-store"
            data1 = res1.json()
            assert data1["token_type"] == "bearer"
            assert data1["user"]["email"] == "priya@example.com"
            assert data1["user"]["display_name"] == "Priya"
            assert "password_hash" not in data1["user"]
            user_id_1 = data1["user"]["id"]
            token1 = data1["access_token"]

            # Issued token accesses protected conversations endpoint
            conv = client.post(
                "/api/v1/conversations",
                json={"title": "First Google chat"},
                headers={"Authorization": f"Bearer {token1}"},
            )
            assert conv.status_code == 201

            # 2. Same google_sub with updated email -> resolves to SAME user & keeps conversations!
            claims_v2 = {**claims_v1, "email": "priya.new@example.com"}
            with patch(
                "app.core.google_auth.id_token.verify_oauth2_token",
                return_value=claims_v2,
            ):
                res2 = client.post(
                    "/api/v1/auth/google",
                    json={"credential": "fake-google-id-token-2"},
                )
            assert res2.status_code == 200
            assert res2.json()["user"]["id"] == user_id_1
            token2 = res2.json()["access_token"]
            assert (
                client.get(
                    "/api/v1/conversations",
                    headers={"Authorization": f"Bearer {token2}"},
                ).json()["total"]
                == 1
            )

            # 3. Existing email/password user -> links google_sub WITHOUT overwriting password_hash!
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "existing@example.com",
                    "password": "StrongPassword1!",
                    "display_name": "Existing User",
                },
            )
            assert reg.status_code == 201
            existing_id = reg.json()["user"]["id"]
            existing_pw_hash = store.users_by_email["existing@example.com"].password_hash

            link_claims = {
                "iss": "accounts.google.com",
                "sub": "google-sub-222",
                "email": "existing@example.com",
                "email_verified": True,
                "name": "Different Name",
            }
            with patch(
                "app.core.google_auth.id_token.verify_oauth2_token",
                return_value=link_claims,
            ):
                linked = client.post(
                    "/api/v1/auth/google",
                    json={"credential": "fake-google-id-token-3"},
                )
            assert linked.status_code == 200
            assert linked.json()["user"]["id"] == existing_id
            assert linked.json()["user"]["display_name"] == "Existing User"
            assert (
                store.users_by_email["existing@example.com"].password_hash
                == existing_pw_hash
            )

            # Existing email/password login still works identically
            pw_login = client.post(
                "/api/v1/auth/login",
                json={"email": "existing@example.com", "password": "StrongPassword1!"},
            )
            assert pw_login.status_code == 200

            # 4. Different google_sub attempting same already-linked email -> 409 Conflict
            conflict_claims = {**link_claims, "sub": "google-sub-999"}
            with patch(
                "app.core.google_auth.id_token.verify_oauth2_token",
                return_value=conflict_claims,
            ):
                conflict = client.post(
                    "/api/v1/auth/google",
                    json={"credential": "fake-google-id-token-4"},
                )
            assert conflict.status_code == 409
    finally:
        get_settings.cache_clear()


def test_google_endpoint_rejects_missing_unconfigured_invalid_and_inactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Endpoint fails cleanly with 422, 503, and 401 on invalid/inactive scenarios."""
    store = _InMemoryGoogleStore()
    _wire_store(monkeypatch, store)

    # Unconfigured GOOGLE_CLIENT_ID -> 503
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "")
    get_settings.cache_clear()
    try:
        with _make_client(store) as client:
            assert (
                client.post("/api/v1/auth/google", json={"credential": "   "}).status_code
                == 422
            )
            assert (
                client.post("/api/v1/auth/google", json={"credential": "tok"}).status_code
                == 503
            )
    finally:
        get_settings.cache_clear()

    # Configured client ID -> invalid token (401) and inactive account (401)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id")
    get_settings.cache_clear()
    try:
        with _make_client(store) as client:
            with patch(
                "app.core.google_auth.id_token.verify_oauth2_token",
                side_effect=ValueError("bad audience"),
            ):
                bad = client.post(
                    "/api/v1/auth/google", json={"credential": "wrong-aud"}
                )
            assert bad.status_code == 401

            inactive = User(
                id=uuid.uuid4(),
                google_sub="google-sub-inactive",
                email="inactive@example.com",
                display_name="Inactive",
                is_active=False,
                memory_enabled=False,
            )
            store.add(inactive)
            with patch(
                "app.core.google_auth.id_token.verify_oauth2_token",
                return_value={
                    "iss": "https://accounts.google.com",
                    "sub": "google-sub-inactive",
                    "email": "inactive@example.com",
                    "email_verified": True,
                },
            ):
                res_inactive = client.post(
                    "/api/v1/auth/google", json={"credential": "inactive-tok"}
                )
            assert res_inactive.status_code == 401
    finally:
        get_settings.cache_clear()
