# Live Interview Demo Script (18 Minutes)

**Pre-flight**: Run `.\scripts\demo_prep.ps1` and dot-source `.\scripts\demo_triggers.ps1` in a PowerShell window. Open `http://localhost:5173` in Browser 1 and a Private/Incognito window in Browser 2.

---

### 0:00 — Intro (30s)
- **Say**: "This is a multi-tenant workflow engine built with FastAPI, PostgreSQL 16 Row-Level Security, a custom persistent execution engine, React Flow, and a LangGraph AI assistant. Every authenticated request sets `app.tenant_id` locally inside its transaction, every node commits its state to Postgres so runs survive restarts, and human tasks pause the loop cleanly until resumed via API."
- **Fallback**: Keep it to 2 sentences and jump straight into `/platform`.

### 0:30 — Tenant Creation (`/platform` & `/admin/settings`)
- **Clicks & Typing**:
  1. Open `http://localhost:5173/platform`.
  2. Paste `PLATFORM_API_KEY` (`dev-platform-api-key`) into **Platform API Key**.
  3. Under **Create Tenant + First Admin**, enter:
     - **Tenant Name**: `Demo Co`
     - **slug**: `demo-co`
     - **Timezone**: `UTC`
     - **Admin Email**: `admin@demo-co.test`
     - **Admin Name**: `Demo Admin`
     - **Admin Password**: `Passw0rd!demo`
  4. Click **Create Tenant**. Note **Suspend** / **Delete** buttons on the row.
  5. Click **Go to Login**, sign in with `demo-co` / `admin@demo-co.test` / `Passw0rd!demo`.
  6. Open **Tenant Settings** (`/admin/settings`) in the sidebar to show `Timezone`, `Rate Limit`, `Require HMAC X-Signature`, and **Rotate Secret**.
- **Expected**: Tenant appears in table, login redirects to `/workflows`, settings load.
- **Say**: "Platform provisioning goes through `SECURITY DEFINER` functions owned by `wf_owner`, while the API runtime connects as `wf_app` which has `NOBYPASSRLS`. Each tenant has isolated rate limits, timezone, and a rotatable webhook signing secret."
- **Fallback**: If `demo-co` already exists, use `acme` / `admin@acme.test` / `Passw0rd!demo`.

### 2:00 — Task Type + Users (`/admin/task-types` & `/admin/users`)
- **Clicks & Typing**:
  1. Go to **Task Types** (`/admin/task-types`).
  2. Enter **Name**: `Demo Approval`.
  3. Click **+ Add Field** 3 times to add:
     - `amount` | `Amount` | `number` | `Required`
     - `decision` | `Decision` | `single_select` | `Required` | Options: `approve,reject`
     - `notes` | `Notes` | `text`
  4. Click **Create Task Type**.
  5. Go to **Users & Reassign** (`/admin/users`), create a member: `reviewer@demo-co.test`, `Demo Reviewer`, role `member`, password `Passw0rd!demo` -> click **Add User**.
- **Expected**: `Demo Approval` appears in Task Types; `Demo Reviewer` appears in Users.
- **Say**: "Task types define a typed JSON form schema (`number`, `single_select`, `text`, `date`, `multi_select`, `file_upload`, `user_picker`) validated by Pydantic on create and enforced per-field when a member submits a task."
- **Fallback**: Use seeded `acme` (`Payment Approval` + `alice@acme.test`).

### 4:00 — Manual Workflow Builder (`/workflows` -> `/workflows/:id`)
- **Clicks & Typing**:
  1. Go to **Workflows** (`/workflows`), type `Demo - Invoice Flow`, click **Create**.
  2. Drag `+ condition`, `+ webhook` (twice), and `+ task` from the left **Palette** onto the canvas.
  3. Click the Condition node -> set expression: `{{trigger.payload.amount}}` `>` `1000`.
  4. Click Webhook 1 -> `POST`, URL `https://httpbin.org/post`, Body `{"id":"{{trigger.payload.id}}","amount":"{{trigger.payload.amount}}"}`, `On Failure` = `branch`.
  5. Click Webhook 2 -> `POST`, URL `https://httpbin.org/post`, Body `{"fallback":true}`, `On Failure` = `halt`.
  6. Click Task node -> Task Type `Demo Approval`, Assignee Mode `fixed`, User `Demo Reviewer`, Title Template `Approve {{trigger.payload.id}}`.
  7. Connect `Trigger (default) -> Condition`, `Condition (true) -> Webhook 1`, `Webhook 1 (failure) -> Webhook 2`. Deliberately leave `Condition (false)` unconnected and click **Validate** -> red highlight + `UNCONNECTED_HANDLE` error.
  8. Connect `Condition (false) -> Task`. Click **Save Draft** -> **Validate** -> **Publish**.
  9. Click **Versions** to show `v1 (published)` and the **Rollback** button.
