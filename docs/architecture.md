# Multi-Tenant Workflow Engine — Architecture Document

## 1. System Architecture

### 1.1 System Context & Isolation Boundaries

The platform is a multi-tenant workflow automation engine built with **React + Vite + TypeScript + React Flow** on the frontend, **FastAPI + SQLAlchemy 2.0 (async `asyncpg`)** on the backend, **PostgreSQL 16** with Row-Level Security (RLS), a **custom persistent execution engine**, and a **LangGraph AI workflow assistant**.

![System Context Diagram](diagrams/system-context.png)

| Boundary | Transport & Format | Tenant Isolation Enforcement |
| :--- | :--- | :--- |
| **Frontend → FastAPI** | HTTP/JSON via Vite `/api` proxy | `Authorization: Bearer <JWT>` containing `user_id`, `tenant_id`, `role`, `exp`. UI never sends `tenant_id` in request bodies on authed routes. |
| **External Callers → `/hooks/{token}`** | HTTP/JSON + optional/required `X-Signature` | Public `webhook_token` resolved via `SECURITY DEFINER` function `trigger_lookup(token)`. Rate-limited per `tenant_id`. |
| **FastAPI → PostgreSQL 16** | `asyncpg` via `wf_app` role | `get_authed_session` opens a transaction, runs `SELECT set_config('app.tenant_id', :tid, true)`, verifies `tenants.status = 'active'` and `users.is_active`. |
| **Engine → PostgreSQL 16** | `asyncpg` via `tenant_session(tid)` | Each node commit opens a fresh transaction with `SET LOCAL app.tenant_id` so background/recovery tasks obey RLS. |
| **Engine → External Webhooks** | `httpx.AsyncClient` | DNS-resolving SSRF guard blocks `localhost`, loopback, private, and link-local IPs unless `ALLOW_PRIVATE_WEBHOOKS=true`. |
| **AI Agent → LLM Provider** | LangChain structured output | `build_tenant_context(session)` runs inside the RLS-scoped session and exposes only `task_types` and active `users`. |

### 1.2 Execution Engine State Machine

Every `WorkflowRun` transitions strictly through `transition_run_status(current, target)` in `backend/app/engine/state_machine.py`. Illegal transitions raise `InvalidTransition`.

![Execution Engine State Machine](diagrams/state-machine.png)

| From State | Allowed Target States | Trigger / Mechanism |
| :--- | :--- | :--- |
| `pending` | `running` | `execute_run()` loads the pinned `WorkflowVersion`, sets `started_at`, initializes `context`. |
| `running` | `paused`, `success`, `failed` | `paused`: Task node creates `Task` + `Notification` and exits the loop.<br>`success`: Terminal node has no outgoing edge for `result.handle`.<br>`failed`: Node error with `on_failure="halt"`, missing target node, or `MAX_STEPS` exceeded. |
| `paused` | `running`, `failed` | `running`: `POST /tasks/{id}/complete` or `/reject` calls `resume_run()`, committing `node_run`, `context`, and `current_node_id = next_edge.target` before scheduling `execute_run()`.<br>`failed`: `POST /tasks/{id}/reject` when no `failure` edge exists (`"task rejected, no failure branch"`). |
| `success`, `failed` | *(terminal)* | No further transitions permitted. |

`NodeRun.status` records per-step execution: `running`, `success`, `failed`, `paused` (and `skipped` in schema). On FastAPI startup (`lifespan`), `recover_incomplete_runs()` queries `list_incomplete_runs()` (`SECURITY DEFINER`) for `status = 'running'` across active tenants and re-schedules `execute_run(run_id, tenant_id)` from `current_node_id`.

### 1.3 Core Runtime API Contract

#### `POST /hooks/{webhook_token}?mode=sync|async` (default `async`)
- **Auth**: None (public `webhook_token`). Optional/required `X-Signature: sha256=<hex>` (HMAC-SHA256 of raw body using `tenants.webhook_signing_secret`), optional `Idempotency-Key` (max 255 chars).
- **Request Body**: JSON object (`{...}`), max `1,048,576` bytes (empty body treated as `{}`).
- **Success Responses**:
  - `200 OK` (sync finished): `{"run_id": "uuid", "status": "success|failed", "output": {...}, "error": null}`
  - `200 OK` (idempotent duplicate): `{"run_id": "uuid", "status": "...", "deduplicated": true, "output": null, "error": null}`
  - `202 Accepted` (async, paused, or sync timeout): `{"run_id": "uuid", "status": "pending|running|paused", "status_url": "/hooks/runs/{run_id}?token=..."}`
