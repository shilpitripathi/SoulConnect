"""SQLAlchemy ORM models package.

Importing all models here ensures Alembic autogenerate discovers every table
via `app.db.base.Base.metadata`.
"""

from app.models.auth_session import AuthSession
from app.models.conversation import Conversation
from app.models.memory import Memory, MemoryCategory, MemoryConsentStatus
from app.models.message import Message, MessageRole
from app.models.user import User

__all__ = [
    "AuthSession",
    "Conversation",
    "Memory",
    "MemoryCategory",
    "MemoryConsentStatus",
    "Message",
    "MessageRole",
    "User",
]
