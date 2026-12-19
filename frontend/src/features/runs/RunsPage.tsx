import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import type { RunHistoryItem, RunHistoryPage, Workflow } from "../../types/api";

export function RunsPage() {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("");
  const [workflowFilter, setWorkflowFilter] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [items, setItems] = useState<RunHistoryItem[]>([]);

  const { data: workflows = [] } = useQuery<Workflow[]>({
    queryKey: ["workflows"],
    queryFn: async () => (await api.get("/workflows")).data,
  });

  const { data, isLoading } = useQuery<RunHistoryPage>({
    queryKey: ["runs", statusFilter, workflowFilter, cursor],
    queryFn: async () => {
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      if (workflowFilter) params.set("workflow_id", workflowFilter);
      if (cursor) params.set("cursor", cursor);
      params.set("limit", "20");
      return (await api.get(`/runs?${params.toString()}`)).data;
    },
  });

  useEffect(() => {
    if (!data) return;
    if (cursor === null) setItems(data.items);
    else setItems((prev) => [...prev, ...data.items]);
  }, [data, cursor]);

  const wfNames = Object.fromEntries(workflows.map((w) => [w.id, w.name]));

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold">Workflow Runs</h1>
        <div className="flex gap-2 text-sm">
          <select
            value={statusFilter}
            onChange={(e) => { setCursor(null); setStatusFilter(e.target.value); }}
            className="border border-slate-300 rounded px-2.5 py-1.5 bg-white"
          >
            <option value="">All Statuses</option>
            {["pending", "running", "paused", "success", "failed"].map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select
            value={workflowFilter}
            onChange={(e) => { setCursor(null); setWorkflowFilter(e.target.value); }}
            className="border border-slate-300 rounded px-2.5 py-1.5 bg-white"
          >
            <option value="">All Workflows</option>
            {workflows.map((w) => (
              <option key={w.id} value={w.id}>{w.name}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 border-b border-slate-200 text-left">
            <tr>
              <th className="p-3">Run ID</th>
              <th className="p-3">Workflow</th>
              <th className="p-3">Status</th>
              <th className="p-3">Mode</th>
              <th className="p-3">Duration</th>
              <th className="p-3">Created</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((r) => (
              <tr
                key={r.id}
                onClick={() => navigate(`/runs/${r.id}`)}
                className="hover:bg-slate-50 cursor-pointer"
              >
                <td className="p-3 font-mono text-xs text-indigo-700">{r.id.slice(0, 8)}...</td>
                <td className="p-3">{wfNames[r.workflow_id] ?? r.workflow_id}</td>
                <td className="p-3"><StatusBadge status={r.status} /></td>
                <td className="p-3">{r.mode}</td>
                <td className="p-3">{r.duration_ms !== null ? `${r.duration_ms} ms` : "—"}</td>
                <td className="p-3 text-slate-500">{new Date(r.created_at).toLocaleString()}</td>
              </tr>
            ))}
            {!isLoading && items.length === 0 && (
              <tr><td colSpan={6} className="p-6 text-center text-slate-500">No runs found</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {data?.next_cursor && (
        <div className="text-center">
          <button
            type="button"
            onClick={() => setCursor(data.next_cursor)}
            className="px-4 py-1.5 border border-slate-300 rounded text-sm bg-white hover:bg-slate-50"
          >
            Load more
          </button>
        </div>
      )}
    </div>
  );
}