- **Error Responses**:
  - `401`: `{"error": "signature_required"}` or `{"error": "invalid_signature"}`
  - `403`: `{"error": "tenant_suspended"}`
  - `404`: `{"error": "not_found"}`
  - `409`: `{"error": "workflow_not_published"}`
  - `413`: `{"error": "payload_too_large"}`
  - `422`: `{"error": "invalid_payload"}` or `{"error": "invalid_idempotency_key"}`
  - `429`: `{"error": "rate_limited"}` (with `Retry-After` header in seconds)

#### `POST /tasks/{task_id}/complete`
- **Auth**: `Authorization: Bearer <jwt>` (must match `task.assignee_id`, else `403`).
- **Request Body**: `{"form_data": {"amount": 500, "decision": "approve"}}`
- **Success Response**: `200 OK` returning `TaskOut` (`status: "completed"`) after `SELECT ... FOR UPDATE` locks the task, `resume_run()` commits the next node, and `start_async()` is scheduled.
- **Error Responses**:
  - `401`: `{"detail": "Missing authentication token"}` or `{"detail": "Invalid or expired token"}`
  - `403`: `{"detail": "Only the assignee can complete this task"}` (or inactive tenant/user)
  - `404`: `{"detail": "Task not found"}`
  - `409`: `{"detail": "Task is already 'completed'"}` (double-submit safe)
  - `422`: `{"detail": {"errors": {"amount": "Expected a numeric value."}}}`

#### `GET /runs/{run_id}` (Authed) & `GET /hooks/runs/{run_id}?token={webhook_token}` (Public)
- **`GET /runs/{run_id}`**: Requires `Authorization: Bearer <jwt>`. Returns `200 OK` with `WorkflowRunOut` (`id`, `status`, `mode`, `input_payload`, `context`, `output`, `error`, `current_node_id`, `started_at`, `finished_at`, `node_runs` ordered by `started_at asc`).
  - **Errors**: `401` (`{"detail": "Missing authentication token"}` / `{"detail": "Invalid or expired token"}`), `403` (`{"detail": "Tenant is suspended or inactive"}`), `404` (`{"detail": "Run not found"}`, including cross-tenant).
- **`GET /hooks/runs/{run_id}?token=...`**: Public, scoped to the workflow owning `token`.
  - **Errors**: `404` (`{"error": "not_found"}` when token is unknown or `run_id` belongs to another workflow).
  - **Success (`200 OK`)**:
  ```json
  {
    "run_id": "uuid",
    "status": "success",
    "input_payload": {"amount": 2500},
    "output": {"status_code": 200, "body": {"ok": true}},
    "error": null,
    "started_at": "2026-12-20T07:00:00+00:00",
    "finished_at": "2026-12-20T07:00:01+00:00"
  }
  ```

### 1.4 AI Agent Design (`backend/app/ai/`)

![AI Agent Flow](diagrams/ai-flow.png)

- **Tenant Context (`context.py`)**: `build_tenant_context(session)` runs inside the user's RLS-scoped session and returns **only** `task_types` (`id`, `name`, `field_schema`) and active `users` (`id`, `name`, `email`, `role`). It never exposes `password_hash`, inactive users, run data, or other tenants.
- **LangGraph Flow (`graph.py`)**: `StateGraph` with nodes `analyze -> generate -> validate`. `analyze` uses `AnalyzeResult` (asks up to 4 clarifying questions when ambiguous, but infers single-user/single-task-type/POST defaults). `generate` uses `GeneratedWorkflowLLM` (flat, union-free schema compatible with Gemini), converts to strict `GeneratedWorkflow`, and assigns a layered left-to-right layout (`250px` horizontal gaps) in `layout.py`. `validate` runs `validate_graph(..., strict=True)` and retries `generate` up to 2 times with the error list.
- **Safety & Draft-Only Acceptance**: Prompt-injection rules instruct the LLM to treat user text strictly as data. Message length (`<= 4000` chars), conversation length (`<= 30` messages), per-conversation `asyncio.Lock`, and `60s` timeout (`502 {"error": "ai_unavailable"}` with rollback) are enforced. `POST /ai/conversations/{id}/accept` re-validates strictly (`422` on error) and creates a **draft** workflow (`current_published_version_id = NULL`, never published).

