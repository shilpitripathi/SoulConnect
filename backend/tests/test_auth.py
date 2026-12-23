"""Comprehensive unit and API tests for email/password Argon2id authentication.

Uses an in-memory fake DB session so every test executes reliably even when
PostgreSQL is not reachable inside the test sandbox.
"""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_ai_provider_dep, get_db
from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.db.base import Base
from app.main import create_app
from app.models import AuthSession, User
from app.services import auth_service, chat_service, conversation_service
from app.services.auth_service import hash_session_token
from app.services.exceptions import NotFoundError


class _InMemoryAuthStore:
    """Minimal in-memory fake replacing SQLAlchemy Session for auth/conversation tests."""

    def __init__(self) -> None:
        self.users_by_id: dict[uuid.UUID, User] = {}
        self.users_by_email: dict[str, User] = {}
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
        elif isinstance(obj, AuthSession):
            if obj.id is None:
                obj.id = uuid.uuid4()
            obj.user = self.users_by_id[obj.user_id]
            self.sessions[obj.token_hash] = obj

    def flush(self) -> None:
        pass

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass

    def refresh(self, _obj: object) -> None:
        pass

    def get(self, model: type, pk: uuid.UUID):
        if model is User:
            return self.users_by_id.get(pk)
        return None

    def execute(self, stmt):
        compiled = stmt.compile()
        token_hash = next(iter(compiled.params.values()), None)
        found = self.sessions.get(token_hash) if isinstance(token_hash, str) else None
        return SimpleNamespace(scalar_one_or_none=lambda: found)


def _wire_in_memory(monkeypatch: pytest.MonkeyPatch, store: _InMemoryAuthStore) -> None:
    def _get_by_email(_db, email: str):
        return store.users_by_email.get(email.strip().lower())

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

    def _get_conv(_db, user_id: uuid.UUID, conversation_id: uuid.UUID):
        conv = store.conversations.get(conversation_id)
        if conv is None or conv.user_id != user_id:
            raise NotFoundError("Conversation not found.")
        return conv

    def _list_convs(_db, user_id: uuid.UUID, *, limit=20, offset=0):
        owned = [c for c in store.conversations.values() if c.user_id == user_id]
        return owned[offset : offset + limit], len(owned)

    def _delete_conv(_db, user_id: uuid.UUID, conversation_id: uuid.UUID):
        conv = _get_conv(_db, user_id, conversation_id)
        del store.conversations[conv.id]

    monkeypatch.setattr(auth_service, "get_user_by_email", _get_by_email)
    monkeypatch.setattr(conversation_service, "create_conversation", _create_conv)
    monkeypatch.setattr(conversation_service, "get_conversation_for_user", _get_conv)
    monkeypatch.setattr(conversation_service, "list_conversations_for_user", _list_convs)
    monkeypatch.setattr(conversation_service, "delete_conversation", _delete_conv)
    monkeypatch.setattr(chat_service, "get_conversation_for_user", _get_conv)


def _make_prod_client(store: _InMemoryAuthStore) -> TestClient:
    get_settings.cache_clear()
    app = create_app()

    def _override_db():
        yield store

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_ai_provider_dep] = lambda: SimpleNamespace(
        generate_reply=lambda _msgs: SimpleNamespace(
            content="Reply", provider="mock", is_mock=True
        )
    )
    return TestClient(app)


def test_argon2id_password_hashing_and_verification() -> None:
    """Passwords use PHC-standard Argon2id with unique salts and constant-time verify."""
    h1 = hash_password("SecurePass123!")
    h2 = hash_password("SecurePass123!")

    assert h1.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert h1 != h2  # distinct random salt per hash
    assert "SecurePass123!" not in h1
    assert verify_password("SecurePass123!", h1) is True
    assert verify_password("WrongPass123!", h1) is False
    assert verify_password("SecurePass123!", "not-a-valid-hash") is False
    assert verify_password("", h1) is False


def test_auth_schema_and_migration_are_additive_and_non_destructive() -> None:
    """Migration adds nullable password_hash and auth_sessions table off initial revision."""
    assert "auth_sessions" in Base.metadata.tables
    assert Base.metadata.tables["users"].c["password_hash"].nullable is True
    assert "guest_sessions" not in Base.metadata.tables

    migration = (
        Path(__file__).resolve().parent.parent
        / "alembic"
        / "versions"
        / "c7e2a91b4f08_add_password_auth.py"
    )
    text = migration.read_text(encoding="utf-8")
    assert 'down_revision: Union[str, Sequence[str], None] = "de900d2037cf"' in text
    assert "nullable=True" in text
    assert '"auth_sessions"' in text
    assert "DELETE FROM" not in text.upper()
    assert "DROP TABLE users" not in text.upper()


