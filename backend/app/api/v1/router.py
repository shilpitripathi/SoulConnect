"""Aggregate router for API v1.

- Auth endpoints (`/api/v1/auth`) provide email/password registration, login,
  session lookup, and logout using Argon2id and DB-backed opaque bearer tokens.
- Conversation endpoints require a valid authenticated session.
- Memory endpoints remain limited to `get_dev_user` in local development.
"""

from fastapi import APIRouter

from app.api.v1 import auth, conversations, health, memories

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(conversations.router)
api_router.include_router(memories.router)