---

## 2. Database Architecture

### 2.1 Entity-Relationship Diagram

![ER Diagram](diagrams/er-diagram.png)

### 2.2 Table Schemas (Migrations 0003-0008)

#### `tenants`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` **TENANT** | `uuid` | NO | `gen_random_uuid()` | — | PK |
| `name` | `text` | NO | — | — | — |
| `slug` | `text` | NO | — | — | UNIQUE tenants_slug_key |
| `status` | `text` | NO | `'active'` | — | — |
| `timezone` | `text` | NO | `'UTC'` | — | — |
| `webhook_signing_secret` | `text` | NO | — | — | — |
| `rate_limit_per_min` | `integer` | NO | `60` | — | — |
| `created_at` | `timestamptz` | NO | `now()` | — | — |
| `require_signature` | `boolean` | NO | `false` | — | — |
RLS: policy `tenants_self_isolation`, ENABLE=yes, FORCE=no | `wf_app` grants: `SELECT, UPDATE`.

#### `users`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; UNIQUE users_tenant_id_email_key |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | UNIQUE users_tenant_id_email_key |
| `email` | `text` | NO | — | — | UNIQUE users_tenant_id_email_key |
| `name` | `text` | NO | — | — | — |
| `role` | `text` | NO | `'member'` | — | — |
| `is_active` | `boolean` | NO | `true` | — | — |
| `password_hash` | `text` | NO | — | — | — |
| `created_at` | `timestamptz` | NO | `now()` | — | — |
RLS: policy `users_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `DELETE, INSERT, SELECT, UPDATE`.

#### `audit_logs`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; IDX ix_audit_logs_tenant_action; IDX ix_audit_logs_tenant_created; IDX ix_audit_logs_tenant_user |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | IDX ix_audit_logs_tenant_action; IDX ix_audit_logs_tenant_created; IDX ix_audit_logs_tenant_user |
| `user_id` | `uuid` | YES | — | `users.id` (SET NULL) | IDX ix_audit_logs_tenant_user |
| `action` | `text` | NO | — | — | IDX ix_audit_logs_tenant_action |
| `resource_type` | `text` | NO | — | — | — |
| `resource_id` | `text` | YES | — | — | — |
| `details` | `jsonb` | NO | `'{}'` | — | — |
| `created_at` | `timestamptz` | NO | `now()` | — | IDX ix_audit_logs_tenant_created |
RLS: policy `audit_logs_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `INSERT, SELECT`.

#### `task_types`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; UNIQUE task_types_tenant_id_name_key |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | UNIQUE task_types_tenant_id_name_key |
| `name` | `text` | NO | — | — | UNIQUE task_types_tenant_id_name_key |
| `field_schema` | `jsonb` | NO | `'[]'` | — | — |
| `created_at` | `timestamptz` | NO | `now()` | — | — |
RLS: policy `task_types_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `DELETE, INSERT, SELECT, UPDATE`.

#### `workflows`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | — |
| `name` | `text` | NO | — | — | — |
| `status` | `text` | NO | `'active'` | — | — |
| `current_published_version_id` | `uuid` | YES | — | `workflow_versions.id` (SET NULL) | — |
| `webhook_token` | `text` | NO | — | — | UNIQUE workflows_webhook_token_key |
| `created_by` | `uuid` | YES | — | `users.id` (SET NULL) | — |
| `created_at` | `timestamptz` | NO | `now()` | — | — |
| `updated_at` | `timestamptz` | NO | `now()` | — | — |
RLS: policy `workflows_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `DELETE, INSERT, SELECT, UPDATE`.

