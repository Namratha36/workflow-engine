> **Part B, Architecture Document (PDF):** [Architecture_Document.pdf](Architecture_Document.pdf) (also in docs/architecture.pdf)

# Multi-Tenant Workflow Engine (MINT Assignment)

A multi-tenant workflow automation engine with PostgreSQL 16 Row-Level Security (RLS), a custom persistent execution engine, human-in-the-loop task forms, a React Flow visual builder, and a LangGraph AI workflow assistant.

## Tech Stack

- **Backend**: Python 3.11+, FastAPI, SQLAlchemy 2.0 (async + `asyncpg`), Alembic, Pydantic v2, `httpx`, `PyJWT`, `bcrypt`
- **Database**: PostgreSQL 16 with `ENABLE` + `FORCE ROW LEVEL SECURITY`
- **AI Agent**: LangGraph (`StateGraph`), `langchain-core`, `langchain-google-genai` (optional Anthropic/OpenAI extras)
- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS v4, `@xyflow/react` (React Flow), `@tanstack/react-query`, `react-router-dom`, `axios`
- **Tests**: `pytest`, `pytest-asyncio`, `httpx.ASGITransport`

## Architecture Summary

- **Tenant Isolation (Postgres RLS)**: The application connects as `wf_app` (`NOSUPERUSER`, `NOBYPASSRLS`, non-owner). Every authenticated request sets `SELECT set_config('app.tenant_id', :tid, true)` inside its transaction; queries without it return zero rows. Pre-tenant lookups (`auth_lookup_user`, `platform_create_tenant`, `platform_delete_tenant`, `list_tenants`, `list_incomplete_runs`, `trigger_lookup`) use `SECURITY DEFINER` functions owned by `wf_owner` with pinned `search_path`.
- **Custom Execution Engine (`backend/app/engine/`)**: Persists `workflow_runs` and `node_runs` after every node commit. Supports `trigger`, `condition` (9 operators, `AND`/`OR`), `webhook` (templated `{{...}}`, retries/backoff, `halt|branch`, DNS-resolving SSRF guard), and `task` (pauses run, creates task + notification, resumes via `SELECT ... FOR UPDATE`). On FastAPI startup, `recover_incomplete_runs()` resumes any `running` runs.
- **LangGraph AI Assistant (`backend/app/ai/`)**: `analyze -> generate -> validate` `StateGraph` (up to 2 validation retries), server-side layered layout (`250px` gaps), strict RLS-scoped `build_tenant_context()`, and draft-only acceptance.

---

## Prerequisites

- **Python 3.11+**
- **Node.js LTS** (v20+ / v24+) and `npm`
- **PostgreSQL 16** (native Windows installer or macOS/Linux)

---

## Setup Guide (Windows PowerShell)

> **macOS / Linux note**: Replace `.\.venv\Scripts\...` with `source .venv/bin/activate` and use `cp backend/.env.example backend/.env`.

### 1. PostgreSQL 16 Setup

1. Install PostgreSQL 16 and ensure the service is running on port `5432`.
2. Set/verify the `postgres` superuser password if needed, then run the initialization script to create `wf_owner`, `wf_app`, and the `workflow_engine` database:
   ```powershell
   psql -U postgres -f backend/scripts/init.sql
   ```
   *(If `psql` is not on PATH, use `"C:\Program Files\PostgreSQL\16\bin\psql.exe"`.)*

### 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` if your Postgres credentials or keys differ from the defaults (`AI_MOCK=true` works without any LLM API key).

Run migrations and start the API server:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Verify health:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

### 3. Frontend Setup

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` to `http://localhost:8000` (stripping `/api`).

### 4. Seed Demo Data

From `backend/`:

```powershell
.\.venv\Scripts\python.exe seed.py
# Or to wipe acme & globex and re-seed from scratch:
.\.venv\Scripts\python.exe seed.py --reset
```

#### Seeded Logins (default password: `Passw0rd!demo`)

| Tenant Slug | Email | Role |
| :--- | :--- | :--- |
| `acme` | `admin@acme.test` | `admin` |
| `acme` | `alice@acme.test` | `member` |
| `acme` | `bob@acme.test` | `member` |
| `globex` | `admin@globex.test` | `admin` |
| `globex` | `carol@globex.test` | `member` |
| `globex` | `dave@globex.test` | `member` |

