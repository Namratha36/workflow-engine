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