#### `workflow_versions`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; UNIQUE uq_workflow_one_draft WHERE (state = 'draft'::text); UNIQUE workflow_versions_workflow_id_version_number_key |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | — |
| `workflow_id` | `uuid` | NO | — | `workflows.id` (CASCADE) | UNIQUE uq_workflow_one_draft WHERE (state = 'draft'::text); UNIQUE workflow_versions_workflow_id_version_number_key |
| `version_number` | `integer` | NO | — | — | UNIQUE workflow_versions_workflow_id_version_number_key |
| `state` | `text` | NO | — | — | UNIQUE uq_workflow_one_draft WHERE (state = 'draft'::text) |
| `graph` | `jsonb` | NO | — | — | — |
| `published_at` | `timestamptz` | YES | — | — | — |
| `created_by` | `uuid` | YES | — | `users.id` (SET NULL) | — |
| `created_at` | `timestamptz` | NO | `now()` | — | — |
RLS: policy `workflow_versions_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `DELETE, INSERT, SELECT, UPDATE`.

#### `workflow_runs`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; IDX ix_workflow_runs_tenant_status; IDX ix_workflow_runs_tenant_wf_created; UNIQUE uq_workflow_runs_idempotency WHERE (idempotency_key IS NOT NULL) |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | IDX ix_workflow_runs_tenant_status; IDX ix_workflow_runs_tenant_wf_created; UNIQUE uq_workflow_runs_idempotency WHERE (idempotency_key IS NOT NULL) |
| `workflow_id` | `uuid` | NO | — | `workflows.id` (CASCADE) | IDX ix_workflow_runs_tenant_wf_created; UNIQUE uq_workflow_runs_idempotency WHERE (idempotency_key IS NOT NULL) |
| `version_id` | `uuid` | NO | — | `workflow_versions.id` (CASCADE) | — |
| `status` | `text` | NO | `'pending'` | — | IDX ix_workflow_runs_tenant_status |
| `mode` | `text` | NO | `'sync'` | — | — |
| `idempotency_key` | `text` | YES | — | — | UNIQUE uq_workflow_runs_idempotency WHERE (idempotency_key IS NOT NULL) |
| `input_payload` | `jsonb` | NO | `'{}'` | — | — |
| `context` | `jsonb` | NO | `'{}'` | — | — |
| `output` | `jsonb` | YES | — | — | — |
| `error` | `text` | YES | — | — | — |
| `current_node_id` | `text` | YES | — | — | — |
| `started_at` | `timestamptz` | YES | — | — | — |
| `finished_at` | `timestamptz` | YES | — | — | — |
| `created_at` | `timestamptz` | NO | `now()` | — | IDX ix_workflow_runs_tenant_wf_created |
RLS: policy `workflow_runs_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `INSERT, SELECT, UPDATE`.

#### `node_runs`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; IDX ix_node_runs_run_started; IDX ix_node_runs_tenant_run |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | IDX ix_node_runs_tenant_run |
| `run_id` | `uuid` | NO | — | `workflow_runs.id` (CASCADE) | IDX ix_node_runs_run_started; IDX ix_node_runs_tenant_run |
| `node_id` | `text` | NO | — | — | — |
| `node_type` | `text` | NO | — | — | — |
| `status` | `text` | NO | — | — | — |
| `input` | `jsonb` | YES | — | — | — |
| `output` | `jsonb` | YES | — | — | — |
| `error` | `text` | YES | — | — | — |
| `attempt` | `integer` | NO | `1` | — | — |
| `started_at` | `timestamptz` | NO | `now()` | — | IDX ix_node_runs_run_started |
| `finished_at` | `timestamptz` | YES | — | — | — |
RLS: policy `node_runs_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `INSERT, SELECT, UPDATE`.

#### `tasks`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; IDX ix_tasks_tenant_assignee_status; IDX ix_tasks_tenant_run; UNIQUE uq_tasks_active_per_node WHERE (status = ANY (ARRAY['pending'::text, 'reassign_needed'::text])) |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | IDX ix_tasks_tenant_assignee_status; IDX ix_tasks_tenant_run |
| `run_id` | `uuid` | NO | — | `workflow_runs.id` (CASCADE) | IDX ix_tasks_tenant_run; UNIQUE uq_tasks_active_per_node WHERE (status = ANY (ARRAY['pending'::text, 'reassign_needed'::text])) |
| `node_run_id` | `uuid` | NO | — | `node_runs.id` (CASCADE) | — |
| `node_id` | `text` | NO | — | — | UNIQUE uq_tasks_active_per_node WHERE (status = ANY (ARRAY['pending'::text, 'reassign_needed'::text])) |
| `task_type_id` | `uuid` | NO | — | `task_types.id` (CASCADE) | — |
| `assignee_id` | `uuid` | NO | — | `users.id` (CASCADE) | IDX ix_tasks_tenant_assignee_status |
| `title` | `text` | NO | — | — | — |
| `form_defaults` | `jsonb` | NO | `'{}'` | — | — |
| `form_data` | `jsonb` | YES | — | — | — |
| `status` | `text` | NO | `'pending'` | — | IDX ix_tasks_tenant_assignee_status; UNIQUE uq_tasks_active_per_node WHERE (status = ANY (ARRAY['pending'::text, 'reassign_needed'::text])) |
| `rejection_reason` | `text` | YES | — | — | — |
| `created_at` | `timestamptz` | NO | `now()` | — | — |
| `completed_at` | `timestamptz` | YES | — | — | — |
| `completed_by` | `uuid` | YES | — | `users.id` (SET NULL) | — |
RLS: policy `tasks_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `INSERT, SELECT, UPDATE`.