def test_register_login_me_logout_flow_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end register -> me -> logout -> login works in APP_ENV=production."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", "https://soul-connect-rho.vercel.app/")
    get_settings.cache_clear()
    store = _InMemoryAuthStore()
    _wire_in_memory(monkeypatch, store)

    try:
        with _make_prod_client(store) as client:
            # Register
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "  Alice@Example.com ",
                    "password": "StrongPassword9!",
                    "display_name": "Alice",
                },
                headers={"Origin": "https://soul-connect-rho.vercel.app"},
            )
            assert reg.status_code == 201
            assert reg.headers["cache-control"] == "no-store"
            assert (
                reg.headers["access-control-allow-origin"]
                == "https://soul-connect-rho.vercel.app"
            )
            reg_data = reg.json()
            token = reg_data["access_token"]
            assert reg_data["token_type"] == "bearer"
            assert reg_data["user"]["email"] == "alice@example.com"
            assert reg_data["user"]["display_name"] == "Alice"
            assert "password_hash" not in reg_data["user"]

            # Raw token never stored in DB; password stored as Argon2id
            assert token not in store.sessions
            assert hash_session_token(token) in store.sessions
            stored_user = store.users_by_email["alice@example.com"]
            assert stored_user.password_hash is not None
            assert stored_user.password_hash.startswith("$argon2id$")

            # Duplicate email -> 409
            dup = client.post(
                "/api/v1/auth/register",
                json={"email": "alice@example.com", "password": "AnotherPassword9!"},
            )
            assert dup.status_code == 409

            # Short password -> 422
            weak = client.post(
                "/api/v1/auth/register",
                json={"email": "bob@example.com", "password": "short"},
            )
            assert weak.status_code == 422

            # /auth/me with valid bearer token
            me = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert me.status_code == 200
            assert me.json()["email"] == "alice@example.com"

            # Wrong password / unknown email -> generic 401
            bad_pw = client.post(
                "/api/v1/auth/login",
                json={"email": "alice@example.com", "password": "WrongPassword!"},
            )
            assert bad_pw.status_code == 401
            assert bad_pw.json()["detail"] == "Invalid email or password."

            unknown = client.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "WrongPassword!"},
            )
            assert unknown.status_code == 401
            assert unknown.json()["detail"] == "Invalid email or password."

            # Logout revokes session server-side
            out = client.post(
                "/api/v1/auth/logout",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert out.status_code == 204
            assert (
                client.get(
                    "/api/v1/auth/me",
                    headers={"Authorization": f"Bearer {token}"},
                ).status_code
                == 401
            )
            assert (
                client.get(
                    "/api/v1/conversations",
                    headers={"Authorization": f"Bearer {token}"},
                ).status_code
                == 401
            )

            # Login issues fresh working token
            login_res = client.post(
                "/api/v1/auth/login",
                json={"email": "ALICE@example.com", "password": "StrongPassword9!"},
            )
            assert login_res.status_code == 200
            fresh_token = login_res.json()["access_token"]
            assert fresh_token != token
            assert (
                client.get(
                    "/api/v1/auth/me",
                    headers={"Authorization": f"Bearer {fresh_token}"},
                ).status_code
                == 200
            )
    finally:
        get_settings.cache_clear()


def test_conversation_protection_ownership_isolation_and_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Conversations require valid non-expired auth and stay strictly isolated per user."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", "https://soul-connect-rho.vercel.app/")
    get_settings.cache_clear()
    store = _InMemoryAuthStore()
    _wire_in_memory(monkeypatch, store)

    try:
        with _make_prod_client(store) as client:
            # Unauthenticated -> 401 (never falls back to dev/guest user)
            assert client.get("/api/v1/conversations").status_code == 401
            assert (
                client.post(
                    "/api/v1/conversations",
                    json={"title": "Forged", "user_id": str(uuid.uuid4())},
                ).status_code
                == 401
            )

            # Guest header no longer accepted
            assert (
                client.get(
                    "/api/v1/conversations",
                    headers={"X-Guest-Session": "a" * 43},
                ).status_code
                == 401
            )

            # Register User A and User B
            tok_a = client.post(
                "/api/v1/auth/register",
                json={"email": "a@example.com", "password": "PasswordOne1!"},
            ).json()["access_token"]
            tok_b = client.post(
                "/api/v1/auth/register",
                json={"email": "b@example.com", "password": "PasswordTwo2!"},
            ).json()["access_token"]

            # User A creates a conversation
            created = client.post(
                "/api/v1/conversations",
                json={"title": "Alice private chat"},
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            assert created.status_code == 201
            conv_id = created.json()["id"]

            # User B sees empty list and 404 on direct get/delete
            assert (
                client.get(
                    "/api/v1/conversations",
                    headers={"Authorization": f"Bearer {tok_b}"},
                ).json()["total"]
                == 0
            )
            assert (
                client.get(
                    f"/api/v1/conversations/{conv_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                ).status_code
                == 404
            )
            assert (
                client.delete(
                    f"/api/v1/conversations/{conv_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                ).status_code
                == 404
            )

            # Expired session rejected -> 401
            sess_a = store.sessions[hash_session_token(tok_a)]
            sess_a.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
            assert (
                client.get(
                    "/api/v1/conversations",
                    headers={"Authorization": f"Bearer {tok_a}"},
                ).status_code
                == 401
            )

            # Legacy user without password_hash cannot log in via password endpoint
            legacy = User(
                id=uuid.uuid4(),
                email="legacy@example.com",
                password_hash=None,
                display_name="Legacy",
                is_active=True,
                memory_enabled=False,
            )
            store.add(legacy)
            assert (
                client.post(
                    "/api/v1/auth/login",
                    json={"email": "legacy@example.com", "password": "AnyPassword1!"},
                ).status_code
                == 401
            )

            # Non-guest /memories remains 403 in production
            assert client.get("/api/v1/memories").status_code == 403

            # CORS preflight allows Authorization header
            preflight = client.options(
                "/api/v1/conversations",
                headers={
                    "Origin": "https://soul-connect-rho.vercel.app",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )
            assert preflight.status_code == 200
    finally:
        get_settings.cache_clear()
