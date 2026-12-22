"""PostgreSQL engine creation, session management, and connection check."""

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_engine: Engine | None = None
_session_local: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Create (lazily) and return the SQLAlchemy Engine for PostgreSQL."""
    global _engine

    if _engine is None:
        settings = get_settings()
        if not settings.database_configured:
            raise RuntimeError(
                "DATABASE_URL is not configured. "
                "Set it in backend/.env or environment variables."
            )

        _engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            future=True,
        )
        logger.info("SQLAlchemy engine initialized.")

    return _engine


def get_session_local() -> sessionmaker[Session]:
    """Create (lazily) and return the SQLAlchemy session factory."""
    global _session_local

    if _session_local is None:
        _session_local = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            class_=Session,
        )

    return _session_local


def check_database_connection() -> str:
    """Attempt a real `SELECT 1` against PostgreSQL and return honest status.

    Returns:
        - `"not_configured"` if DATABASE_URL is empty.
        - `"connected"` if PostgreSQL responds to `SELECT 1`.
        - `"unreachable"` if the connection or query fails.
    """
    settings = get_settings()
    if not settings.database_configured:
        return "not_configured"

    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return "connected"
    except SQLAlchemyError as exc:
        logger.warning("Database connectivity check failed: %s", exc)
        return "unreachable"


def dispose_engine() -> None:
    """Dispose the database engine and reset cached references on shutdown."""
    global _engine, _session_local

    if _engine is not None:
        _engine.dispose()
        logger.info("SQLAlchemy engine disposed.")

    _engine = None
    _session_local = None