#### `notifications`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; IDX ix_notifications_tenant_user_read_created |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | IDX ix_notifications_tenant_user_read_created |
| `user_id` | `uuid` | NO | — | `users.id` (CASCADE) | IDX ix_notifications_tenant_user_read_created |
| `task_id` | `uuid` | YES | — | `tasks.id` (CASCADE) | — |
| `message` | `text` | NO | — | — | — |
| `link` | `text` | NO | — | — | — |
| `read` | `boolean` | NO | `false` | — | IDX ix_notifications_tenant_user_read_created |
| `created_at` | `timestamptz` | NO | `now()` | — | IDX ix_notifications_tenant_user_read_created |
RLS: policy `notifications_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `INSERT, SELECT, UPDATE`.

#### `ai_conversations`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; IDX ix_ai_conversations_tenant_user_created |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | IDX ix_ai_conversations_tenant_user_created |
| `user_id` | `uuid` | NO | — | `users.id` (CASCADE) | IDX ix_ai_conversations_tenant_user_created |
| `title` | `text` | NO | `'New Workflow Chat'` | — | — |
| `status` | `text` | NO | `'active'` | — | — |
| `current_graph` | `jsonb` | YES | — | — | — |
| `workflow_id` | `uuid` | YES | — | `workflows.id` (SET NULL) | — |
| `created_at` | `timestamptz` | NO | `now()` | — | IDX ix_ai_conversations_tenant_user_created |
| `updated_at` | `timestamptz` | NO | `now()` | — | — |
RLS: policy `ai_conversations_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `DELETE, INSERT, SELECT, UPDATE`.

#### `ai_messages`
| Column | Type | Null | Default | FK -> | Index / Constraint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `uuid` | NO | `gen_random_uuid()` | — | PK; IDX ix_ai_messages_conversation_created |
| `tenant_id` **TENANT** | `uuid` | NO | — | `tenants.id` (CASCADE) | — |
| `conversation_id` | `uuid` | NO | — | `ai_conversations.id` (CASCADE) | IDX ix_ai_messages_conversation_created |
| `role` | `text` | NO | — | — | — |
| `type` | `text` | NO | — | — | — |
| `content` | `jsonb` | NO | `'{}'` | — | — |
| `created_at` | `timestamptz` | NO | `now()` | — | IDX ix_ai_messages_conversation_created |
RLS: policy `ai_messages_tenant_isolation`, ENABLE=yes, FORCE=yes | `wf_app` grants: `DELETE, INSERT, SELECT, UPDATE`.

### 2.3 Multi-Tenancy Enforcement (Postgres RLS)

Two database roles are initialized in `backend/scripts/init.sql`: `wf_owner` (owns all tables, views, and `SECURITY DEFINER` functions; used only by Alembic) and `wf_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`; used by FastAPI and `pytest`). Every tenant-scoped table applies:

```sql
ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <table> FORCE ROW LEVEL SECURITY;
CREATE POLICY <table>_tenant_isolation ON <table>
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
```

When `app.tenant_id` is unset or empty, `NULLIF(..., '')` returns `NULL`, and `tenant_id = NULL` evaluates to `UNKNOWN` (falsy), so queries return **zero rows** (fail-safe). On the application side, `tenant_session()` (`backend/app/db/session.py`) executes `SELECT set_config('app.tenant_id', :tid, true)` inside the transaction (`is_local = true`). Pre-tenant operations (`auth_lookup_user`, `platform_create_tenant`, `platform_set_tenant_status`, `platform_delete_tenant`, `list_tenants`, `list_incomplete_runs`, `trigger_lookup`) run as `SECURITY DEFINER` functions owned by `wf_owner` with `SET search_path = public, pg_temp` and `EXECUTE` granted only to `wf_app`.

