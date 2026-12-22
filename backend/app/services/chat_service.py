"""Chat orchestration service decoupling routes from AI providers."""

import inspect
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import (
    AIProvider,
    AIProviderError,
    AIResponse,
    ChatMessage,
    DEFAULT_MAX_CHARS,
    DEFAULT_MAX_MESSAGES,
    build_conversation_context,
)
from app.knowledge import (
    KnowledgeRetriever,
    RetrievedWisdom,
    assess_communication_context,
    format_communication_guidance,
    format_knowledge_context,
)
from app.models.message import Message, MessageRole
from app.schemas.message import MessageCreate
from app.services import message_service
from app.services.conversation_service import get_conversation_for_user
from app.services.exceptions import ValidationError

DEFAULT_HISTORY_LIMIT = DEFAULT_MAX_MESSAGES
DEFAULT_CONTEXT_CHAR_LIMIT = DEFAULT_MAX_CHARS


def _get_recent_history(
    db: Session,
    conversation_id: uuid.UUID,
    limit: int = DEFAULT_HISTORY_LIMIT,
    max_chars: int = DEFAULT_CONTEXT_CHAR_LIMIT,
) -> list[ChatMessage]:
    """Load recent messages chronologically and apply context budget rules."""
    # Fetch one extra row so build_conversation_context knows if older turns were trimmed.
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit + 1)
    )
    recent = list(reversed(db.execute(stmt).scalars().all()))
    raw_history = [ChatMessage(role=msg.role, content=msg.content) for msg in recent]
    return build_conversation_context(
        raw_history,
        max_messages=limit,
        max_chars=max_chars,
    )


def _provider_accepts_knowledge_context(ai_provider: AIProvider) -> bool:
    """Return True when the active provider accepts optional `knowledge_context`."""
    try:
        params = inspect.signature(ai_provider.generate_reply).parameters
    except (TypeError, ValueError):
        return False
    return "knowledge_context" in params


def send_message_and_reply(
    db: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    content: str,
    ai_provider: AIProvider,
    *,
    history_limit: int = DEFAULT_HISTORY_LIMIT,
    max_context_chars: int = DEFAULT_CONTEXT_CHAR_LIMIT,
    knowledge_retriever: KnowledgeRetriever | None = None,
) -> tuple[Message, Message, AIResponse]:
    """Persist a user message, invoke the AI provider, and persist its reply.

    Both messages are persisted in PostgreSQL, and the parent conversation's
    `updated_at` timestamp is updated. When `knowledge_retriever` is supplied,
    wisdom perspectives are retrieved conservatively (never on crisis,
    listen-only, or overly brief turns) and passed only when the provider
    accepts `knowledge_context`.
    """
    cleaned_content = content.strip()
    if not cleaned_content:
        raise ValidationError("Message content must not be empty or whitespace only.")

    # Verify conversation exists and belongs to this user before writing anything.
    get_conversation_for_user(db, user_id, conversation_id)

    user_message = message_service.create_message(
        db,
        user_id,
        conversation_id,
        MessageCreate(role=MessageRole.USER, content=cleaned_content),
    )

    history = _get_recent_history(
        db,
        conversation_id,
        limit=history_limit,
        max_chars=max_context_chars,
    )

    posture = assess_communication_context(history)
    retrieved: list[RetrievedWisdom] = []
    if (
        knowledge_retriever is not None
        and posture.allow_wisdom_retrieval
        and posture.retrieval_query
    ):
        retrieved = knowledge_retriever.retrieve(posture.retrieval_query)

    if retrieved:
        knowledge_context = format_knowledge_context(retrieved, posture=posture)
    else:
        knowledge_context = format_communication_guidance(posture)

    try:
        if knowledge_context and _provider_accepts_knowledge_context(ai_provider):
            ai_response = ai_provider.generate_reply(
                history,
                knowledge_context=knowledge_context,
            )
        else:
            ai_response = ai_provider.generate_reply(history)
    except AIProviderError:
        raise
    except Exception as exc:
        raise AIProviderError("AI provider failed to generate a reply.") from exc

    if not ai_response.content or not ai_response.content.strip():
        raise AIProviderError("AI provider returned an empty response.")

    assistant_message = message_service.create_message(
        db,
        user_id,
        conversation_id,
        MessageCreate(role=MessageRole.ASSISTANT, content=ai_response.content),
    )

    return user_message, assistant_message, ai_response
