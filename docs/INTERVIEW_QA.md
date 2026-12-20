# Interview Q&A Reference (25 Questions)

1. **Why Postgres RLS instead of schema-per-tenant or database-per-tenant?**
   One shared schema keeps Alembic migrations linear (`backend/alembic/versions/0001..0008`) and avoids per-tenant connection pools. Postgres `ENABLE` + `FORCE ROW LEVEL SECURITY` enforces isolation inside the DB engine (`wf_app` has `NOSUPERUSER`, `NOBYPASSRLS`, and owns zero tables).

2. **How does a query without `app.tenant_id` fail safe instead of returning all rows?**
   Every policy uses `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid`. When `app.tenant_id` is unset or empty, `NULLIF` returns `NULL`, and `tenant_id = NULL` evaluates to `UNKNOWN` (falsy), returning 0 rows. Proven in `backend/tests/test_rls_isolation.py::test_no_tenant_session_returns_zero_rows`.

3. **How do pre-tenant endpoints (login, public webhook, startup recovery) work with RLS?**
   They call `SECURITY DEFINER` functions owned by `wf_owner` with `SET search_path = public, pg_temp` and `EXECUTE` granted only to `wf_app`: `auth_lookup_user`, `trigger_lookup`, `list_incomplete_runs`, and `platform_*` (`0003`, `0005`, `0007`).

4. **Why separate `wf_owner` and `wf_app` roles?**
   In PostgreSQL, table owners and superusers bypass RLS unless `FORCE ROW LEVEL SECURITY` is set—and even with `FORCE`, keeping `wf_app` non-owner (`backend/scripts/init.sql`) ensures the runtime can never alter schemas, drop policies, or `UPDATE`/`DELETE` append-only `audit_logs`.

5. **How is `audit_logs` protected from tampering?**
   Migration `0003_multi_tenant_core.py` revokes all privileges and grants only `SELECT, INSERT` on `audit_logs` to `wf_app`. `log_audit()` (`backend/app/services/audit.py`) writes inside the same transaction as every write endpoint.

6. **How does the custom execution engine persist state?**
   `execute_run()` (`backend/app/engine/executor.py`) opens a fresh `tenant_session(tenant_id)` before and after each node: first committing `node_run(running)` and `current_node_id`, executing the handler outside DB locks, then committing `node_run` output/status, `run.context`, and the next `current_node_id`.

7. **How do Task Node pause and resume survive a server restart?**
   `handle_task()` (`backend/app/engine/nodes/task.py`) creates the `Task` and `Notification`, sets `node_run` and `workflow_run` to `paused`, and exits `execute_run()`. No coroutine stays blocked. On `POST /tasks/{id}/complete` (`backend/app/api/tasks.py`), `resume_run()` (`backend/app/engine/resume.py`) commits `status='running'` and `current_node_id = next_edge.target` in one transaction before calling `start_async()`.

8. **What happens if the process crashes right after `resume_run()` commits or mid-node?**
   On FastAPI startup (`lifespan` in `backend/app/main.py`), `recover_incomplete_runs()` (`backend/app/engine/recovery.py`) queries `list_incomplete_runs()` for `status = 'running'` across active tenants and calls `start_async(run_id, tenant_id)`, re-executing `current_node_id`.

9. **Are webhook nodes exactly-once or at-least-once?**
   At-least-once: if the process crashes while a webhook `node_run` is `running`, recovery re-runs that node from the start, so downstream webhook receivers should be idempotent.

10. **How is `Idempotency-Key` deduplication made safe under concurrency?**
    `create_run()` (`backend/app/engine/service.py`) uses `INSERT ... ON CONFLICT DO NOTHING` against the partial unique index `uq_workflow_runs_idempotency` on `(tenant_id, workflow_id, idempotency_key) WHERE idempotency_key IS NOT NULL`, then `SELECT`s the existing row. Proven with 20 concurrent requests in `test_hooks_and_runs.py` and `test_engine_execution.py`.

11. **How are double-submits on `/tasks/{id}/complete` prevented?**
    `complete_task()` and `reject_task()` (`backend/app/api/tasks.py`) lock the task row with `SELECT ... FOR UPDATE`, verify `task.status == 'pending'` (returning `409 Conflict` otherwise), and lock the `WorkflowRun` row before calling `resume_run()`.

12. **How does template resolution work and what happens on missing variables?**
    `resolve_template()` (`backend/app/engine/template.py`) resolves `{{trigger.payload.*}}` and `{{nodes.<id>.output.*}}` with dotted list indexing. A standalone `{{var}}` returns the raw typed value; missing paths raise `TemplateError` immediately instead of silently returning empty strings.

