"""Integration tests for CRUD services, ownership, privacy rules, and auth guard."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import uuid

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.models import Memory, MemoryCategory, MemoryConsentStatus, MessageRole
from app.schemas import (
    ConversationCreate,
    ConversationUpdate,
    MemoryCreate,
    MemoryUpdate,
    MessageCreate,
    UserCreate,
    UserUpdate,
)
from app.services import (
    ConflictError,
    ConsentViolationError,
    NotFoundError,
    ValidationError,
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


def test_user_crud_and_conflict_handling(db_session: Session) -> None:
    """User service supports create, lookup, update, clear nullable field, and conflicts."""
    created = user_service.create_user(
        db_session,
        UserCreate(
            firebase_uid="svc-fb-001",
            email="Alex@Example.com",
            display_name="Alex",
        ),
    )
    assert created.memory_enabled is False
    assert created.email == "alex@example.com"

    assert user_service.get_user_by_id(db_session, created.id).id == created.id
    assert user_service.get_user_by_firebase_uid(db_session, "svc-fb-001").id == created.id
    assert user_service.get_user_by_email(db_session, "ALEX@example.com").id == created.id

    with pytest.raises(ConflictError):
        user_service.create_user(
            db_session,
            UserCreate(firebase_uid="svc-fb-001", email="other@example.com"),
        )

    updated = user_service.update_user(
        db_session,
        created.id,
        UserUpdate(display_name=None, memory_enabled=True),
    )
    assert updated.display_name is None
    assert updated.memory_enabled is True

    with pytest.raises(NotFoundError):
        user_service.update_user(
            db_session,
            uuid.uuid4(),
            UserUpdate(display_name="Ghost"),
        )


def test_conversation_crud_pagination_and_ownership(db_session: Session) -> None:
    """Conversation listing is paginated, ordered recent-first, and strictly user-scoped."""
    alice = user_service.create_user(db_session, UserCreate(display_name="Alice"))
    bob = user_service.create_user(db_session, UserCreate(display_name="Bob"))

    c1 = conversation_service.create_conversation(
        db_session, alice.id, ConversationCreate(title="Conv 1")
    )
    c2 = conversation_service.create_conversation(
        db_session, alice.id, ConversationCreate(title="Conv 2")
    )
    c3 = conversation_service.create_conversation(
        db_session, alice.id, ConversationCreate(title="Conv 3")
    )

    # Set deterministic timestamps to verify ordering
    base = datetime.now(timezone.utc)
    c1.updated_at = base - timedelta(minutes=10)
    c2.updated_at = base - timedelta(minutes=5)
    c3.updated_at = base
    db_session.commit()

    page_1, total = conversation_service.list_conversations_for_user(
        db_session, alice.id, limit=2, offset=0
    )
    assert total == 3
    assert [c.id for c in page_1] == [c3.id, c2.id]

    page_2, total_2 = conversation_service.list_conversations_for_user(
        db_session, alice.id, limit=2, offset=2
    )
    assert total_2 == 3
    assert [c.id for c in page_2] == [c1.id]

    with pytest.raises(ValidationError):
        conversation_service.list_conversations_for_user(
            db_session, alice.id, limit=0, offset=0
        )

    # Bob cannot read, update, or delete Alice's conversation
    with pytest.raises(NotFoundError):
        conversation_service.get_conversation_for_user(db_session, bob.id, c1.id)
    with pytest.raises(NotFoundError):
        conversation_service.update_conversation(
            db_session, bob.id, c1.id, ConversationUpdate(title="Hacked")
        )
    with pytest.raises(NotFoundError):
        conversation_service.delete_conversation(db_session, bob.id, c1.id)

    # Alice can update and delete her own conversation
    renamed = conversation_service.update_conversation(
        db_session, alice.id, c1.id, ConversationUpdate(title="Renamed")
    )
    assert renamed.title == "Renamed"

    conversation_service.delete_conversation(db_session, alice.id, c1.id)
    _, remaining_total = conversation_service.list_conversations_for_user(
        db_session, alice.id
    )
    assert remaining_total == 2


def test_message_crud_pagination_and_ownership(db_session: Session) -> None:
    """Messages are paginated chronologically and blocked across users."""
    alice = user_service.create_user(db_session, UserCreate(display_name="Alice"))
    bob = user_service.create_user(db_session, UserCreate(display_name="Bob"))
    conv = conversation_service.create_conversation(
        db_session, alice.id, ConversationCreate(title="Check-in")
    )

    m1 = message_service.create_message(
        db_session,
        alice.id,
        conv.id,
        MessageCreate(role=MessageRole.USER, content="First message"),
    )
    m2 = message_service.create_message(
        db_session,
        alice.id,
        conv.id,
        MessageCreate(role=MessageRole.ASSISTANT, content="Second message"),
    )
    m3 = message_service.create_message(
        db_session,
        alice.id,
        conv.id,
        MessageCreate(role=MessageRole.USER, content="Third message"),
    )

    # Set explicit timestamps to avoid same-tick ordering ambiguity on Windows/PG now()
    base = datetime.now(timezone.utc)
    m1.created_at = base - timedelta(seconds=10)
    m2.created_at = base - timedelta(seconds=5)
    m3.created_at = base
    db_session.commit()

    page_1, total = message_service.list_messages_for_conversation(
        db_session, alice.id, conv.id, limit=2, offset=0
    )
    assert total == 3
    assert [m.id for m in page_1] == [m1.id, m2.id]

    page_2, _ = message_service.list_messages_for_conversation(
        db_session, alice.id, conv.id, limit=2, offset=2
    )
    assert [m.id for m in page_2] == [m3.id]

    # Single-message retrieval enforces ownership
    assert message_service.get_message_for_user(db_session, alice.id, m1.id).id == m1.id
    with pytest.raises(NotFoundError):
        message_service.get_message_for_user(db_session, bob.id, m1.id)

    # Bob cannot read or post in Alice's conversation
    with pytest.raises(NotFoundError):
        message_service.list_messages_for_conversation(db_session, bob.id, conv.id)
    with pytest.raises(NotFoundError):
        message_service.create_message(
            db_session,
            bob.id,
            conv.id,
            MessageCreate(role=MessageRole.USER, content="Unauthorized"),
        )


def test_memory_consent_privacy_lifecycle_and_ownership(db_session: Session) -> None:
    """Memory service enforces opt-in consent, revocation, soft/hard delete, and ownership."""
    alice = user_service.create_user(
        db_session, UserCreate(display_name="Alice", memory_enabled=False)
    )
    bob = user_service.create_user(
        db_session, UserCreate(display_name="Bob", memory_enabled=True)
    )
    alice_conv = conversation_service.create_conversation(
        db_session, alice.id, ConversationCreate(title="Life update")
    )
    alice_msg = message_service.create_message(
        db_session,
        alice.id,
        alice_conv.id,
        MessageCreate(role=MessageRole.USER, content="Moving to Bengaluru soon."),
    )

    # Cross-user source_message_id must be rejected
    with pytest.raises(ValidationError):
        memory_service.create_memory(
            db_session,
            bob.id,
            MemoryCreate(
                content="Should fail cross-user link",
                category=MemoryCategory.LIFE_EVENT,
                source_message_id=alice_msg.id,
            ),
        )

    # Created with default pending/inactive consent
    mem = memory_service.create_memory(
        db_session,
        alice.id,
        MemoryCreate(
            content="Moving to Bengaluru soon.",
            category=MemoryCategory.LIFE_EVENT,
            source_message_id=alice_msg.id,
        ),
    )
    assert mem.consent_status == MemoryConsentStatus.PENDING
    assert mem.consented_at is None
    assert mem.is_active is False

    # Cannot activate without explicit granted consent
    with pytest.raises(ConsentViolationError):
        memory_service.activate_memory(db_session, alice.id, mem.id)
    with pytest.raises(ConsentViolationError):
        memory_service.update_memory(
            db_session, alice.id, mem.id, MemoryUpdate(is_active=True)
        )

    # Grant consent & activate, but user.memory_enabled is still False -> returns []
    mem = memory_service.grant_consent_and_activate_memory(db_session, alice.id, mem.id)
    assert mem.consent_status == MemoryConsentStatus.GRANTED
    assert mem.consented_at is not None
    assert mem.is_active is True
    assert memory_service.get_active_memories_for_user(db_session, alice.id) == []

    # Enable global memory opt-in -> now active memory is returned
    user_service.update_user(db_session, alice.id, UserUpdate(memory_enabled=True))
    active = memory_service.get_active_memories_for_user(db_session, alice.id)
    assert [m.id for m in active] == [mem.id]

    # Edit content & category
    mem = memory_service.update_memory(
        db_session,
        alice.id,
        mem.id,
        MemoryUpdate(content="Moved to Bengaluru.", category=MemoryCategory.OTHER),
    )
    assert mem.content == "Moved to Bengaluru."
    assert mem.category == MemoryCategory.OTHER

    # Deactivate and re-activate (allowed since consent is already granted)
    mem = memory_service.deactivate_memory(db_session, alice.id, mem.id)
    assert mem.is_active is False
    assert memory_service.get_active_memories_for_user(db_session, alice.id) == []

    mem = memory_service.activate_memory(db_session, alice.id, mem.id)
    assert mem.is_active is True

    # Revoking consent automatically deactivates memory and hides from active list
    mem = memory_service.revoke_memory_consent(db_session, alice.id, mem.id)
    assert mem.consent_status == MemoryConsentStatus.REVOKED
    assert mem.is_active is False
    assert memory_service.get_active_memories_for_user(db_session, alice.id) == []

    # Rejected memory via update also stays inactive
    mem2 = memory_service.create_memory(
        db_session,
        alice.id,
        MemoryCreate(
            content="Likes jazz",
            category=MemoryCategory.PREFERENCE,
            consent_status=MemoryConsentStatus.GRANTED,
            is_active=True,
        ),
    )
    mem2 = memory_service.update_memory(
        db_session,
        alice.id,
        mem2.id,
        MemoryUpdate(consent_status=MemoryConsentStatus.REJECTED),
    )
    assert mem2.consent_status == MemoryConsentStatus.REJECTED
    assert mem2.is_active is False

    # Bob cannot access or mutate Alice's memory
    with pytest.raises(NotFoundError):
        memory_service.get_memory_for_user(db_session, bob.id, mem.id)
    with pytest.raises(NotFoundError):
        memory_service.update_memory(
            db_session, bob.id, mem.id, MemoryUpdate(content="Tampered")
        )
    with pytest.raises(NotFoundError):
        memory_service.delete_memory(db_session, bob.id, mem.id)

    # Soft delete hides memory from default retrieval/updates
    deleted = memory_service.delete_memory(db_session, alice.id, mem2.id)
    assert deleted is not None and deleted.deleted_at is not None
    assert deleted.is_active is False
    with pytest.raises(NotFoundError):
        memory_service.get_memory_for_user(db_session, alice.id, mem2.id)

    # Hard delete permanently removes row
    assert memory_service.delete_memory(
        db_session, alice.id, mem2.id, hard_delete=True
    ) is None
    assert db_session.get(Memory, mem2.id) is None

    # List memories filters & pagination exclude deleted/unconsented when active_only=True
    listed, total_listed = memory_service.list_memories_for_user(
        db_session, alice.id, limit=10, offset=0
    )
    assert total_listed == 1
    assert listed[0].id == mem.id

    active_listed, active_total = memory_service.list_memories_for_user(
        db_session, alice.id, active_only=True
    )
    assert active_total == 0
    assert active_listed == []


def test_auth_dependency_fails_closed_and_no_unauth_routes(
    db_session: Session,
    client: TestClient,
) -> None:
    """Auth dependency must never fake tokens, and personal routes stay unmounted."""
    with pytest.raises(HTTPException) as missing_exc:
        get_current_user(credentials=None, db=db_session)
    assert missing_exc.value.status_code == 401

    fake_creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="fake-token")
    with pytest.raises(HTTPException) as unconfigured_exc:
        get_current_user(credentials=fake_creds, db=db_session)
    assert unconfigured_exc.value.status_code == 501

    # Confirm only expected v1 routes are exposed (no unauth user routes)
    paths = sorted(client.get("/openapi.json").json()["paths"].keys())
    assert paths == [
        "/api/v1/conversations",
        "/api/v1/conversations/{conversation_id}",
        "/api/v1/conversations/{conversation_id}/messages",
        "/api/v1/health",
        "/api/v1/memories",
        "/api/v1/memories/{memory_id}",
        "/api/v1/memories/{memory_id}/activate",
        "/api/v1/memories/{memory_id}/consent",
        "/api/v1/memories/{memory_id}/deactivate",
        "/api/v1/memories/{memory_id}/revoke",
    ]