- **Expected**: `Validate` catches the missing `false` branch, then passes after connecting it; `Publish` creates `v1`.
- **Say**: "The builder uses React Flow with handle IDs matching the backend validator. Draft saves are lenient and return warnings, while Publish runs strict validation—catching unconnected branches, cycles, or invalid template syntax."
- **Fallback**: Open seeded `Acme Corp` -> `Invoice Routing` to show a pre-built published workflow.

### 8:00 — API Trigger (`scripts/demo_triggers.ps1`)
- **Commands** (click **Test** -> copy **Public Webhook URL** into `$WebhookUrl`):
  ```powershell
  . .\scripts\demo_triggers.ps1
  $WebhookUrl = "http://localhost:8000/hooks/<token>"
  Trigger-Sync -Url $WebhookUrl -Amount 5000 -Id "inv-5000"
  Trigger-Async -Url $WebhookUrl -Amount 2500 -Id "inv-2500"
  Trigger-Idempotent -Url $WebhookUrl
  Trigger-InvalidPayload -Url $WebhookUrl
  ```
  *(Optional rate-limit demo: `Trigger-RateLimit -Url $WebhookUrl -AdminJwt $jwt` -> shows `HTTP 429` + `Retry-After`.)*
- **Expected**: `Trigger-Sync` returns `status=success` with `httpbin.org/post` echoing `{"amount": 5000, "id": "inv-5000"}`; `Trigger-Idempotent` shows `deduplicated=True` on the second call with the same `run_id`; invalid payload returns `HTTP 422`.
- **Say**: "Public triggers resolve the token via `trigger_lookup`, enforce per-tenant rate limits and optional HMAC-SHA256 signatures, and deduplicate `Idempotency-Key` atomically using PostgreSQL `INSERT ... ON CONFLICT DO NOTHING`."
- **Fallback**: Click **Test** in the builder and run `{"id":"inv-5000","amount":5000}` via **Run Published Version**.

### 11:00 — Task Flow (`/tasks` & `/tasks/:id`)
- **Clicks & Typing**:
  1. Run `Trigger-Sync -Url $WebhookUrl -Amount 100 -Id "inv-100"` -> returns `status=paused` (`202`).
  2. In Browser 2 (Incognito), log in as `demo-co` / `reviewer@demo-co.test` / `Passw0rd!demo`.
  3. Point out the **Bell** badge in the header (unread notification). Click it or go to **My Tasks** (`/tasks`) -> open `Approve inv-100`.
  4. Leave `Amount` empty or enter non-numeric text and click **Complete** -> show 422 per-field error next to the field.
  5. Enter `Amount` = `100`, `Decision` = `approve`, `Notes` = `Looks good` -> click **Complete**.
  6. Mention: "If the reviewer clicked **Reject**, `resume_run()` would route along the task's `failure` handle instead—or mark the run `failed` if no failure edge exists."
- **Expected**: Task status becomes `completed` and the paused run resumes and finishes (`success`).
- **Say**: "When the Task node ran, the executor persisted `paused` and exited—no coroutine stays blocked. Completing the task locks the row with `SELECT ... FOR UPDATE`, commits the next node in one transaction, and schedules background execution."
- **Fallback**: Log in as `alice@acme.test` / `Passw0rd!demo` on Browser 2 and complete the seeded paused task.

