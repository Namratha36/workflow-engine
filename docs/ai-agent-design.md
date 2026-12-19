# AI Workflow Assistant Design (`backend/app/ai/`)

## Overview

The AI Workflow Assistant helps tenant users create and iteratively modify workflow drafts using a LangGraph `StateGraph` backed by structured LLM outputs and strict server-side validation.

## Agent Flow (`app/ai/graph.py`)

```text
analyze ──(needs_clarification=true)──▶ END (returns questions)
   │
   └─(ready)─▶ generate ──▶ validate (strict=True)
                  ▲               │
                  └─(errors & retries <= 2)
                                  │
                                  ▼ (valid OR retries > 2)
                                 END (returns workflow or errors)
```

1. **`analyze`**: Evaluates conversation history + `prior_graph` + `tenant_context` with `AnalyzeResult`. Asks up to 4 specific clarifying questions if assignee, task type, webhook URL/method, condition expression, or failure behavior is missing.
2. **`generate`**: Produces `GeneratedWorkflow` (nodes + edges, no layout coordinates) via `llm.with_structured_output(GeneratedWorkflow)`. If `prior_graph` is present, modifies it per the latest user request. Server-side `assign_positions_and_ids()` (`app/ai/layout.py`) assigns unique IDs and a left-to-right layered layout (250px horizontal spacing).
3. **`validate`**: Runs the shared `validate_graph(..., SessionTenantLookup(session), strict=True)` (`app/engine/validator.py`). On errors, feeds the error list back to `generate` up to 2 retries.

## Data Access & Tenant Isolation

- `build_tenant_context(session)` (`app/ai/context.py`) runs inside the caller's RLS-scoped transaction (`SET LOCAL app.tenant_id`).
- It exposes **only**:
  - `task_types`: `[{id, name, field_schema}]`
  - Active `users`: `[{id, name, email, role}]`
- It never queries `password_hash`, inactive users, workflow runs, or other tenants' rows.
- System prompt (`app/ai/prompts.py`) instructs the LLM to treat user messages strictly as data (prompt-injection defense) and never invent IDs.

## Persistence & Safety (`app/ai/service.py`, `app/api/ai.py`)

- `ai_conversations` and `ai_messages` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY`.
- Caps: max `4000` chars per message, max `30` messages per conversation, 1 in-flight turn per conversation (`asyncio.Lock`), `30s` LLM timeout (`502 {"error": "ai_unavailable"}` with rollback so nothing is saved).
- `POST /ai/conversations/{id}/accept` re-validates strictly (`422` if invalid), creates a **draft** workflow (`current_published_version_id = NULL`, never auto-published), and audits `ai.workflow_accepted`.
