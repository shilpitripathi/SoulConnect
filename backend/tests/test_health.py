"""Tests for the versioned health endpoint and unconfigured DB guard."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.session import check_database_connection, get_engine


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    """GET /api/v1/health should return 200 and expected liveness fields."""
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "SoulConnect API"
    assert "environment" in payload
    assert "version" in payload
    assert isinstance(payload["database_configured"], bool)


def test_health_endpoint_is_documented_in_openapi(client: TestClient) -> None:
    """The versioned health endpoint should be present in OpenAPI schema."""
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/health" in paths
    assert "get" in paths["/api/v1/health"]


def test_database_not_faked_when_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without DATABASE_URL, DB helpers must report unconfigured and refuse to fake."""
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()

    assert check_database_connection() == "not_configured"
    with pytest.raises(RuntimeError, match="DATABASE_URL is not configured"):
        get_engine()

    get_settings.cache_clear()


def test_gemini_model_is_configurable_not_hardcoded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Settings should leave GEMINI_MODEL empty by default and accept env override."""
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert Settings(_env_file=None).gemini_model == ""

    monkeypatch.setenv("GEMINI_MODEL", "custom-model-from-env")
    get_settings.cache_clear()
    assert get_settings().gemini_model == "custom-model-from-env"

    get_settings.cache_clear()
