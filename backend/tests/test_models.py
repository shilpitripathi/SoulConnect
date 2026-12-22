"""Tests for SQLAlchemy ORM models, relationships, and PostgreSQL constraints.

Uses an outer transaction rolled back after each test (with savepoints) so no
test rows are ever persisted in the SoulConnect database.
"""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.models import (
    Conversation,
    Memory,
    MemoryCategory,
    MemoryConsentStatus,
    Message,
    MessageRole,
    User,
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


def test_all_expected_tables_registered_in_metadata() -> None:
    """Base.metadata must include all four SoulConnect core tables."""
    expected = {"users", "conversations", "messages", "memories"}
    assert expected.issubset(set(Base.metadata.tables.keys()))


def test_user_defaults_and_nullable_firebase_uid(db_session: Session) -> None:
    """Users default to privacy-first settings and allow NULL firebase_uid."""
    user_a = User(display_name="Alex")
    user_b = User(display_name="Jordan")
    db_session.add_all([user_a, user_b])
    db_session.commit()

    db_session.refresh(user_a)
    assert user_a.id is not None
    assert user_a.firebase_uid is None
    assert user_a.memory_enabled is False
    assert user_a.is_active is True
    assert user_a.created_at is not None
    assert user_a.updated_at is not None


def test_user_unique_firebase_uid_and_email(db_session: Session) -> None:
    """Non-null firebase_uid and email must be unique at the database level."""
    user_1 = User(firebase_uid="fb-uid-123", email="alex@example.com")
    db_session.add(user_1)
    db_session.commit()

    dup_uid = User(firebase_uid="fb-uid-123", email="other@example.com")
    db_session.add(dup_uid)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    dup_email = User(firebase_uid="fb-uid-456", email="alex@example.com")
    db_session.add(dup_email)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_conversation_and_message_relationships(db_session: Session) -> None:
    """Conversations belong to users and return messages ordered by created_at."""
    user = User(display_name="Taylor")
    conversation = Conversation(user=user, title="First check-in")
    now = datetime.now(timezone.utc)

    msg_2 = Message(
        conversation=conversation,
        role=MessageRole.ASSISTANT,
        content="I am here to listen.",
        created_at=now + timedelta(seconds=5),
    )
    msg_1 = Message(
        conversation=conversation,
        role=MessageRole.USER,
        content="Today felt a little overwhelming.",
        created_at=now,
    )
    db_session.add_all([user, conversation, msg_2, msg_1])
    db_session.commit()

    db_session.expire_all()
    loaded_user = db_session.get(User, user.id)
    assert loaded_user is not None
    assert len(loaded_user.conversations) == 1
    assert [m.role for m in loaded_user.conversations[0].messages] == [
        MessageRole.USER,
        MessageRole.ASSISTANT,
    ]


def test_memory_defaults_and_consent_constraints(db_session: Session) -> None:
    """Memories cannot be active without granted consent or while soft-deleted."""
    user = User(display_name="Sam")
    db_session.add(user)
    db_session.commit()

    # Defaults: pending consent, inactive, not deleted
    pending_memory = Memory(
        user=user,
        content="Prefers quiet evening reflections.",
        category=MemoryCategory.PREFERENCE,
    )
    db_session.add(pending_memory)
    db_session.commit()
    db_session.refresh(pending_memory)
    assert pending_memory.consent_status == MemoryConsentStatus.PENDING
    assert pending_memory.is_active is False
    assert pending_memory.deleted_at is None

    # Violates ck_memories_active_requires_consent
    bad_active = Memory(
        user=user,
        content="Should be blocked by DB constraint.",
        category=MemoryCategory.GOAL,
        consent_status=MemoryConsentStatus.PENDING,
        is_active=True,
    )
    db_session.add(bad_active)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Violates ck_memories_deleted_not_active
    bad_deleted = Memory(
        user=user,
        content="Cannot be active when soft-deleted.",
        category=MemoryCategory.BOUNDARY,
        consent_status=MemoryConsentStatus.GRANTED,
        consented_at=datetime.now(timezone.utc),
        is_active=True,
        deleted_at=datetime.now(timezone.utc),
    )
    db_session.add(bad_deleted)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_memory_user_control_lifecycle(db_session: Session) -> None:
    """A user can consent/activate, edit, deactivate, soft-delete, and hard-delete."""
    user = User(display_name="Morgan", memory_enabled=True)
    memory = Memory(
        user=user,
        content="Enjoys morning walks before work.",
        category=MemoryCategory.PREFERENCE,
    )
    db_session.add_all([user, memory])
    db_session.commit()

    # Grant consent and activate
    memory.consent_status = MemoryConsentStatus.GRANTED
    memory.consented_at = datetime.now(timezone.utc)
    memory.is_active = True
    db_session.commit()

    # Edit content and category
    memory.content = "Enjoys evening walks after work."
    memory.category = MemoryCategory.LIFE_EVENT
    db_session.commit()
    db_session.refresh(memory)
    assert memory.content == "Enjoys evening walks after work."
    assert memory.category == MemoryCategory.LIFE_EVENT

    # Deactivate and soft-delete
    memory.is_active = False
    memory.deleted_at = datetime.now(timezone.utc)
    db_session.commit()
    assert memory.is_active is False
    assert memory.deleted_at is not None

    # Hard delete
    memory_id = memory.id
    db_session.delete(memory)
    db_session.commit()
    assert db_session.get(Memory, memory_id) is None


def test_cascade_delete_and_set_null_source_message(db_session: Session) -> None:
    """Deleting a conversation nulls source_message_id; deleting a user cascades all."""
    user = User(display_name="Casey")
    conversation = Conversation(user=user, title="Work stress")
    message = Message(
        conversation=conversation,
        role=MessageRole.USER,
        content="Starting a new job next Monday.",
    )
    memory = Memory(
        user=user,
        source_message=message,
        content="Starting a new job soon.",
        category=MemoryCategory.LIFE_EVENT,
        consent_status=MemoryConsentStatus.GRANTED,
        consented_at=datetime.now(timezone.utc),
        is_active=True,
    )
    db_session.add_all([user, conversation, message, memory])
    db_session.commit()

    message_id = message.id
    user_id = user.id
    memory_id = memory.id

    # Deleting conversation deletes messages and sets memory.source_message_id to NULL
    db_session.delete(conversation)
    db_session.commit()
    db_session.refresh(memory)
    assert memory.source_message_id is None
    assert db_session.get(Message, message_id) is None

    # Deleting user cascades to remaining memories
    db_session.delete(user)
    db_session.commit()
    assert db_session.get(User, user_id) is None
    assert db_session.get(Memory, memory_id) is None


def test_invalid_enum_check_constraints(db_session: Session) -> None:
    """PostgreSQL CHECK constraints reject invalid role, category, and consent values."""
    user = User(display_name="Riley")
    conversation = Conversation(user=user, title="Check constraint test")
    db_session.add_all([user, conversation])
    db_session.commit()

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO messages (conversation_id, role, content) "
                "VALUES (:cid, 'invalid_role', 'hello')"
            ),
            {"cid": conversation.id},
        )
        db_session.flush()
    db_session.rollback()

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO memories (user_id, content, category, consent_status) "
                "VALUES (:uid, 'note', 'invalid_category', 'pending')"
            ),
            {"uid": user.id},
        )
        db_session.flush()
    db_session.rollback()

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO memories (user_id, content, category, consent_status) "
                "VALUES (:uid, 'note', 'other', 'invalid_status')"
            ),
            {"uid": user.id},
        )
        db_session.flush()
    db_session.rollback()


def test_foreign_key_rejects_orphan_records(db_session: Session) -> None:
    """Foreign keys must prevent inserting rows referencing missing parents."""
    orphan_user_id = "00000000-0000-0000-0000-000000000001"
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO conversations (user_id, title) "
                "VALUES (:uid, 'orphan')"
            ),
            {"uid": orphan_user_id},
        )
        db_session.flush()
    db_session.rollback()