Platform Admin Demo (`/platform`): `X-Platform-Key` = `dev-platform-api-key` (or your `PLATFORM_API_KEY`).

---

## Demo Walkthrough & API Examples

- **Live Interview Prep**: Run `.\scripts\demo_prep.ps1` (starts/checks Postgres, runs migrations & seed, starts backend `:8000` + frontend `:5173`, cleans rehearsal leftovers, runs AI smoke check).
- **18-Minute Demo Script**: See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) + helper functions in `scripts/demo_triggers.ps1`.
- **Interview Q&A**: See [docs/INTERVIEW_QA.md](docs/INTERVIEW_QA.md).
- **UI Walkthrough**: See [docs/UI_FLOW.md](docs/UI_FLOW.md) for the end-to-end manual checklist.
- **API Contract**: See [docs/api-contract.md](docs/api-contract.md).
- **AI Design**: See [docs/ai-agent-design.md](docs/ai-agent-design.md).
- **Architecture PDF**: See [docs/architecture.pdf](docs/architecture.pdf) ([docs/architecture.md](docs/architecture.md)).

### Public Webhook Trigger (PowerShell `Invoke-RestMethod`)

Copy a workflow's webhook token from `/workflows` or the `seed.py` summary output:

```powershell
# Sync trigger
Invoke-RestMethod -Method Post `
  -Uri 'http://localhost:8000/hooks/<webhook_token>?mode=sync' `
  -ContentType 'application/json' `
  -Body '{"id":"ord-1","amount":2500}'

# Async trigger with Idempotency-Key
Invoke-RestMethod -Method Post `
  -Uri 'http://localhost:8000/hooks/<webhook_token>?mode=async' `
  -Headers @{'Idempotency-Key'='demo-1'} `
  -ContentType 'application/json' `
  -Body '{"id":"ord-2","amount":500}'
```

---

## AI Assistant Setup

In `backend/.env`:
- **Offline / Mock Mode (default)**: `AI_MOCK=true` uses deterministic `FakeLLM` (no API key required).
- **Live Gemini**:
  ```env
  LLM_PROVIDER=gemini
  LLM_MODEL=gemini-3.5-flash-lite
  GOOGLE_API_KEY=your-gemini-key
  AI_MOCK=false
  ```
- **Anthropic / OpenAI**: install `pip install ".[ai]"` in `backend/`, set `LLM_PROVIDER=anthropic` or `openai`, and provide `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`.
- Test a live turn: `.\.venv\Scripts\python.exe scripts/ai_smoke.py`.

---

## Running Tests

Core test coverage includes:
- **Condition expression evaluation** (`backend/tests/test_engine_units.py`)
- **Node traversal & branching** (`backend/tests/test_engine_execution.py`)
- **Idempotency key deduplication (including 20-way concurrency)** (`backend/tests/test_engine_execution.py`, `backend/tests/test_hooks_and_runs.py`)
- **RLS tenant isolation & append-only audit logs** (`backend/tests/test_rls_isolation.py`)
- **Task pause/resume, form validation, & crash recovery** (`backend/tests/test_tasks_and_pause_resume.py`)
- **AI LangGraph clarify/generate/retry/accept & prompt-injection isolation** (`backend/tests/test_ai_assistant.py`)
- **Idempotent seed verification** (`backend/tests/test_seed.py`)

Run all tests from `backend/`:

```powershell
.\.venv\Scripts\pytest.exe -v
```

Latest verified output (`29 passed in 38.01s`):

```text
============================= test session starts =============================
collecting ... collected 29 items