### 13:00 — Run History (`/runs` & `/runs/:id`)
- **Clicks**:
  1. In Browser 1, open **Runs** (`/runs`), filter by status (`paused`, `failed`, `success`).
  2. Open the `inv-5000` run -> show **Input Payload** and the expanded **Output** JSON for `trigger-1`, `cond-1`, and `wh-high`.
  3. Switch to `acme` (or show the seeded `failed` run in `acme`) to inspect a failed `node_run` error message.
- **Expected**: Chronological `node_runs` timeline with per-node status, attempt count, duration, and JSON output.
- **Say**: "Because every node commits to `node_runs` and `workflow_runs`, operators see exact inputs, outputs, and retry attempts—and if the server crashes mid-run, startup recovery resumes from `current_node_id`."
- **Fallback**: Show any existing run in `/runs`.

### 14:30 — Tenant Isolation Proof (UI + `psql`)
- **Clicks & Commands**:
  1. Log in as `globex` / `admin@globex.test` / `Passw0rd!demo` -> `/workflows` and `/runs` show only Globex data, zero Acme/Demo Co data.
  2. In PowerShell, run `psql` as `wf_app` (password `wf_app_pw`):
     ```powershell
     $env:PGPASSWORD="wf_app_pw"
     psql -U wf_app -d workflow_engine -c "SELECT count(*) FROM workflows;"
     psql -U wf_app -d workflow_engine -c "BEGIN; SELECT set_config('app.tenant_id', (SELECT id::text FROM list_tenants() WHERE slug='acme'), true); SELECT count(*) FROM workflows; COMMIT;"
     ```
- **Expected**: Unscoped `SELECT count(*) FROM workflows` returns `0`; scoped transaction returns `2`.
- **Say**: "`wf_app` is not a superuser and does not own any tables, and every table has `ENABLE` and `FORCE ROW LEVEL SECURITY`. An unscoped query fails safe with zero rows."
- **Fallback**: Run `.\.venv\Scripts\pytest.exe tests/test_rls_isolation.py -v` to show the 4 automated RLS proofs passing.

### 16:00 — AI Generation (`/ai`)
- **Clicks & Typing**:
  1. Log back in as `acme` / `admin@acme.test` / `Passw0rd!demo` and open **AI Assistant** (`/ai`).
  2. Click **+ New chat** and send:
     `"Build an invoice approval workflow"`
  3. **Expected**: Assistant returns clarifying questions (threshold, webhook URL, assignee/failure path).
  4. Reply:
     `"Assume defaults: if amount > 1000 POST to https://httpbin.org/post, otherwise assign a Payment Approval task to alice@acme.test."`
  5. **Expected**: Read-only React Flow preview renders with `Accept`, `Modify`, `Discard`.
  6. Click **Accept** -> navigates to `/workflows/:id` with the new **draft** workflow (not yet published). Click **Validate** and **Publish**.
- **Say**: "The LangGraph agent runs `analyze -> generate -> validate`, injects only this tenant's `task_types` and active `users` via RLS, retries invalid graphs up to twice, and only ever saves a draft."
- **Fallback**: If live Gemini returns `502`, set `AI_MOCK=true` in `backend/.env`, restart `uvicorn`, and re-send the message.

### 17:30 — Wrap-up
- **Say**: "All 29 backend `pytest` tests pass against PostgreSQL 16 as `wf_app`—covering RLS isolation, condition evaluation, node traversal, 20-way concurrent idempotency, pause/resume crash recovery, and AI safety. Next steps for production would be swapping the in-memory rate limiter and `asyncio` task runner for Redis + a durable worker queue, and wiring real SMTP/S3 adapters."

---

### Common Failures & Fixes

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| Network Error in UI / `500` proxy | `uvicorn` not running on `:8000` | Check `Invoke-RestMethod http://localhost:8000/health` and start `uvicorn` |
| `502 {"error":"ai_unavailable"}` on `/ai` | Missing/invalid `GOOGLE_API_KEY` or retired model | Set `AI_MOCK=true` (or valid key + `gemini-2.5-flash`) in `backend/.env` and restart `uvicorn` |
| `409 workflow_not_published` on `/hooks` | Workflow is still a draft or archived | Click **Validate** then **Publish** in the builder |
| Webhook node fails with `HTTP 405` | Target URL is `https://example.com` (rejects `POST`) | Use `https://httpbin.org/post` |
