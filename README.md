# Workflow Engine (MINT Assignment)

Multi-tenant workflow engine built with FastAPI, SQLAlchemy 2.0 (async), Alembic, and PostgreSQL 16 with Row-Level Security (RLS).

## Current Status (Phase 1: Multi-Tenant Core)

### What Works
- **PostgreSQL 16 RLS & Roles**:
  - `wf_owner` owns tables, runs Alembic migrations (`MIGRATION_DATABASE_URL`), and owns `SECURITY DEFINER` functions (`auth_lookup_user`, `platform_create_tenant`, `platform_set_tenant_status`, `platform_delete_tenant`, `list_tenants`).
  - `wf_app` (`NOSUPERUSER`, `NOBYPASSRLS`, non-owner) is used by the FastAPI runtime and tests (`DATABASE_URL`).
  - `tenants` has RLS (`id = app.tenant_id`). `users` and `audit_logs` have `ENABLE` + `FORCE ROW LEVEL SECURITY` (`tenant_id = app.tenant_id`).
  - `audit_logs` is append-only for `wf_app` (`SELECT`, `INSERT` only; `UPDATE`/`DELETE` rejected).
- **Auth & Tenant Middleware (`backend/app/api/deps.py`)**:
  - `POST /auth/login` (`{tenant_slug, email, password}`) issues bcrypt-verified HS256 JWTs (`user_id`, `tenant_id`, `role`, `exp`).
  - `get_authed_session` validates JWT, sets `SET LOCAL app.tenant_id`, verifies tenant is `active` (suspended -> `403`) and user is `is_active`, and yields the transaction-scoped session.
  - `require_admin` enforces `role == "admin"`.
- **Platform Admin API (`/platform/tenants`, `X-Platform-Key`)**:
  - `POST /platform/tenants` (creates tenant + first admin + audit row)
  - `GET /platform/tenants`
  - `POST /platform/tenants/{id}/suspend` and `/activate`
  - `DELETE /platform/tenants/{id}` (hard delete cascading all tenant data)
- **Tenant Admin APIs**:
  - `GET /tenant/settings`, `PATCH /tenant/settings`, `POST /tenant/settings/rotate-secret`
  - `POST /users`, `GET /users`, `GET /users/{id}`, `PATCH /users/{id}`, `POST /users/{id}/deactivate` (never returns `password_hash`)
  - `GET /audit-logs` (filters: `user_id`, `action`, `from`, `to`; paginated with `limit` and `offset`)
  - `log_audit(...)` writes an `audit_logs` row in the same transaction for every write action.
- **Tests (`pytest -v`)**:
  - Session fixture runs `alembic upgrade head` automatically.
  - 9 tests covering `/health`, cross-tenant isolation, no-tenant 0-row fail-safe, wrong `tenant_id` insert rejection, append-only `audit_logs`, slug-scoped login, suspended tenant 403, cascade delete, user CRUD, tenant settings, and audit log filtering.

### Not Yet Implemented (Later Phases)
- Workflow, node, edge, run, node_execution, and task models/APIs.
- LangGraph execution engine, template variable resolution (`{{trigger.payload.x}}`, `{{nodes.<node_id>.output.x}}`), and Task Node pause/resume.
- React + Vite + TypeScript + React Flow frontend.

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
