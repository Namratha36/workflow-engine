import {
  CONDITION_OPERATORS,
  type ConditionConfig,
  type ConditionOperator,
  type NodeType,
  type TaskConfig,
  type TaskType,
  type UserItem,
  type WebhookConfig,
} from "../../types/api";

interface Props {
  nodeId: string;
  nodeType: NodeType;
  config: Record<string, unknown>;
  taskTypes: TaskType[];
  users: UserItem[];
  onChange: (nextConfig: Record<string, unknown>) => void;
  onDelete: () => void;
}

export function NodeConfigPanel({
  nodeId,
  nodeType,
  config,
  taskTypes,
  users,
  onChange,
  onDelete,
}: Props) {
  const activeUsers = users.filter((u) => u.is_active);

  return (
    <div className="w-80 bg-white border-l border-slate-200 p-4 overflow-y-auto space-y-4 text-xs">
      <div className="flex items-center justify-between">
        <div>
          <div className="font-bold text-sm uppercase">{nodeType} Node</div>
          <div className="text-[11px] text-slate-400 font-mono">{nodeId}</div>
        </div>
        {nodeType !== "trigger" && (
          <button
            type="button"
            onClick={onDelete}
            className="px-2 py-1 rounded border border-rose-300 text-rose-700 hover:bg-rose-50"
          >
            Delete
          </button>
        )}
      </div>

      {nodeType === "trigger" && (
        <p className="text-slate-600">
          Entry point of the workflow. Trigger payload is available at{" "}
          <code className="bg-slate-100 px-1">{"{{trigger.payload.*}}"}</code>.
        </p>
      )}

      {nodeType === "condition" && (() => {
        const c = config as unknown as ConditionConfig;
        const expressions = c.expressions ?? [];
        const updateExpr = (idx: number, patch: Partial<ConditionConfig["expressions"][number]>) => {
          const next = expressions.map((ex, i) => (i === idx ? { ...ex, ...patch } : ex));
          onChange({ ...c, expressions: next });
        };
        return (
          <div className="space-y-3">
            <div>
              <label className="block font-medium mb-1">Logic</label>
              <select
                value={c.logic ?? "AND"}
                onChange={(e) => onChange({ ...c, logic: e.target.value })}
                className="w-full border border-slate-300 rounded px-2 py-1.5"
              >
                <option value="AND">AND</option>
                <option value="OR">OR</option>
              </select>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-medium">Expressions</span>
                <button
                  type="button"
                  onClick={() =>
                    onChange({
                      ...c,
                      expressions: [...expressions, { left: "", operator: "==", right: "" }],
                    })
                  }
                  className="text-indigo-600 hover:underline"
                >
                  + Add row
                </button>
              </div>
              {expressions.map((ex, idx) => (
                <div key={idx} className="p-2 border border-slate-200 rounded space-y-1.5 bg-slate-50">
                  <input
                    placeholder="Left ({{trigger.payload.x}})"
                    value={ex.left}
                    onChange={(e) => updateExpr(idx, { left: e.target.value })}
                    className="w-full border border-slate-300 rounded px-2 py-1 bg-white"
                  />
                  <select
                    value={ex.operator}
                    onChange={(e) => updateExpr(idx, { operator: e.target.value as ConditionOperator })}
                    className="w-full border border-slate-300 rounded px-2 py-1 bg-white"
                  >
                    {CONDITION_OPERATORS.map((op) => (
                      <option key={op} value={op}>{op}</option>
                    ))}
                  </select>
                  {ex.operator !== "is_empty" && (
                    <input
                      placeholder="Right value"
                      value={ex.right === undefined || ex.right === null ? "" : String(ex.right)}
                      onChange={(e) => updateExpr(idx, { right: e.target.value })}
                      className="w-full border border-slate-300 rounded px-2 py-1 bg-white"
                    />
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      onChange({ ...c, expressions: expressions.filter((_, i) => i !== idx) })
                    }
                    className="text-rose-600 hover:underline text-[11px]"
                  >
                    Remove
                  </button>
                </div>
              ))}
            </div>
          </div>
        );
      })()}

      {nodeType === "webhook" && (() => {
        const w = config as unknown as WebhookConfig;
        const headers = Object.entries(w.headers ?? {});
        const bodyText =
          w.body === undefined || w.body === null
            ? ""
            : typeof w.body === "string"
            ? w.body
            : JSON.stringify(w.body, null, 2);

        return (
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block font-medium mb-1">Method</label>
                <select
                  value={w.method ?? "POST"}
                  onChange={(e) => onChange({ ...w, method: e.target.value })}
                  className="w-full border border-slate-300 rounded px-2 py-1.5"
                >
                  {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </div>
              <div className="col-span-2">
                <label className="block font-medium mb-1">URL</label>
                <input
                  value={w.url ?? ""}
                  onChange={(e) => onChange({ ...w, url: e.target.value })}
                  placeholder="https://api.example.com/hook"
                  className="w-full border border-slate-300 rounded px-2 py-1.5"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="font-medium">Headers</span>
                <button
                  type="button"
                  onClick={() => onChange({ ...w, headers: { ...(w.headers ?? {}), "": "" } })}
                  className="text-indigo-600 hover:underline"
                >
                  + Add header
                </button>
              </div>
              <div className="space-y-1">
                {headers.map(([k, v], idx) => (
                  <div key={idx} className="flex gap-1">
                    <input
                      placeholder="Key"
                      value={k}
                      onChange={(e) => {
                        const next = { ...(w.headers ?? {}) };
                        delete next[k];
                        next[e.target.value] = v;
                        onChange({ ...w, headers: next });
                      }}
                      className="w-1/2 border border-slate-300 rounded px-1.5 py-1"
                    />
                    <input
                      placeholder="Value"
                      value={v}
                      onChange={(e) =>
                        onChange({ ...w, headers: { ...(w.headers ?? {}), [k]: e.target.value } })
                      }
                      className="w-1/2 border border-slate-300 rounded px-1.5 py-1"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        const next = { ...(w.headers ?? {}) };
                        delete next[k];
                        onChange({ ...w, headers: next });
                      }}
                      className="text-rose-600 px-1"
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <label className="block font-medium mb-1">Body (JSON or text)</label>
              <textarea
                rows={4}
                value={bodyText}
                onChange={(e) => {
                  const raw = e.target.value;
                  try {
                    onChange({ ...w, body: raw.trim() ? JSON.parse(raw) : null });
                  } catch {
                    onChange({ ...w, body: raw });
                  }
                }}
                className="w-full border border-slate-300 rounded px-2 py-1.5 font-mono"
              />
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block font-medium mb-1">Timeout (s)</label>
                <input
                  type="number"
                  min={1}
                  value={w.timeout_sec ?? 10}
                  onChange={(e) => onChange({ ...w, timeout_sec: Number(e.target.value) })}
                  className="w-full border border-slate-300 rounded px-2 py-1"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Attempts</label>
                <input
                  type="number"
                  min={1}
                  value={w.retry?.attempts ?? 1}
                  onChange={(e) =>
                    onChange({
                      ...w,
                      retry: { ...(w.retry ?? { backoff_sec: 1 }), attempts: Number(e.target.value) },
                    })
                  }
                  className="w-full border border-slate-300 rounded px-2 py-1"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Backoff (s)</label>
                <input
                  type="number"
                  min={0}
                  step={0.5}
                  value={w.retry?.backoff_sec ?? 1}
                  onChange={(e) =>
                    onChange({
                      ...w,
                      retry: { ...(w.retry ?? { attempts: 1 }), backoff_sec: Number(e.target.value) },
                    })
                  }
                  className="w-full border border-slate-300 rounded px-2 py-1"
                />
              </div>
            </div>

            <div>
              <label className="block font-medium mb-1">On Failure</label>
              <select
                value={w.on_failure ?? "halt"}
                onChange={(e) => onChange({ ...w, on_failure: e.target.value })}
                className="w-full border border-slate-300 rounded px-2 py-1.5"
              >
                <option value="halt">halt</option>
                <option value="branch">branch</option>
              </select>
            </div>
          </div>
        );
      })()}

      {nodeType === "task" && (() => {
        const t = config as unknown as TaskConfig;
        const assignee = t.assignee ?? { mode: "fixed", user_id: "" };
        return (
          <div className="space-y-3">
            <div>
              <label className="block font-medium mb-1">Task Type</label>
              <select
                value={t.task_type_id ?? ""}
                onChange={(e) => onChange({ ...t, task_type_id: e.target.value })}
                className="w-full border border-slate-300 rounded px-2 py-1.5"
              >
                <option value="">Select task type...</option>
                {taskTypes.map((tt) => (
                  <option key={tt.id} value={tt.id}>{tt.name}</option>
                ))}
              </select>
            </div>

            <div>
              <label className="block font-medium mb-1">Assignee Mode</label>
              <select
                value={assignee.mode}
                onChange={(e) =>
                  onChange({
                    ...t,
                    assignee:
                      e.target.value === "fixed"
                        ? { mode: "fixed", user_id: activeUsers[0]?.id ?? "" }
                        : { mode: "template", template: "{{trigger.payload.email}}" },
                  })
                }
                className="w-full border border-slate-300 rounded px-2 py-1.5"
              >
                <option value="fixed">fixed</option>
                <option value="template">template</option>
              </select>
            </div>

            {assignee.mode === "fixed" ? (
              <div>
                <label className="block font-medium mb-1">Assignee User</label>
                <select
                  value={assignee.user_id ?? ""}
                  onChange={(e) =>
                    onChange({ ...t, assignee: { mode: "fixed", user_id: e.target.value } })
                  }
                  className="w-full border border-slate-300 rounded px-2 py-1.5"
                >
                  <option value="">Select user...</option>
                  {activeUsers.map((u) => (
                    <option key={u.id} value={u.id}>{u.name} ({u.email})</option>
                  ))}
                </select>
              </div>
            ) : (
              <div>
                <label className="block font-medium mb-1">Assignee Template</label>
                <input
                  value={assignee.template ?? ""}
                  onChange={(e) =>
                    onChange({ ...t, assignee: { mode: "template", template: e.target.value } })
                  }
                  placeholder="{{trigger.payload.assignee_email}}"
                  className="w-full border border-slate-300 rounded px-2 py-1.5"
                />
              </div>
            )}

            <div>
              <label className="block font-medium mb-1">Title Template</label>
              <input
                value={t.title_template ?? ""}
                onChange={(e) => onChange({ ...t, title_template: e.target.value })}
                placeholder="Approve {{trigger.payload.item}}"
                className="w-full border border-slate-300 rounded px-2 py-1.5"
              />
            </div>
          </div>
        );
      })()}

      <div className="pt-3 border-t border-slate-200 text-[11px] text-slate-500 space-y-1">
        <div className="font-semibold text-slate-600">Available Variables</div>
        <div><code>{"{{trigger.payload.x}}"}</code></div>
        <div><code>{"{{nodes.<node_id>.output.x}}"}</code></div>
      </div>
    </div>
  );
}