This is proven in `backend/tests/test_rls_isolation.py` by `test_cross_tenant_user_read_blocked`, `test_no_tenant_session_returns_zero_rows`, `test_wrong_tenant_id_insert_rejected`, and `test_audit_logs_cannot_be_updated_or_deleted_by_wf_app`.

### 2.4 Indexing Strategy (`workflow_runs` & `node_runs`)

| Index | Definition | Purpose & Rationale |
| :--- | :--- | :--- |
| `uq_workflow_runs_idempotency` | `UNIQUE (tenant_id, workflow_id, idempotency_key) WHERE idempotency_key IS NOT NULL` | Enforces concurrent-safe `INSERT ... ON CONFLICT DO NOTHING` deduplication without indexing unkeyed runs. |
| `ix_workflow_runs_tenant_wf_created` | `(tenant_id, workflow_id, created_at DESC)` | Leading `tenant_id` aligns with the RLS filter; `created_at DESC` serves cursor-paginated `GET /runs` without sorting. |
| `ix_workflow_runs_tenant_status` | `(tenant_id, status)` | Accelerates status-filtered run queries and `list_incomplete_runs()` (`WHERE status = 'running'`). |
| `ix_node_runs_run_started` | `(run_id, started_at)` | Serves chronological step timeline queries in `GET /runs/{run_id}` without a sort step. |
| `ix_node_runs_tenant_run` | `(tenant_id, run_id)` | Optimizes tenant-scoped `node_runs` lookups under RLS as the table grows. |

---

## 3. Code Architecture

### 3.1 Repository Structure

```text
workflow-engine/
├── .env.example                # Env variable template
├── backend/
│   ├── alembic/versions/       # Migrations 0001..0008 (wf_owner)
│   ├── app/
│   │   ├── api/                # FastAPI routers
│   │   ├── core/               # Settings, JWT, rate limiter
│   │   ├── db/                 # Base, asyncpg, tenant_session
│   │   ├── engine/             # Executor, validator, nodes/
│   │   ├── models/             # SQLAlchemy 2.0 ORM models
│   │   ├── schemas/            # Pydantic v2 & graph schemas
│   │   ├── services/           # Audit log & task form validator
│   │   └── ai/                 # LangGraph agent, layout, FakeLLM
│   ├── scripts/                # init.sql, ai_smoke.py, doc scripts
│   ├── tests/                  # 29-test pytest suite (wf_app)
│   └── seed.py                 # Idempotent seeder (--reset)
├── frontend/src/               # React + TS + React Flow UI
├── docs/                       # API contract, AI design, PDF, diagrams
└── scripts/make_zip.ps1        # Clean submission packager
```

### 3.2 Execution Engine Core Loop (`backend/app/engine/executor.py`)

`execute_run(run_id, tenant_id)` runs up to `settings.max_steps` (default `100`) iterations. Every node executes in three distinct phases so DB locks are never held during outbound HTTP calls and state survives process crashes:

```python
for _ in range(settings.max_steps):
    node = node_map[current_node_id]
    # 1. Commit node_run(running) + current_node_id before executing
    async with tenant_session(tenant_id) as session: ...
    # 2. Execute handler outside DB transaction (trigger, condition, webhook, task)
    result = await handler(node, context, runtime_opts)
    # 3. Persist node_run result, update run.context, and advance or stop
    async with tenant_session(tenant_id) as session:
        ...
        if result.status == "failed" and result.handle == "halt": ...; return
        if result.status == "paused": ...; return
        next_id = _find_next_node(graph.edges, node.id, result.handle)
        if next_id is None:
            run.status = transition_run_status(run.status, "success"); return
        run.current_node_id = next_id
        current_node_id = next_id
```

### 3.3 Tenant Context Propagation

![Tenant Context Propagation](diagrams/tenant-propagation.png)

Authenticated routes use `get_authed_session`, which decodes the JWT, opens `tenant_session(current_user.tenant_id)`, verifies `tenants.status == 'active'` (`403` otherwise) and `users.is_active`, and yields the session. Background tasks (`start_async`) and startup recovery (`recover_incomplete_runs`) accept `(run_id, tenant_id)` and open fresh `tenant_session(tenant_id)` transactions for each step.

### 3.4 AI Agent Integration

