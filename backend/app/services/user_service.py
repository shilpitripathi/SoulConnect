"""CRUD service functions for User records."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate
from app.services.exceptions import ConflictError, NotFoundError


def create_user(db: Session, payload: UserCreate) -> User:
    """Create and persist a new user record."""
    user = User(
        firebase_uid=payload.firebase_uid,
        email=payload.email,
        display_name=payload.display_name,
        memory_enabled=payload.memory_enabled,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "A user with that firebase_uid or email already exists."
        ) from exc

    db.refresh(user)
    return user


def get_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    """Return a user by primary key, or None if not found."""
    return db.get(User, user_id)


def get_user_by_firebase_uid(db: Session, firebase_uid: str) -> User | None:
    """Return a user by Firebase UID, or None if not found."""
    stmt = select(User).where(User.firebase_uid == firebase_uid)
    return db.execute(stmt).scalar_one_or_none()


def get_user_by_google_sub(db: Session, google_sub: str) -> User | None:
    """Return a user by Google's stable `sub` identifier, or None if not found."""
    stmt = select(User).where(User.google_sub == google_sub)
    return db.execute(stmt).scalar_one_or_none()


def get_user_by_email(db: Session, email: str) -> User | None:
    """Return a user by normalized lowercase email, or None if not found."""
    stmt = select(User).where(User.email == email.strip().lower())
    return db.execute(stmt).scalar_one_or_none()


def update_user(db: Session, user_id: uuid.UUID, payload: UserUpdate) -> User:
    """Update mutable profile/privacy fields on an existing user."""
    user = get_user_by_id(db, user_id)
    if user is None:
        raise NotFoundError("User not found.")

    fields_set = payload.model_fields_set
    if "email" in fields_set:
        user.email = payload.email
    if "display_name" in fields_set:
        user.display_name = payload.display_name
    if "memory_enabled" in fields_set and payload.memory_enabled is not None:
        user.memory_enabled = payload.memory_enabled
    if "is_active" in fields_set and payload.is_active is not None:
        user.is_active = payload.is_active

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Email is already associated with another user.") from exc

    db.refresh(user)
    return user
