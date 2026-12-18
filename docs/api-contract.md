# Public & Runtime API Contract

## 1. Trigger Workflow (Public Webhook)

- **Method & URL**: `POST /hooks/{webhook_token}?mode=sync|async` (default `mode=async`)
- **Authentication**: None (public token). Optional/required HMAC-SHA256 signature via `X-Signature`.
- **Headers**:
  - `Content-Type: application/json`
  - `X-Signature: sha256=<hex_digest>` — HMAC-SHA256 of the raw request body using the tenant's `webhook_signing_secret`. Required when `tenants.require_signature = true`; verified whenever present.
  - `Idempotency-Key: <string>` — optional, max 255 chars. Deduplicates runs per `(tenant_id, workflow_id, idempotency_key)`.
- **Request Body**: JSON object (`{...}`), max `1,048,576` bytes (1 MB). Empty body is treated as `{}`.

### Responses

- **`200 OK`** (Sync completed or Idempotent duplicate):
  - Sync completed:
    ```json
    {
      "run_id": "uuid",
      "status": "success | failed",
      "output": {},
      "error": null
    }
    ```
  - Idempotent duplicate (no new execution started):
    ```json
    {
      "run_id": "uuid",
      "status": "pending | running | paused | success | failed",
      "deduplicated": true,
      "output": null,
      "error": null
    }
    ```
- **`202 Accepted`** (Async started, Sync paused on Task node, or Sync timeout exceeded):
  ```json
  {
    "run_id": "uuid",
    "status": "pending | running | paused",
    "status_url": "/hooks/runs/{run_id}?token={webhook_token}"
  }
  ```
- **`401 Unauthorized`**:
  - Missing signature when required: `{"error": "signature_required"}`
  - Invalid HMAC signature: `{"error": "invalid_signature"}`
- **`403 Forbidden`**:
  - Tenant suspended/deleted: `{"error": "tenant_suspended"}`
- **`404 Not Found`**:
  - Unknown webhook token: `{"error": "not_found"}`
- **`409 Conflict`**:
  - Workflow archived or no published version: `{"error": "workflow_not_published"}`
- **`413 Content Too Large`**:
  - Raw body > 1 MB: `{"error": "payload_too_large"}`
- **`422 Unprocessable Content`**:
  - Non-JSON or non-object payload: `{"error": "invalid_payload"}`
  - `Idempotency-Key` > 255 chars: `{"error": "invalid_idempotency_key"}`
- **`429 Too Many Requests`**:
  - Per-tenant rate limit exceeded (`Retry-After` header in seconds): `{"error": "rate_limited"}`

---

## 2. Public Run Status Polling

- **Method & URL**: `GET /hooks/runs/{run_id}?token={webhook_token}`
- **Authentication**: None (scoped to the workflow owning `token`).

### Responses

- **`200 OK`**:
  ```json
  {
    "run_id": "uuid",
    "status": "pending | running | paused | success | failed",
    "input_payload": {},
    "output": {},
    "error": null,
    "started_at": "2026-12-18T18:00:00+00:00",
    "finished_at": "2026-12-18T18:00:01+00:00"
  }
  ```
- **`404 Not Found`**:
  - Unknown token, unknown `run_id`, or `run_id` belongs to a different workflow: `{"error": "not_found"}`

---

## 3. Authenticated Run History & Detail

- **`GET /runs?status=&workflow_id=&from=&to=&cursor=&limit=50`** (`Authorization: Bearer <jwt>`, `limit` max 100)
  - **`200 OK`**:
    ```json
    {
      "items": [
        {
          "id": "uuid",
          "workflow_id": "uuid",
          "status": "success",
          "mode": "async",
          "started_at": "...",
          "finished_at": "...",
          "duration_ms": 120,
          "created_at": "..."
        }
      ],
      "next_cursor": "2026-12-18T18:00:00+00:00"
    }
    ```
- **`GET /runs/{run_id}`** (`Authorization: Bearer <jwt>`)
  - **`200 OK`**: `WorkflowRunOut` including `input_payload`, `context`, `output`, `error`, and `node_runs` ordered by `started_at`.
  - **`404 Not Found`**: Run does not exist or belongs to another tenant.

---

## 4. Complete Human Task

- **Method & URL**: `POST /tasks/{task_id}/complete`
- **Authentication**: `Authorization: Bearer <jwt>` (must be the task's `assignee_id`).
- **Request Body**:
  ```json
  {
    "form_data": {
      "field_name": "value"
    }
  }
  ```

### Responses

- **`200 OK`**: Returns updated `TaskOut` (`status: "completed"`) and schedules background resume of the workflow run.
- **`403 Forbidden`**: Caller is not the task assignee (or tenant/user inactive).
- **`404 Not Found`**: Task does not exist in caller's tenant.
- **`409 Conflict`**: Task is not in `pending` status (double-submit safe via `SELECT ... FOR UPDATE`).
- **`422 Unprocessable Content`**: Per-field validation errors against the task type's `field_schema`:
  ```json
  {
    "detail": {
      "errors": {
        "amount": "Expected a numeric value."
      }
    }
  }
  ```
