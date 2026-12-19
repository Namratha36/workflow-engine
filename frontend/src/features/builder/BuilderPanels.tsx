import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import { useToast } from "../../components/Toast";
import type { WebhookInfo, WorkflowRun, WorkflowVersion } from "../../types/api";

export function VersionsDrawer({
  workflowId,
  onClose,
  onRolledBack,
}: {
  workflowId: string;
  onClose: () => void;
  onRolledBack: () => void;
}) {
  const { pushToast } = useToast();
  const { data: versions = [], isLoading } = useQuery<WorkflowVersion[]>({
    queryKey: ["workflow-versions", workflowId],
    queryFn: async () => (await api.get(`/workflows/${workflowId}/versions`)).data,
  });

  const rollback = useMutation({
    mutationFn: async (versionId: string) =>
      api.post(`/workflows/${workflowId}/rollback/${versionId}`),
    onSuccess: () => {
      pushToast("success", "Rolled back to new published version");
      onRolledBack();
      onClose();
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  return (
    <div className="w-80 bg-white border-l border-slate-200 p-4 overflow-y-auto space-y-3 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-bold text-sm">Versions</span>
        <button type="button" onClick={onClose} className="text-slate-500 hover:text-slate-800">
          Close
        </button>
      </div>
      {isLoading && <p className="text-slate-500">Loading...</p>}
      <div className="space-y-2">
        {versions.map((v) => (
          <div key={v.id} className="p-2.5 border border-slate-200 rounded space-y-1">
            <div className="flex items-center justify-between">
              <span className="font-semibold">v{v.version_number}</span>
              <StatusBadge status={v.state} />
            </div>
            <div className="text-slate-400">{new Date(v.created_at).toLocaleString()}</div>
            {v.state !== "draft" && (
              <button
                type="button"
                onClick={() => {
                  if (window.confirm(`Rollback to v${v.version_number} as a new published version?`)) {
                    rollback.mutate(v.id);
                  }
                }}
                className="mt-1 px-2 py-1 rounded border border-indigo-300 text-indigo-700 hover:bg-indigo-50"
              >
                Rollback
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function TestRunPanel({
  workflowId,
  onClose,
}: {
  workflowId: string;
  onClose: () => void;
}) {
  const { pushToast } = useToast();
  const [payloadText, setPayloadText] = useState('{\n  "example": true\n}');
  const [result, setResult] = useState<WorkflowRun | null>(null);

  const { data: hookInfo } = useQuery<WebhookInfo>({
    queryKey: ["webhook-info", workflowId],
    queryFn: async () => (await api.get(`/workflows/${workflowId}/webhook-info`)).data,
  });

  const runTest = useMutation({
    mutationFn: async () => {
      const parsed = JSON.parse(payloadText);
      return (await api.post(`/workflows/${workflowId}/test-run`, { payload: parsed })).data as WorkflowRun;
    },
    onSuccess: (data) => {
      setResult(data);
      pushToast("success", `Test run finished: ${data.status}`);
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  return (
    <div className="w-96 bg-white border-l border-slate-200 p-4 overflow-y-auto space-y-4 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-bold text-sm">Test & Webhook</span>
        <button type="button" onClick={onClose} className="text-slate-500 hover:text-slate-800">
          Close
        </button>
      </div>

      {hookInfo && (
        <div className="space-y-2 p-2.5 bg-slate-50 border border-slate-200 rounded">
          <div className="font-semibold">Public Webhook URL</div>
          <div className="flex gap-1">
            <input readOnly value={hookInfo.webhook_url} className="flex-1 bg-white border border-slate-200 rounded px-2 py-1 font-mono text-[11px]" />
            <button
              type="button"
              onClick={() => {
                navigator.clipboard.writeText(hookInfo.webhook_url);
                pushToast("success", "URL copied");
              }}
              className="px-2 py-1 border border-slate-300 rounded bg-white"
            >
              Copy
            </button>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => {
                navigator.clipboard.writeText(hookInfo.sync_curl);
                pushToast("success", "Sync curl copied");
              }}
              className="px-2 py-1 border border-slate-300 rounded bg-white"
            >
              Copy Sync cURL
            </button>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard.writeText(hookInfo.async_curl);
                pushToast("success", "Async curl copied");
              }}
              className="px-2 py-1 border border-slate-300 rounded bg-white"
            >
              Copy Async cURL
            </button>
          </div>
        </div>
      )}

      <div className="space-y-2">
        <label className="block font-semibold">Test Payload (JSON)</label>
        <textarea
          rows={5}
          value={payloadText}
          onChange={(e) => setPayloadText(e.target.value)}
          className="w-full border border-slate-300 rounded p-2 font-mono"
        />
        <button
          type="button"
          disabled={runTest.isPending}
          onClick={() => runTest.mutate()}
          className="w-full py-1.5 bg-indigo-600 text-white rounded font-medium hover:bg-indigo-700"
        >
          {runTest.isPending ? "Running..." : "Run Published Version"}
        </button>
      </div>

      {result && (
        <div className="space-y-2 pt-2 border-t border-slate-200">
          <div className="flex items-center justify-between">
            <span className="font-semibold">Run Status</span>
            <StatusBadge status={result.status} />
          </div>
          {result.error && <div className="text-rose-600">{result.error}</div>}
          <div className="space-y-1.5">
            {result.node_runs.map((nr) => (
              <div key={nr.id} className="p-2 border border-slate-200 rounded bg-slate-50">
                <div className="flex justify-between font-medium">
                  <span>{nr.node_id} ({nr.node_type})</span>
                  <StatusBadge status={nr.status} />
                </div>
                {nr.output !== null && (
                  <pre className="mt-1 text-[10px] overflow-x-auto">{JSON.stringify(nr.output, null, 2)}</pre>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
