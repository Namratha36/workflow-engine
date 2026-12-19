import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { AuditLogItem } from "../../types/api";

export function AuditLogsPage() {
  const [action, setAction] = useState("");
  const [userId, setUserId] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 20;

  const { data } = useQuery<{ items: AuditLogItem[]; total: number }>({
    queryKey: ["audit-logs", action, userId, from, to, offset],
    queryFn: async () => {
      const p = new URLSearchParams({ limit: String(limit), offset: String(offset) });
      if (action) p.set("action", action);
      if (userId) p.set("user_id", userId);
      if (from) p.set("from", new Date(from).toISOString());
      if (to) p.set("to", new Date(to).toISOString());
      return (await api.get(`/audit-logs?${p.toString()}`)).data;
    },
  });

  const items = data?.items ?? [];
  const total = data?.total ?? 0;

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Audit Logs</h1>
      <div className="grid grid-cols-1 md:grid-cols-4 gap-2 text-sm">
        <input placeholder="Action (e.g. workflow.publish)" value={action} onChange={(e) => { setOffset(0); setAction(e.target.value); }} className="border border-slate-300 rounded px-2.5 py-1.5 bg-white" />
        <input placeholder="User UUID" value={userId} onChange={(e) => { setOffset(0); setUserId(e.target.value); }} className="border border-slate-300 rounded px-2.5 py-1.5 bg-white" />
        <input type="datetime-local" value={from} onChange={(e) => { setOffset(0); setFrom(e.target.value); }} className="border border-slate-300 rounded px-2.5 py-1.5 bg-white" />
        <input type="datetime-local" value={to} onChange={(e) => { setOffset(0); setTo(e.target.value); }} className="border border-slate-300 rounded px-2.5 py-1.5 bg-white" />
      </div>

      <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
        <table className="w-full text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-left">
            <tr>
              <th className="p-3">Time</th>
              <th className="p-3">Action</th>
              <th className="p-3">Resource</th>
              <th className="p-3">User ID</th>
              <th className="p-3">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((a) => (
              <tr key={a.id}>
                <td className="p-3 whitespace-nowrap">{new Date(a.created_at).toLocaleString()}</td>
                <td className="p-3 font-mono font-medium">{a.action}</td>
                <td className="p-3">{a.resource_type} {a.resource_id ? `(${a.resource_id.slice(0, 8)})` : ""}</td>
                <td className="p-3 font-mono">{a.user_id ? a.user_id.slice(0, 8) : "system"}</td>
                <td className="p-3 font-mono">{JSON.stringify(a.details)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between text-xs text-slate-600">
        <span>Total: {total}</span>
        <div className="space-x-2">
          <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))} className="px-3 py-1 border rounded bg-white disabled:opacity-40">Prev</button>
          <button type="button" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)} className="px-3 py-1 border rounded bg-white disabled:opacity-40">Next</button>
        </div>
      </div>
    </div>
  );
}