tests/test_ai_assistant.py::test_ai_context_isolation_and_no_sensitive_fields PASSED [  3%]
tests/test_ai_assistant.py::test_ai_clarify_generate_modify_accept_discard_and_security PASSED [  6%]
tests/test_ai_assistant.py::test_ai_invalid_retry_invented_id_and_message_cap PASSED [ 10%]
tests/test_auth_and_tenants.py::test_login_requires_right_slug_and_password PASSED [ 13%]
tests/test_auth_and_tenants.py::test_suspended_tenant_gets_403_and_reactivation_restores_access PASSED [ 17%]
tests/test_auth_and_tenants.py::test_delete_tenant_removes_all_its_data PASSED [ 20%]
tests/test_engine_execution.py::test_traversal_branches_and_max_steps PASSED [ 24%]
tests/test_engine_execution.py::test_idempotency_concurrent_and_rls_and_crash_recovery PASSED [ 27%]
tests/test_engine_units.py::test_template_resolution_and_errors PASSED   [ 31%]
tests/test_engine_units.py::test_conditions_all_operators_and_errors PASSED [ 34%]
tests/test_engine_units.py::test_state_machine_transitions PASSED        [ 37%]
tests/test_engine_units.py::test_webhook_node_mock_transport_retry_timeout_branch_and_ssrf PASSED [ 41%]
tests/test_health.py::test_health_endpoint PASSED                        [ 44%]
tests/test_hooks_and_runs.py::test_public_trigger_validation_hmac_and_rate_limit PASSED [ 48%]
tests/test_hooks_and_runs.py::test_idempotency_sync_timeout_paused_polling_and_run_history PASSED [ 51%]
tests/test_rls_isolation.py::test_cross_tenant_user_read_blocked PASSED  [ 55%]
tests/test_rls_isolation.py::test_no_tenant_session_returns_zero_rows PASSED [ 58%]
tests/test_rls_isolation.py::test_wrong_tenant_id_insert_rejected PASSED [ 62%]
tests/test_rls_isolation.py::test_audit_logs_cannot_be_updated_or_deleted_by_wf_app PASSED [ 65%]
tests/test_seed.py::test_seed_is_idempotent_and_validates_all_node_types PASSED [ 68%]
tests/test_tasks_and_pause_resume.py::test_task_type_field_schema_validation_and_delete_409 PASSED [ 72%]
tests/test_tasks_and_pause_resume.py::test_task_pause_complete_reject_concurrent_and_form_errors PASSED [ 75%]
tests/test_tasks_and_pause_resume.py::test_reject_without_failure_edge_deactivate_reassign_recovery_and_rls PASSED [ 79%]
tests/test_users_and_audit.py::test_users_crud_audit_logs_and_tenant_settings PASSED [ 82%]
tests/test_validator.py::test_validator_trigger_and_structural_rules PASSED [ 86%]
tests/test_validator.py::test_validator_cycle_detection PASSED           [ 89%]
tests/test_validator.py::test_validator_strict_vs_lenient_handles_and_orphans PASSED [ 93%]
tests/test_validator.py::test_validator_webhook_branch_task_and_templates PASSED [ 96%]
tests/test_workflows_api.py::test_workflow_lifecycle_publish_rollback_duplicate_and_isolation PASSED [100%]

============================= 29 passed in 38.01s =============================
```

---

## Known Limitations

- `InMemorySlidingWindowRateLimiter` (`backend/app/core/rate_limit.py`) is single-process only; swap via the `RateLimiter` protocol for Redis/Postgres in multi-worker deployments.
- Async runs execute via `asyncio.create_task` in-process; if the server restarts mid-run, `recover_incomplete_runs()` resumes any `running` runs on startup.

## Troubleshooting

- **Postgres password auth fails**: Verify `POSTGRES` password and `wf_owner`/`wf_app` roles created via `backend/scripts/init.sql`, and check `DATABASE_URL` / `MIGRATION_DATABASE_URL` in `backend/.env`.
- **`wf_app` permission denied**: Always run `alembic upgrade head` using `MIGRATION_DATABASE_URL` (`wf_owner`), never `wf_app`.
- **Retired Gemini model returns 404**: Set `LLM_MODEL=gemini-3.5-flash-lite` (or a currently supported model) in `backend/.env`.
- **PowerShell `curl` alias**: In Windows PowerShell 5.1, `curl` is an alias for `Invoke-WebRequest`. Use `Invoke-RestMethod` or `curl.exe`.
- **405 from `example.com` webhooks**: `https://example.com` rejects `POST` requests with HTTP `405`; use `https://httpbin.org/post` (or a webhook.site URL) for live outbound webhook tests.

