export type NodeType = "trigger" | "condition" | "webhook" | "task";

export type SourceHandle = "default" | "true" | "false" | "success" | "failure";

export type ConditionOperator =
  | "=="
  | "!="
  | ">"
  | ">="
  | "<"
  | "<="
  | "contains"
  | "starts_with"
  | "is_empty";

export const CONDITION_OPERATORS: ConditionOperator[] = [
  "==",
  "!=",
  ">",
  ">=",
  "<",
  "<=",
  "contains",
  "starts_with",
  "is_empty",
];

export interface ConditionExpression {
  left: string;
  operator: ConditionOperator;
  right?: unknown;
}

export interface ConditionConfig {
  logic: "AND" | "OR";
  expressions: ConditionExpression[];
}

export interface WebhookConfig {
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  url: string;
  headers: Record<string, string>;
  body: unknown;
  timeout_sec: number;
  retry: {
    attempts: number;
    backoff_sec: number;
  };
  on_failure: "halt" | "branch";
}

export interface TaskAssignee {
  mode: "fixed" | "template";
  user_id?: string | null;
  template?: string | null;
}

export interface TaskConfig {
  task_type_id: string;
  assignee: TaskAssignee;
  title_template: string;
}

export interface GraphNode {
  id: string;
  type: NodeType;
  position: { x: number; y: number };
  config: Record<string, unknown> | ConditionConfig | WebhookConfig | TaskConfig;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  source_handle: SourceHandle;
}

export interface WorkflowGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface ValidationError {
  node_id: string | null;
  edge_id: string | null;
  code: string;
  message: string;
}

export interface WorkflowVersion {
  id: string;
  tenant_id: string;
  workflow_id: string;
  version_number: number;
  state: "draft" | "published" | "superseded";
  graph: WorkflowGraph;
  published_at: string | null;
  created_by: string | null;
  created_at: string;
}

export interface Workflow {
  id: string;
  tenant_id: string;
  name: string;
  status: "active" | "archived";
  current_published_version_id: string | null;
  webhook_token: string;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  draft_version: WorkflowVersion | null;
}

export interface WebhookInfo {
  webhook_url: string;
  sync_curl: string;
  async_curl: string;
}

export type FieldType =
  | "text"
  | "number"
  | "date"
  | "single_select"
  | "multi_select"
  | "file_upload"
  | "user_picker";

export interface TaskFieldSchema {
  name: string;
  label: string;
  type: FieldType;
  required: boolean;
  default: unknown;
  options: string[] | null;
}

export interface TaskType {
  id: string;
  tenant_id: string;
  name: string;
  field_schema: TaskFieldSchema[];
  created_at: string;
}

export interface NodeRun {
  id: string;
  tenant_id: string;
  run_id: string;
  node_id: string;
  node_type: string;
  status: "running" | "success" | "failed" | "paused" | "skipped";
  input: unknown;
  output: unknown;
  error: string | null;
  attempt: number;
  started_at: string;
  finished_at: string | null;
}

export interface WorkflowRun {
  id: string;
  tenant_id: string;
  workflow_id: string;
  version_id: string;
  status: "pending" | "running" | "paused" | "success" | "failed";
  mode: "sync" | "async";
  idempotency_key: string | null;
  input_payload: Record<string, unknown>;
  context: Record<string, unknown>;
  output: unknown;
  error: string | null;
  current_node_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  node_runs: NodeRun[];
}

export interface RunHistoryItem {
  id: string;
  workflow_id: string;
  status: WorkflowRun["status"];
  mode: "sync" | "async";
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface RunHistoryPage {
  items: RunHistoryItem[];
  next_cursor: string | null;
}

export interface TaskItem {
  id: string;
  tenant_id: string;
  run_id: string;
  node_run_id: string;
  node_id: string;
  task_type_id: string;
  assignee_id: string;
  title: string;
  form_defaults: Record<string, unknown>;
  form_data: Record<string, unknown> | null;
  status: "pending" | "completed" | "rejected" | "reassign_needed";
  rejection_reason: string | null;
  created_at: string;
  completed_at: string | null;
  completed_by: string | null;
}

export interface TaskDetail extends TaskItem {
  field_schema: TaskFieldSchema[];
}

export interface NotificationItem {
  id: string;
  tenant_id: string;
  user_id: string;
  task_id: string | null;
  message: string;
  link: string;
  read: boolean;
  created_at: string;
}

export interface UserItem {
  id: string;
  tenant_id: string;
  email: string;
  name: string;
  role: "admin" | "member";
  is_active: boolean;
  created_at: string;
}

export interface TenantSettings {
  id: string;
  name: string;
  slug: string;
  status: string;
  timezone: string;
  rate_limit_per_min: number;
  require_signature: boolean;
  webhook_signing_secret: string;
  created_at: string;
}

export interface PlatformTenant {
  id: string;
  name: string;
  slug: string;
  status: string;
  timezone: string;
  rate_limit_per_min: number;
  created_at: string;
}

export interface AuditLogItem {
  id: string;
  tenant_id: string;
  user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}
