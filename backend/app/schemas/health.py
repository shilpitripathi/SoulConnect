"""Pydantic schema for the health endpoint."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Service liveness response.

    Note: `status="ok"` indicates the FastAPI process is running and serving
    requests. `database_configured` only reflects whether `DATABASE_URL` is set;
    it does not claim PostgreSQL is connected.
    """

    status: str
    service: str
    environment: str
    version: str
    database_configured: bool
