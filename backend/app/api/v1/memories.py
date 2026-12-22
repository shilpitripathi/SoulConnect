"""Version 1 user-controlled Memory REST API endpoints.

Uses `get_dev_user` strictly for local development until Firebase Auth is
implemented. Once Firebase Auth is ready, replace `Depends(get_dev_user)` with
`Depends(get_current_user)` on these endpoints.

Note: Automatic memory extraction and injecting memories into Gemini chat
prompts are intentionally NOT implemented in this milestone.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_dev_user
from app.models.memory import MemoryCategory, MemoryConsentStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.memory import MemoryCreate, MemoryResponse, MemoryUpdate
from app.services import memory_service
from app.services.exceptions import (
    ConsentViolationError,
    NotFoundError,
    ValidationError,
)

router = APIRouter(prefix="/memories", tags=["memories"])


@router.post(
    "",
    response_model=MemoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a memory",
)
def create_memory(
    payload: MemoryCreate,
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    """Create a user-owned memory (defaults to pending consent and inactive)."""
    try:
        memory = memory_service.create_memory(db, current_user.id, payload)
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
    except ConsentViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return MemoryResponse.model_validate(memory)


@router.get(
    "",
    response_model=PaginatedResponse[MemoryResponse],
    summary="List memories",
)
def list_memories(
    category: MemoryCategory | None = Query(default=None),
    consent_status: MemoryConsentStatus | None = Query(default=None),
    active_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[MemoryResponse]:
    """List non-deleted memories belonging to the current user."""
    try:
        items, total = memory_service.list_memories_for_user(
            db,
            current_user.id,
            category=category,
            consent_status=consent_status,
            active_only=active_only,
            limit=limit,
            offset=offset,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return PaginatedResponse[MemoryResponse](
        items=[MemoryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


@router.get(
    "/{memory_id}",
    response_model=MemoryResponse,
    summary="Get a memory",
)
def get_memory(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    """Retrieve a single non-deleted memory owned by the current user."""
    try:
        memory = memory_service.get_memory_for_user(db, current_user.id, memory_id)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return MemoryResponse.model_validate(memory)


@router.patch(
    "/{memory_id}",
    response_model=MemoryResponse,
    summary="Update a memory",
)
def update_memory(
    memory_id: uuid.UUID,
    payload: MemoryUpdate,
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    """Edit memory content, category, consent status, or activation state."""
    try:
        memory = memory_service.update_memory(db, current_user.id, memory_id, payload)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ConsentViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return MemoryResponse.model_validate(memory)


@router.post(
    "/{memory_id}/consent",
    response_model=MemoryResponse,
    summary="Grant consent and activate a memory",
)
def grant_memory_consent(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    """Record explicit user consent and activate the memory."""
    try:
        memory = memory_service.grant_consent_and_activate_memory(
            db, current_user.id, memory_id
        )
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return MemoryResponse.model_validate(memory)


@router.post(
    "/{memory_id}/activate",
    response_model=MemoryResponse,
    summary="Activate a consented memory",
)
def activate_memory(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    """Activate an existing memory only if consent has already been granted."""
    try:
        memory = memory_service.activate_memory(db, current_user.id, memory_id)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ConsentViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return MemoryResponse.model_validate(memory)


@router.post(
    "/{memory_id}/deactivate",
    response_model=MemoryResponse,
    summary="Deactivate a memory",
)
def deactivate_memory(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    """Deactivate a memory without revoking consent or deleting it."""
    try:
        memory = memory_service.deactivate_memory(db, current_user.id, memory_id)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return MemoryResponse.model_validate(memory)


@router.post(
    "/{memory_id}/revoke",
    response_model=MemoryResponse,
    summary="Revoke consent for a memory",
)
def revoke_memory_consent(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    """Revoke user consent and immediately deactivate the memory."""
    try:
        memory = memory_service.revoke_memory_consent(db, current_user.id, memory_id)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return MemoryResponse.model_validate(memory)


@router.delete(
    "/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a memory",
)
def delete_memory(
    memory_id: uuid.UUID,
    hard_delete: bool = Query(default=False),
    current_user: User = Depends(get_dev_user),
    db: Session = Depends(get_db),
) -> Response:
    """Soft-delete (default) or permanently delete a memory owned by the user."""
    try:
        memory_service.delete_memory(
            db,
            current_user.id,
            memory_id,
            hard_delete=hard_delete,
        )
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)
