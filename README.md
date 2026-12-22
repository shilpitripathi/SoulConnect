# SoulConnect

SoulConnect is an empathetic, non-romantic, non-judgmental AI companion designed around privacy and user-controlled emotional memory.

This repository currently contains the **backend foundation only** (FastAPI, SQLAlchemy 2.0, PostgreSQL configuration, Alembic, pytest). Frontend, authentication flows, chat, emotion detection, emotional memory, and Gemini API calls are intentionally not implemented yet.

---

## Backend Setup

### Prerequisites
- Python 3.12+ (developed/tested with Python 3.14)
- PostgreSQL 15+ (required when connecting the database or running migrations)

### 1. Create and activate a virtual environment

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy `.env.example` to `.env` inside `backend/`:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

Set `DATABASE_URL` in `backend/.env` to your PostgreSQL instance:

```env
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/soulconnect
```

All future secrets (`GEMINI_API_KEY`, `GEMINI_MODEL`, `FIREBASE_PROJECT_ID`, `FIREBASE_CREDENTIALS_PATH`) must also live in `backend/.env` and must never be committed.

### 4. Run the development server

From inside `backend/`:

```bash
uvicorn app.main:app --reload
```

- Health endpoint: `http://127.0.0.1:8000/api/v1/health`
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

> Note: `GET /api/v1/health` reports service liveness and whether `DATABASE_URL` is configured (`database_configured`). It does **not** fake or assume a PostgreSQL connection.

### 5. Verify a real PostgreSQL connection

Once PostgreSQL is running and `DATABASE_URL` is set in `backend/.env`:

```bash
python -c "from app.db.session import check_database_connection; print(check_database_connection())"
```

Expected output when PostgreSQL is reachable: `connected`.

### 6. Database migrations (Alembic)

Alembic is initialized in `backend/alembic/` and reads `DATABASE_URL` automatically from `app.core.config.get_settings()`.

No models or revisions exist yet. Once ORM models are added under `app/models/` and imported in `app/models/__init__.py`:

```bash
# Generate a migration
alembic revision --autogenerate -m "describe change"

# Apply migrations
alembic upgrade head
```

### 7. Run tests

From inside `backend/`:

```bash
pytest
```
