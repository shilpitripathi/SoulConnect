"""Automated tests for the Memory REST API endpoints."""

from collections.abc import Generator
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.main import create_app
from app.models import Memory, MemoryCategory, MemoryConsentStatus, MessageRole
from app.schemas import ConversationCreate, MemoryCreate, MessageCreate, UserCreate
from app.services import (
    conversation_service,
    memory_service,
    message_service,
    user_service,
)


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Provide a transactional SQLAlchemy Session rolled back after each test."""
    if check_database_connection() != "connected":
        pytest.skip("PostgreSQL database is not reachable in this environment.")

    engine = get_engine()
    connection = engine.connect()
    outer_transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")

    try:
        yield session
    finally:
        session.close()
        outer_transaction.rollback()
        connection.close()
        dispose_engine()


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a TestClient sharing the rolled-back database session."""
    get_settings.cache_clear()
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_memory_full_crud_and_consent_lifecycle(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Create -> list/filter -> get -> consent -> edit -> deactivate -> activate -> revoke -> delete."""
    # Create memory with defaults (pending, inactive)
    create_res = api_client.post(
        "/api/v1/memories",
        json={
            "content": "  Enjoys quiet evening walks  ",
            "category": "preference",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    memory_id = created["id"]
    assert created["content"] == "Enjoys quiet evening walks"
    assert created["category"] == "preference"
    assert created["consent_status"] == "pending"
    assert created["consented_at"] is None
    assert created["is_active"] is False
    assert created["deleted_at"] is None

    # Cannot activate before consent is granted -> 409 Conflict
    assert (
        api_client.post(f"/api/v1/memories/{memory_id}/activate").status_code == 409
    )
    assert (
        api_client.patch(
            f"/api/v1/memories/{memory_id}",
            json={"is_active": True},
        ).status_code
        == 409
    )

    # Grant explicit consent and activate
    consent_res = api_client.post(f"/api/v1/memories/{memory_id}/consent")
    assert consent_res.status_code == 200
    consented = consent_res.json()
    assert consented["consent_status"] == "granted"
    assert consented["consented_at"] is not None
    assert consented["is_active"] is True

    # Edit content and category via PATCH
    patch_res = api_client.patch(
        f"/api/v1/memories/{memory_id}",
        json={
            "content": "Prefers morning walks before work",
            "category": "goal",
        },
    )
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["content"] == "Prefers morning walks before work"
    assert patched["category"] == "goal"
    assert patched["is_active"] is True

    # Retrieve single memory
    get_res = api_client.get(f"/api/v1/memories/{memory_id}")
    assert get_res.status_code == 200
    assert get_res.json()["content"] == "Prefers morning walks before work"

    # Deactivate (keeps consent granted)
    deactivate_res = api_client.post(f"/api/v1/memories/{memory_id}/deactivate")
    assert deactivate_res.status_code == 200
    assert deactivate_res.json()["is_active"] is False
    assert deactivate_res.json()["consent_status"] == "granted"

    # Re-activate succeeds because consent is already granted
    reactivate_res = api_client.post(f"/api/v1/memories/{memory_id}/activate")
    assert reactivate_res.status_code == 200
    assert reactivate_res.json()["is_active"] is True

    # Revoke consent immediately deactivates the memory
    revoke_res = api_client.post(f"/api/v1/memories/{memory_id}/revoke")
    assert revoke_res.status_code == 200
    revoked = revoke_res.json()
    assert revoked["consent_status"] == "revoked"
    assert revoked["is_active"] is False

    # Cannot re-activate after revocation -> 409 Conflict
    assert (
        api_client.post(f"/api/v1/memories/{memory_id}/activate").status_code == 409
    )

    # Soft delete (default) hides from GET and list, keeps row in PostgreSQL with deleted_at set
    del_res = api_client.delete(f"/api/v1/memories/{memory_id}")
    assert del_res.status_code == 204
    assert api_client.get(f"/api/v1/memories/{memory_id}").status_code == 404
    assert api_client.get("/api/v1/memories").json()["total"] == 0
    soft_deleted_row = db_session.get(Memory, uuid.UUID(memory_id))
    assert soft_deleted_row is not None
    assert soft_deleted_row.deleted_at is not None
    assert soft_deleted_row.is_active is False

    # Hard delete permanently removes the row
    hard_del_res = api_client.delete(f"/api/v1/memories/{memory_id}?hard_delete=true")
    assert hard_del_res.status_code == 204
    assert db_session.get(Memory, uuid.UUID(memory_id)) is None


def test_memory_list_filters_and_pagination(api_client: TestClient) -> None:
    """List endpoint supports category, consent_status, active_only, and pagination."""
    m1 = api_client.post(
        "/api/v1/memories",
        json={"content": "Goal one", "category": "goal"},
    ).json()
    m2 = api_client.post(
        "/api/v1/memories",
        json={
            "content": "Preference one",
            "category": "preference",
            "consent_status": "granted",
            "is_active": True,
        },
    ).json()
    m3 = api_client.post(
        "/api/v1/memories",
        json={
            "content": "Goal two",
            "category": "goal",
            "consent_status": "granted",
            "is_active": True,
        },
    ).json()

    # Pagination
    page_1 = api_client.get("/api/v1/memories?limit=2&offset=0").json()
    assert page_1["total"] == 3
    assert page_1["limit"] == 2
    assert page_1["offset"] == 0
    assert page_1["has_more"] is True
    assert len(page_1["items"]) == 2

    page_2 = api_client.get("/api/v1/memories?limit=2&offset=2").json()
    assert page_2["total"] == 3
    assert page_2["has_more"] is False
    assert len(page_2["items"]) == 1

    # Category filter
    goals = api_client.get("/api/v1/memories?category=goal").json()
    assert goals["total"] == 2
    assert {item["id"] for item in goals["items"]} == {m1["id"], m3["id"]}

    # Consent status filter
    pending = api_client.get("/api/v1/memories?consent_status=pending").json()
    assert pending["total"] == 1
    assert pending["items"][0]["id"] == m1["id"]

    # active_only filter
    active = api_client.get("/api/v1/memories?active_only=true").json()
    assert active["total"] == 2
    assert {item["id"] for item in active["items"]} == {m2["id"], m3["id"]}


def test_memory_validation_and_error_handling(api_client: TestClient) -> None:
    """Invalid UUIDs, blank content, bad enums, unconsented active create, and unknown IDs."""
    unknown_id = str(uuid.uuid4())

    # Invalid UUID format -> 422
    assert api_client.get("/api/v1/memories/not-a-uuid").status_code == 422
    assert (
        api_client.patch("/api/v1/memories/not-a-uuid", json={"content": "x"}).status_code
        == 422
    )
    assert api_client.delete("/api/v1/memories/not-a-uuid").status_code == 422

    # Unknown UUID -> 404 across endpoints
    assert api_client.get(f"/api/v1/memories/{unknown_id}").status_code == 404
    assert (
        api_client.patch(f"/api/v1/memories/{unknown_id}", json={"content": "x"}).status_code
        == 404
    )
    assert api_client.post(f"/api/v1/memories/{unknown_id}/consent").status_code == 404
    assert api_client.post(f"/api/v1/memories/{unknown_id}/activate").status_code == 404
    assert api_client.post(f"/api/v1/memories/{unknown_id}/deactivate").status_code == 404
    assert api_client.post(f"/api/v1/memories/{unknown_id}/revoke").status_code == 404
    assert api_client.delete(f"/api/v1/memories/{unknown_id}").status_code == 404

    # Blank content / invalid category / unconsented active creation -> 422
    assert (
        api_client.post(
            "/api/v1/memories",
            json={"content": "   ", "category": "preference"},
        ).status_code
        == 422
    )
    assert (
        api_client.post(
            "/api/v1/memories",
            json={"content": "Valid", "category": "not_a_category"},
        ).status_code
        == 422
    )
    assert (
        api_client.post(
            "/api/v1/memories",
            json={
                "content": "Valid",
                "category": "goal",
                "consent_status": "pending",
                "is_active": True,
            },
        ).status_code
        == 422
    )

    # Invalid pagination bounds and filter enums -> 422
    assert api_client.get("/api/v1/memories?limit=0").status_code == 422
    assert api_client.get("/api/v1/memories?limit=101").status_code == 422
    assert api_client.get("/api/v1/memories?offset=-1").status_code == 422
    assert api_client.get("/api/v1/memories?category=bad").status_code == 422
    assert api_client.get("/api/v1/memories?consent_status=bad").status_code == 422

    # Unknown / unowned source_message_id -> 422
    assert (
        api_client.post(
            "/api/v1/memories",
            json={
                "content": "Linked to missing message",
                "category": "other",
                "source_message_id": unknown_id,
            },
        ).status_code
        == 422
    )


def test_memory_ownership_isolation_and_source_message_check(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Dev user cannot view, mutate, delete, or link another user's records."""
    other_user = user_service.create_user(
        db_session, UserCreate(display_name="Other User")
    )
    other_conv = conversation_service.create_conversation(
        db_session, other_user.id, ConversationCreate(title="Private")
    )
    other_msg = message_service.create_message(
        db_session,
        other_user.id,
        other_conv.id,
        MessageCreate(role=MessageRole.USER, content="Private message"),
    )
    other_memory = memory_service.create_memory(
        db_session,
        other_user.id,
        MemoryCreate(
            content="Private memory",
            category=MemoryCategory.BOUNDARY,
            consent_status=MemoryConsentStatus.GRANTED,
            is_active=True,
        ),
    )

    # List never exposes another user's memories
    listed = api_client.get("/api/v1/memories").json()
    assert listed["total"] == 0

    # All direct endpoints return 404 for another user's memory
    assert api_client.get(f"/api/v1/memories/{other_memory.id}").status_code == 404
    assert (
        api_client.patch(
            f"/api/v1/memories/{other_memory.id}",
            json={"content": "Tampered"},
        ).status_code
        == 404
    )
    assert api_client.post(f"/api/v1/memories/{other_memory.id}/consent").status_code == 404
    assert api_client.post(f"/api/v1/memories/{other_memory.id}/activate").status_code == 404
    assert (
        api_client.post(f"/api/v1/memories/{other_memory.id}/deactivate").status_code == 404
    )
    assert api_client.post(f"/api/v1/memories/{other_memory.id}/revoke").status_code == 404
    assert api_client.delete(f"/api/v1/memories/{other_memory.id}").status_code == 404
    assert (
        api_client.delete(f"/api/v1/memories/{other_memory.id}?hard_delete=true").status_code
        == 404
    )

    # Linking another user's message as source_message_id is blocked -> 422
    assert (
        api_client.post(
            "/api/v1/memories",
            json={
                "content": "Trying cross-user link",
                "category": "other",
                "source_message_id": str(other_msg.id),
            },
        ).status_code
        == 422
    )


def test_memory_endpoints_blocked_outside_local_dev(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Memory endpoints fail closed with 403 when APP_ENV=production."""
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    try:
        assert api_client.get("/api/v1/memories").status_code == 403
        assert (
            api_client.post(
                "/api/v1/memories",
                json={"content": "Blocked", "category": "other"},
            ).status_code
            == 403
        )
    finally:
        get_settings.cache_clear()
