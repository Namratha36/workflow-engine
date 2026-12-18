# Workflow Engine (MINT Assignment)

Multi-tenant workflow engine built with FastAPI, SQLAlchemy 2.0 (async), Alembic, and PostgreSQL 16 with Row-Level Security (RLS).

## Phase 0: Project Scaffold & RLS Foundation

### Structure

```text
workflow-engine/
├── .env.example
├── docker-compose.yml
├── docker/postgres/init/01_roles.sql
├── backend/
│   ├── alembic.ini
│   ├── alembic/
│   ├── app/
│   │   ├── api/health.py
│   │   ├── core/config.py
│   │   ├── db/{base.py,session.py}
│   │   └── main.py
│   ├── tests/
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── seed.py
├── frontend/src/
└── docs/
```

### Quickstart

1. Copy environment variables:
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL 16 (initializes `wf_owner` and `wf_app` roles):
   ```bash
   docker compose up -d
   ```
3. Install backend dependencies and run migrations:
   ```bash
   cd backend
   python -m venv .venv
   # Windows: .venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   alembic upgrade head
   ```
4. Run tests:
   ```bash
   pytest -v
   ```
5. Run API server:
   ```bash
   uvicorn app.main:app --reload
   ```

### Phase 0 Status

- **Works**:
  - [docker-compose.yml](docker-compose.yml) for `postgres:16` with [01_roles.sql](docker/postgres/init/01_roles.sql) creating `wf_owner` and `wf_app`.
  - FastAPI app (`backend/app/main.py`) with `/health` endpoint (`backend/app/api/health.py`) and `pydantic-settings` config (`backend/app/core/config.py`).
  - Async SQLAlchemy 2.0 engine + `get_tenant_session` / `tenant_session` (`backend/app/db/session.py`) setting `set_config('app.tenant_id', :tid, true)`.
  - Alembic async migrations (`0001_create_rls_probe` and `0002_drop_rls_probe`, verified with `alembic history`).
  - `pytest` suite (`backend/tests/test_health.py`, `backend/tests/test_rls.py`) collecting all 5 tests cleanly.
- **Verified**:
  - `alembic upgrade 0001_create_rls_probe` applied cleanly as `wf_owner`.
  - `pytest -v` passed all 5 tests (`test_health_endpoint` + 4 RLS isolation tests as `wf_app`).
  - `alembic upgrade head` applied `0002_drop_rls_probe` cleanly.
- **Not yet implemented** (later phases):
  - Core workflow, run, node, task, and `audit_log` models/endpoints, LangGraph engine, and React + React Flow frontend (later phases).
