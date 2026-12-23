"""Version 1 conversation and chat API endpoints.

All endpoints require an authenticated session (`Authorization: Bearer <token>`
resolved via `get_authenticated_user`) and enforce strict ownership isolation.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.ai import (
    AIConfigurationError,
    AIProvider,
    AIProviderError,
    AIRateLimitError,
    AITimeoutError,
)
from app.api.deps import (
    get_ai_provider_dep,
    get_authenticated_user,
    get_db,
    get_knowledge_retriever_dep,
)
from app.core.logging import get_logger
from app.knowledge import KnowledgeRetriever
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetailResponse,
    ConversationResponse,
)
from app.schemas.message import (
    ChatMessageSendRequest,
    ChatTurnResponse,
    MessageResponse,
)
from app.services import chat_service, conversation_service, message_service
from app.services.exceptions import NotFoundError, ValidationError

logger = get_logger(__name__)

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new conversation",
)
def create_conversation(
    payload: ConversationCreate,
    current_user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Create a conversation owned by the current local-dev user."""
    try:
        conversation = conversation_service.create_conversation(
            db, current_user.id, payload
        )
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return ConversationResponse.model_validate(conversation)


@router.get(
    "",
    response_model=PaginatedResponse[ConversationResponse],
    summary="List conversations",
)
def list_conversations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ConversationResponse]:
    """List the current user's conversations, most recently updated first."""
    try:
        items, total = conversation_service.list_conversations_for_user(
            db, current_user.id, limit=limit, offset=offset
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return PaginatedResponse[ConversationResponse](
        items=[ConversationResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Get a conversation with its messages",
)
def get_conversation_detail(
    conversation_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    """Return a conversation with its messages ordered chronologically."""
    try:
        conversation = conversation_service.get_conversation_for_user(
            db, current_user.id, conversation_id
        )
        messages, total_messages = message_service.list_messages_for_conversation(
            db, current_user.id, conversation_id, limit=limit, offset=offset
        )
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return ConversationDetailResponse(
        id=conversation.id,
        user_id=conversation.user_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[MessageResponse.model_validate(msg) for msg in messages],
        total_messages=total_messages,
        limit=limit,
        offset=offset,
        has_more=(offset + len(messages)) < total_messages,
    )


@router.post(
    "/{conversation_id}/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send a message and receive an AI reply",
)
def send_message(
    conversation_id: uuid.UUID,
    payload: ChatMessageSendRequest,
    current_user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
    ai_provider: AIProvider = Depends(get_ai_provider_dep),
    knowledge_retriever: KnowledgeRetriever = Depends(get_knowledge_retriever_dep),
) -> ChatTurnResponse:
    """Persist a user message and generate/persist a reply via the AI provider.

    During local development, the active provider is `MockAIProvider`, which
    returns a clearly labeled placeholder response (`is_mock_response=True`).
    """
    try:
        user_message, assistant_message, ai_response = (
            chat_service.send_message_and_reply(
                db=db,
                user_id=current_user.id,
                conversation_id=conversation_id,
                content=payload.content,
                ai_provider=ai_provider,
                knowledge_retriever=knowledge_retriever,
            )
        )
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except AIRateLimitError as exc:
        logger.warning("AI rate limit reached on conversation %s.", conversation_id)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI service is temporarily rate-limited. Please try again shortly.",
        ) from exc
    except AITimeoutError as exc:
        logger.warning("AI request timed out on conversation %s.", conversation_id)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI service timed out. Your message was saved.",
        ) from exc
    except AIConfigurationError as exc:
        logger.warning("AI configuration error on conversation %s.", conversation_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is temporarily unavailable due to server configuration.",
        ) from exc
    except AIProviderError as exc:
        logger.warning("AI provider error on conversation %s.", conversation_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate an AI response. Your message was saved.",
        ) from exc

    return ChatTurnResponse(
        conversation_id=conversation_id,
        user_message=MessageResponse.model_validate(user_message),
        assistant_message=MessageResponse.model_validate(assistant_message),
        ai_provider=ai_response.provider,
        is_mock_response=ai_response.is_mock,
    )


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a conversation",
)
def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a conversation and all of its messages."""
    try:
        conversation_service.delete_conversation(
            db, current_user.id, conversation_id
        )
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)
