import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { ConditionConfig, NodeType, TaskConfig, WebhookConfig } from "../../types/api";

export interface BuilderNodeData extends Record<string, unknown> {
  nodeType: NodeType;
  config: Record<string, unknown>;
  hasError: boolean;
}

const ICONS: Record<NodeType, string> = {
  trigger: "⚡",
  condition: "⑂",
  webhook: "🌐",
  task: "☑",
};

function summarize(type: NodeType, config: Record<string, unknown>): string {
  if (type === "trigger") return "Webhook / Manual Trigger";
  if (type === "condition") {
    const c = config as unknown as ConditionConfig;
    const count = c.expressions?.length ?? 0;
    return `${c.logic ?? "AND"} (${count} rule${count === 1 ? "" : "s"})`;
  }
  if (type === "webhook") {
    const w = config as unknown as WebhookConfig;
    return `${w.method ?? "POST"} ${w.url || "(no url)"}`;
  }
  const t = config as unknown as TaskConfig;
  return t.title_template || "(no title)";
}

export function WorkflowNodeCard({ data, selected }: NodeProps) {
  const d = data as BuilderNodeData;
  const isBranchWebhook =
    d.nodeType === "webhook" && (d.config as unknown as WebhookConfig).on_failure === "branch";

  return (
    <div
      className={`min-w-48 max-w-60 rounded-lg bg-white border-2 shadow-sm px-3 py-2 text-xs ${
        d.hasError
          ? "border-rose-500 ring-2 ring-rose-200"
          : selected
          ? "border-indigo-600"
          : "border-slate-300"
      }`}
    >
      {d.nodeType !== "trigger" && (
        <Handle type="target" position={Position.Left} className="w-2.5 h-2.5 bg-slate-500" />
      )}

      <div className="flex items-center gap-1.5 font-semibold text-slate-800 mb-1">
        <span>{ICONS[d.nodeType]}</span>
        <span className="uppercase tracking-wide text-[11px]">{d.nodeType}</span>
      </div>
      <div className="text-slate-600 truncate">{summarize(d.nodeType, d.config)}</div>

      {d.nodeType === "trigger" && (
        <Handle
          id="default"
          type="source"
          position={Position.Right}
          className="w-2.5 h-2.5 bg-indigo-600"
        />
      )}

      {d.nodeType === "condition" && (
        <div className="mt-2 flex flex-col items-end gap-1 text-[10px] font-semibold">
          <div className="relative pr-2 text-emerald-700">
            true
            <Handle
              id="true"
              type="source"
              position={Position.Right}
              style={{ top: "50%", background: "#059669" }}
              className="w-2.5 h-2.5"
            />
          </div>
          <div className="relative pr-2 text-rose-700">
            false
            <Handle
              id="false"
              type="source"
              position={Position.Right}
              style={{ top: "50%", background: "#e11d48" }}
              className="w-2.5 h-2.5"
            />
          </div>
        </div>
      )}

      {d.nodeType === "webhook" && (
        <div className="mt-2 flex flex-col items-end gap-1 text-[10px] font-semibold">
          <div className="relative pr-2 text-slate-700">
            default
            <Handle
              id="default"
              type="source"
              position={Position.Right}
              style={{ top: "50%" }}
              className="w-2.5 h-2.5 bg-indigo-600"
            />
          </div>
          {isBranchWebhook && (
            <div className="relative pr-2 text-rose-700">
              failure
              <Handle
                id="failure"
                type="source"
                position={Position.Right}
                style={{ top: "50%", background: "#e11d48" }}
                className="w-2.5 h-2.5"
              />
            </div>
          )}
        </div>
      )}

      {d.nodeType === "task" && (
        <div className="mt-2 flex flex-col items-end gap-1 text-[10px] font-semibold">
          <div className="relative pr-2 text-emerald-700">
            success
            <Handle
              id="success"
              type="source"
              position={Position.Right}
              style={{ top: "50%", background: "#059669" }}
              className="w-2.5 h-2.5"
            />
          </div>
          <div className="relative pr-2 text-rose-700">
            failure
            <Handle
              id="failure"
              type="source"
              position={Position.Right}
              style={{ top: "50%", background: "#e11d48" }}
              className="w-2.5 h-2.5"
            />
          </div>
        </div>
      )}
    </div>
  );
}
