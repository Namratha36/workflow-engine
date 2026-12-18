# Workflow Engine (MINT Assignment)

Multi-tenant workflow engine built with FastAPI, SQLAlchemy 2.0 (async), Alembic, and PostgreSQL 16 with Row-Level Security (RLS).

## Current Status (Phase 3: Execution Engine — Condition + Webhook Nodes)

### What Works
- **PostgreSQL 16 RLS & Roles**:
  - `wf_owner` owns tables, runs Alembic migrations (`MIGRATION_DATABASE_URL`), and owns `SECURITY DEFINER` functions (`auth_lookup_user`, `platform_create_tenant`, `platform_set_tenant_status`, `platform_delete_tenant`, `list_tenants`, `list_incomplete_runs`).
  - `wf_app` (`NOSUPERUSER`, `NOBYPASSRLS`, non-owner) is used by the FastAPI runtime and tests (`DATABASE_URL`).
  - `tenants` has RLS (`id = app.tenant_id`). `users`, `audit_logs`, `task_types`, `workflows`, `workflow_versions`, `workflow_runs`, and `node_runs` have `ENABLE` + `FORCE ROW LEVEL SECURITY` (`tenant_id = app.tenant_id`).
  - `audit_logs` is append-only (`SELECT`, `INSERT` only); `workflow_runs` and `node_runs` allow `SELECT`, `INSERT`, `UPDATE` for `wf_app` (no `DELETE`; cascade via `platform_delete_tenant`).
- **Multi-Tenant Core & Workflows (Phases 1–2)**:
  - Auth, platform admin, tenant settings, users, audit logs, task types CRUD, graph schema, `validate_graph`, workflow CRUD/versioning/publish/rollback/duplicate.
- **Custom Execution Engine (Phase 3)**:
  - `template.py`: `resolve_template(value, context)` with `{{trigger.payload.*}}` / `{{nodes.*.output.*}}`, dotted list indexing, typed passthrough, and strict `TemplateError` on missing paths.
  - `conditions.py`: pure `evaluate(config, context)` for all 9 operators (`==`, `!=`, `>`, `>=`, `<`, `<=`, `contains`, `starts_with`, `is_empty`) with `AND`/`OR` and safe numeric coercion.
  - `state_machine.py`: enforced `WorkflowRun` transitions (`InvalidTransition` on illegal moves).
  - Node handlers: `trigger`, `condition`, `webhook` (`httpx.AsyncClient`, retries with backoff, `on_failure=halt|branch`, DNS-resolving SSRF guard, injectable transport), and `task` stub (`NotImplementedError("Task node arrives in Phase 4")`).
  - `executor.py` + `service.py` + `recovery.py`: per-node DB commits, `MAX_STEPS` guard, `ON CONFLICT` idempotency, background task tracking, and FastAPI lifespan crash recovery via `list_incomplete_runs()`.
  - Temporary `POST /workflows/{id}/test-run` endpoint (audited).
- **Tests (`pytest -v`)**:
  - 20 tests covering Phases 1–3 (RLS, auth, validator, workflows, templates, conditions, state machine, webhook MockTransport + SSRF, branching, `MAX_STEPS`, idempotency, crash recovery).

### Not Yet Implemented (Later Phases)
- Task Node execution, pause/resume API, and `tasks` table (Phase 4).
- Public webhook trigger endpoint, run history/detail APIs, and AI workflow builder (LangGraph) + React/React Flow frontend.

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
