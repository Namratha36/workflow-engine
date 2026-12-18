# Workflow Engine (MINT Assignment)

Multi-tenant workflow engine built with FastAPI, SQLAlchemy 2.0 (async), Alembic, and PostgreSQL 16 with Row-Level Security (RLS).

## Current Status (Phase 2: Workflows, Graph Schema, Versioning, Validation)

### What Works
- **PostgreSQL 16 RLS & Roles**:
  - `wf_owner` owns tables, runs Alembic migrations (`MIGRATION_DATABASE_URL`), and owns `SECURITY DEFINER` functions (`auth_lookup_user`, `platform_create_tenant`, `platform_set_tenant_status`, `platform_delete_tenant`, `list_tenants`).
  - `wf_app` (`NOSUPERUSER`, `NOBYPASSRLS`, non-owner) is used by the FastAPI runtime and tests (`DATABASE_URL`).
  - `tenants` has RLS (`id = app.tenant_id`). `users`, `audit_logs`, `task_types`, `workflows`, and `workflow_versions` have `ENABLE` + `FORCE ROW LEVEL SECURITY` (`tenant_id = app.tenant_id`).
  - `audit_logs` is append-only for `wf_app` (`SELECT`, `INSERT` only).
- **Multi-Tenant Core (Phase 1)**:
  - `POST /auth/login`, `/platform/tenants/*`, `/tenant/settings/*`, `/users/*`, `/audit-logs`, and `log_audit(...)` in every write transaction.
- **Task Types & Workflows (Phase 2)**:
  - Admin CRUD for `/task-types` (`POST`, `GET`, `PATCH`, `DELETE`).
  - Pydantic v2 discriminated-union graph schema (`app/schemas/graph.py`) for `trigger`, `condition`, `webhook`, and `task` nodes.
  - `validate_graph(graph, tenant_lookup, strict)` (`app/engine/validator.py`) enforcing trigger rules, duplicate IDs, edge refs, cycles, handle rules, template `{{...}}` balance, and tenant-scoped `task_type_id` / `user_id` checks.
  - Workflow CRUD, draft save (`PUT /workflows/{id}/draft` with lenient validation + strict warnings), `POST /workflows/{id}/validate`, `POST /workflows/{id}/publish` (strict, supersedes previous published), `GET /workflows/{id}/versions`, `POST /workflows/{id}/rollback/{version_id}`, `POST /workflows/{id}/duplicate`, and `POST /workflows/{id}/archive`.
  - Partial unique index `uq_workflow_one_draft` enforces at most one `draft` version per workflow.
- **Tests (`pytest -v`)**:
  - 14 tests covering RLS isolation, auth, tenants, users, audit logs, validator rules (strict & lenient), workflow versioning, publish/rollback, duplicate, and cross-tenant 404s.

### Not Yet Implemented (Later Phases)
- Workflow runs, `node_executions`, `tasks` runtime tables, LangGraph execution engine, template resolution, and Task Node pause/resume.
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