The agent uses **LangGraph** (`langgraph.graph.StateGraph`) + `langchain-core` + `langchain-google-genai` (with optional `langchain-anthropic`/`langchain-openai` extras). `build_tenant_context(session)` injects only `task_types` and active `users` into the system prompt. Setting `AI_MOCK=true` returns `FakeLLM`, enabling deterministic clarification, generation, modification, and `FAKE_LLM_INVALID=true` retry testing with zero network calls.

---

## 4. Design Decisions & Trade-offs

### 4.1 Database Isolation
- **What I chose**: A single shared PostgreSQL schema with `ENABLE` + `FORCE ROW LEVEL SECURITY` on every tenant table, accessed by the `wf_app` role (`NOSUPERUSER`, `NOBYPASSRLS`, non-owner) with `SET LOCAL app.tenant_id` set per transaction.
- **Alternative considered**: Schema-per-tenant or database-per-tenant isolation.
- **Why I chose it**: One shared schema keeps Alembic migrations linear, avoids connection-pool fragmentation across hundreds of tenants, and enforces fail-safe zero-row isolation inside the database engine even if application filters are forgotten.
- **Accepted cost**: Pre-tenant operations (`auth_lookup_user`, `trigger_lookup`, `platform_*`) cannot pass RLS directly and must be encapsulated in `SECURITY DEFINER` functions owned by `wf_owner` with pinned `search_path`.

### 4.2 Execution Persistence Model
- **What I chose**: Commit `workflow_runs` and `node_runs` state to PostgreSQL after every node execution inside `execute_run()`, paired with `recover_incomplete_runs()` on startup.
- **Alternative considered**: In-memory execution with an external message queue, or a Temporal-style event-sourced workflow engine.
- **Why I chose it**: Committing per node makes run state immediately queryable via standard SQL for UI polling and debugging without operating a separate orchestrator cluster. On process restart, `list_incomplete_runs()` finds runs still in `status = 'running'` and re-runs `current_node_id` cleanly.
- **Accepted cost**: Each node step incurs two short DB transactions, and webhook nodes are **at-least-once**: if the process crashes while a node is `running`, startup recovery re-executes that node from the start, so downstream webhook endpoints should tolerate repeated deliveries.

### 4.3 Task Node Pause and Resume
- **What I chose**: When `handle_task` creates a `Task` and `Notification`, it marks `node_run` and `workflow_run` as `paused` and exits the `execute_run()` loop; `POST /tasks/{id}/complete` (or `/reject`) locks the task with `SELECT ... FOR UPDATE`, commits the next `current_node_id` in one transaction via `resume_run()`, and schedules `execute_run()`.
- **Alternative considered**: Keeping a coroutine or worker thread blocked/polling in memory while waiting for human input.
- **Why I chose it**: Human tasks can remain open for hours or days; persisting `paused` state frees all memory and survives server restarts without losing progress, while row locking prevents double-submission races.
- **Accepted cost**: Resumption requires coordinating the `resume_run()` transaction commit with background task scheduling (and relies on startup recovery if the process dies immediately after the commit).

### 4.4 Structured Output Validation for AI Workflows
- **What I chose**: Two-stage validation using a flat, union-free `GeneratedWorkflowLLM` Pydantic schema for `llm.with_structured_output()`, converted to strict `GeneratedWorkflow` and checked by `validate_graph(..., strict=True)` with up to 2 automated retries, and saving accepted workflows as drafts only.
- **Alternative considered**: Free-form JSON parsing from the LLM or trusting model-generated graphs without strict tenant validation.
- **Why I chose it**: Gemini's structured-output API rejects union (`anyOf`) and open `additionalProperties` JSON schemas, so flattening the LLM schema prevents 400 errors while keeping strict graph, handle, cycle, and tenant-ID checks intact. Bounded retries let the model self-correct missing edges before returning errors to the user.
- **Accepted cost**: Failed generations can take up to 3 LLM round-trips (`analyze` + `generate` + 2 retries), and users must still review and explicitly publish accepted drafts in the builder.

### Known Limitations & Next Steps

- **In-process async execution & rate limiting**: `start_async()` uses `asyncio.create_task` and `InMemorySlidingWindowRateLimiter` uses an in-memory `dict`. Multi-worker deployments should swap `RateLimiter` for Redis/Postgres and offload `execute_run` to a durable worker queue.
- **Stubbed integrations**: Task assignment emails log `[EMAIL STUB]` rather than calling an SMTP/SES provider, and `file_upload` task fields store string references (filename/URL) rather than binary object-store uploads.