13. **How are condition expressions evaluated safely?**
    `evaluate()` (`backend/app/engine/conditions.py`) never uses `eval()`. It resolves operands via `resolve_template()`, supports 9 operators (`==`, `!=`, `>`, `>=`, `<`, `<=`, `contains`, `starts_with`, `is_empty`) with `AND`/`OR`, and safely coerces numeric strings (`ConditionError` on non-numeric).

14. **How does the SSRF guard on outbound webhooks work?**
    `validate_webhook_url()` (`backend/app/engine/nodes/webhook.py`) allows only `http`/`https`, blocks `localhost` hostnames, resolves DNS via `socket.getaddrinfo()`, and rejects private, loopback, link-local, multicast, or reserved IPs unless `ALLOW_PRIVATE_WEBHOOKS=true`.

15. **How does public webhook signature verification work?**
    If `tenants.require_signature` is `true` or `X-Signature` is sent, `trigger_webhook()` (`backend/app/api/hooks.py`) reads the raw body (capped at 1 MB -> `413`), computes `sha256=` + HMAC-SHA256 with `webhook_signing_secret`, and compares using `hmac.compare_digest()`.

16. **What is the limitation of the current rate limiter?**
    `InMemorySlidingWindowRateLimiter` (`backend/app/core/rate_limit.py`) is asyncio-safe within one process, but not shared across multiple workers. It sits behind a `RateLimiter` `Protocol` so it can be swapped for Redis or Postgres without changing `hooks.py`.

17. **Why build a custom engine instead of Temporal or Celery?**
    A custom Postgres-backed loop (`executor.py`) has zero external broker/cluster dependencies, keeps tenant RLS enforcement straightforward via `tenant_session()`, and supports synchronous webhook mode (`asyncio.wait_for(asyncio.shield(task))`) and human task pause/resume in ~180 lines.

18. **How is the AI agent prevented from leaking other tenants' data?**
    `build_tenant_context(session)` (`backend/app/ai/context.py`) runs inside the caller's RLS-scoped `AsyncSession` and returns only `task_types` (`id`, `name`, `field_schema`) and active `users` (`id`, `name`, `email`, `role`)—never `password_hash`, inactive users, runs, or other tenants.

19. **How are prompt injection and invented IDs handled in `/ai`?**
    `prompts.py` instructs the LLM to treat user messages strictly as workflow data. Even if the LLM ignores this and invents a `task_type_id` or `user_id`, `validate_graph(..., SessionTenantLookup(session), strict=True)` (`backend/app/engine/validator.py`) rejects it in the `validate` node and on `/accept` (`422`).

20. **Why does `app/ai/schemas.py` have `GeneratedWorkflowLLM` separate from `GeneratedWorkflow`?**
    Gemini's structured-output API rejects JSON schemas with `Union`/`anyOf` and open `dict` `additionalProperties`. `GeneratedWorkflowLLM` uses a flat, union-free schema for the LLM, then `to_generated_workflow()` converts and validates it with strict `GeneratedWorkflow` before `validate_graph()`.

21. **Can the AI agent publish a workflow directly?**
    No. `POST /ai/conversations/{id}/accept` (`backend/app/api/ai.py`) re-validates strictly (`422` if invalid), creates a `Workflow` with `current_published_version_id = None` and a `draft` `WorkflowVersion`, and logs `ai.workflow_accepted`. The user must review and publish in the builder.

22. **How does user deactivation affect in-flight tasks?**
    `POST /users/{id}/deactivate` (`backend/app/api/users.py`) sets `is_active = False`, transitions all of that user's `pending` tasks to `reassign_needed` in the same transaction, and creates a `Notification` for every active admin.

23. **How are workflow versions and rollbacks modeled?**
    `workflow_versions` (`backend/app/models/workflow.py`) enforces at most one `draft` per workflow via partial unique index `uq_workflow_one_draft`. Publishing supersedes the prior `published` version; `POST /workflows/{id}/rollback/{version_id}` (`backend/app/api/workflow_versions.py`) creates a **new** `published` version copying the target graph.

24. **What is not built / stubbed in the current system?**
    Task assignment emails log `[EMAIL STUB]` (`backend/app/engine/nodes/task.py`), `file_upload` fields store string references (`filename`/URL) rather than binary object storage, and async execution/rate limiting run in-process.

25. **How would you scale this and add real email notifications?**
    Swap `RateLimiter` for Redis, replace `start_async()` with a durable queue (e.g., Redis Streams / SQS / Celery) whose workers call `execute_run(run_id, tenant_id)`, and replace the `[EMAIL STUB]` logger in `handle_task()` with an async SES/SMTP client or an outbox table consumed by a background sender.
