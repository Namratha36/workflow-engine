# Workflow Engine (MINT Assignment)

Multi-tenant workflow engine built with FastAPI, SQLAlchemy 2.0 (async), Alembic, and PostgreSQL 16 with Row-Level Security (RLS).

## Current Status (Phase 5: Public API Trigger, Status Polling, Run History)

### What Works
- **PostgreSQL 16 RLS & Roles**:
  - `wf_owner` owns tables, runs Alembic migrations (`MIGRATION_DATABASE_URL`), and owns `SECURITY DEFINER` functions (`auth_lookup_user`, `platform_create_tenant`, `platform_set_tenant_status`, `platform_delete_tenant`, `list_tenants`, `list_incomplete_runs`, `trigger_lookup`).
  - `wf_app` (`NOSUPERUSER`, `NOBYPASSRLS`, non-owner) is used by the FastAPI runtime and tests (`DATABASE_URL`).
  - `tenants` has `require_signature` (configurable via `PATCH /tenant/settings`).
- **Public Webhook Trigger & Polling (`app/api/hooks.py`)**:
  - `POST /hooks/{webhook_token}?mode=sync|async`: resolves token via `trigger_lookup`, checks tenant status (`403`), per-tenant sliding-window rate limit (`429` + `Retry-After`), 1 MB body cap (`413`), optional/required `X-Signature: sha256=<hex>` (`401`), JSON object validation (`422`), published status (`409`), `Idempotency-Key` deduplication (`200` with `deduplicated: true`), `run.triggered` audit log (`user_id=None`), async (`202`) or sync (`200` on finish, `202` on pause/timeout without cancelling background execution).
  - `GET /hooks/runs/{run_id}?token=<webhook_token>`: public status polling scoped to the token's workflow.
  - Note: `InMemorySlidingWindowRateLimiter` (`app/core/rate_limit.py`) is single-process only; swap via the `RateLimiter` protocol for Redis/Postgres in multi-worker deployments.
- **Run History & Webhook Info (`app/api/runs.py`, `app/api/workflows.py`)**:
  - `GET /runs` (filters: `status`, `workflow_id`, `from`, `to`; cursor pagination, max `limit=100`, `duration_ms`).
  - `GET /runs/{run_id}` (full run state + ordered `node_runs`, 404 across tenants).
  - `GET /workflows/{id}/webhook-info` (full `BASE_URL` webhook URL + sync/async curl examples).
- **Contract Documentation**: [docs/api-contract.md](docs/api-contract.md).

### Sample Webhook Trigger `curl` Commands
```bash
# Async trigger with idempotency key
curl -X POST 'http://localhost:8000/hooks/<webhook_token>?mode=async' \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: req-123' \
  -d '{"email": "alice@example.com"}'

# Poll public run status
curl 'http://localhost:8000/hooks/runs/<run_id>?token=<webhook_token>'

# Sync trigger with HMAC-SHA256 signature
curl -X POST 'http://localhost:8000/hooks/<webhook_token>?mode=sync' \
  -H 'Content-Type: application/json' \
  -H 'X-Signature: sha256=<hex_digest>' \
  -d '{"email": "alice@example.com"}'
```

### Not Yet Implemented (Later Phases)
- None (Phases 0–7 complete).

## AI Workflow Assistant (Phase 7)

- **LangGraph Agent (`backend/app/ai/`)**: `analyze -> generate -> validate` (with up to 2 validation retries), layered auto-layout (`250px` gaps), strict RLS-scoped `build_tenant_context(session)`, and draft-only `accept`.
- **Environment Variables**:
  - `LLM_PROVIDER` (`gemini` | `anthropic` | `openai`)
  - `LLM_MODEL` (e.g. `gemini-2.5-flash`)
  - `GOOGLE_API_KEY` / `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`
  - `AI_MOCK=true` (deterministic `FakeLLM` for offline/test mode; `FAKE_LLM_INVALID=true` exercises retry/error paths)
- **Frontend `/ai`**: Conversation sidebar, clarifying questions, read-only React Flow preview, and Accept / Modify / Discard controls.
- **Design Doc**: [docs/ai-agent-design.md](docs/ai-agent-design.md).

## Frontend (Phase 6)

- Located in `frontend/` (React + Vite + TypeScript + Tailwind v4 + React Flow + TanStack Query).
- See [frontend/README.md](frontend/README.md) for setup (`npm install`, `npm run dev` on port `5173` with `/api` proxy to `http://localhost:8000`) and [docs/UI_FLOW.md](docs/UI_FLOW.md) for the manual demo checklist.

## Quickstart

1. Configure `backend/.env` from `backend/.env.example`:
   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```
2. Install backend dependencies, run migrations, and run tests:
   ```powershell
   cd backend
   .\.venv\Scripts\pip.exe install -r requirements.txt
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\pytest.exe -v
   ```
3. Start the API server:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   ```
