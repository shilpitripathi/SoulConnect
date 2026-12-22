"""Shared pytest fixtures for SoulConnect backend tests."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import dispose_engine
from app.main import create_app


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    """Yield a TestClient bound to a fresh FastAPI application instance."""
    get_settings.cache_clear()
    dispose_engine()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
    dispose_engine()
    get_settings.cache_clear()
