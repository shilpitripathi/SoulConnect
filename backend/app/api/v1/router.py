"""Aggregate router for API v1.

Note: Conversation and memory endpoints currently use `get_dev_user` strictly
for local development (`development`/`local`/`test` environments). They will
switch to `get_current_user` once Firebase Auth is implemented.
"""

from fastapi import APIRouter

from app.api.v1 import conversations, health, memories

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(conversations.router)
api_router.include_router(memories.router)
