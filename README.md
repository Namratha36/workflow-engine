# Workflow Engine (MINT Assignment)

Multi-tenant workflow engine built with FastAPI, SQLAlchemy 2.0 (async), Alembic, and PostgreSQL 16 with Row-Level Security (RLS).

## Current Status (Phase 4: Task Types, Task Node, Pause/Resume)

### What Works
- **PostgreSQL 16 RLS & Roles**:
  - `wf_owner` owns tables, runs Alembic migrations (`MIGRATION_DATABASE_URL`), and owns `SECURITY DEFINER` functions (`auth_lookup_user`, `platform_create_tenant`, `platform_set_tenant_status`, `platform_delete_tenant`, `list_tenants`, `list_incomplete_runs`).
  - `wf_app` (`NOSUPERUSER`, `NOBYPASSRLS`, non-owner) is used by the FastAPI runtime and tests (`DATABASE_URL`).
  - `tenants`, `users`, `audit_logs`, `task_types`, `workflows`, `workflow_versions`, `workflow_runs`, `node_runs`, `tasks`, and `notifications` all enforce RLS (`tenant_id = app.tenant_id`).
  - `tasks` and `notifications` grant `SELECT`, `INSERT`, `UPDATE` to `wf_app` (no `DELETE`; cascade via `platform_delete_tenant`).
- **Task Types & Form Validation (`app/schemas/task_type.py`, `app/services/task_form.py`)**:
  - 7 field types (`text`, `number`, `date`, `single_select`, `multi_select`, `file_upload`, `user_picker`), unique snake_case names, required options, default validation, and `409` delete protection if referenced by a workflow version or pending task.
- **Task Node & Pause/Resume (`app/engine/nodes/task.py`, `app/engine/resume.py`)**:
  - Resolves fixed or template assignees (UUID or email, active same-tenant), builds `form_defaults`, creates `Task` + `Notification` + email stub log, marks `node_run` & `workflow_run` as `paused`, and exits the executor loop cleanly.
  - `resume_run(...)` commits `node_run`, `run.context`, and next `current_node_id` in one transaction before scheduling `execute_run` (so crash recovery finishes runs if interrupted).
- **Task & Notification APIs**:
  - `/task-types` (`POST`, `GET`, `GET /{id}`, `PATCH`, `DELETE`), `/tasks/mine`, `/tasks`, `/tasks/{id}`, `/tasks/{id}/complete` (`SELECT ... FOR UPDATE`, 409 on double submit, 422 per-field errors), `/tasks/{id}/reject`, `/tasks/{id}/reassign`, `/notifications`, `/notifications/{id}/read`, `/notifications/read-all`.
  - User deactivation (`POST /users/{id}/deactivate`) marks pending tasks `reassign_needed` and notifies admins.
- **Tests (`pytest -v`)**:
  - 23 tests covering Phases 1–4.

### Not Yet Implemented (Later Phases)
- Public webhook trigger endpoint, run history/detail APIs, and AI workflow builder (LangGraph).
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
