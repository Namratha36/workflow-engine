import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../components/Toast";
import type { Workflow } from "../types/api";

export function WorkflowsPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const [newName, setNewName] = useState("");

  const { data: workflows = [], isLoading } = useQuery<Workflow[]>({
    queryKey: ["workflows"],
    queryFn: async () => (await api.get("/workflows")).data,
  });

  const createWf = useMutation({
    mutationFn: async () => (await api.post("/workflows", { name: newName.trim() })).data,
    onSuccess: (wf: Workflow) => {
      setNewName("");
      pushToast("success", "Workflow created");
      qc.invalidateQueries({ queryKey: ["workflows"] });
      navigate(`/workflows/${wf.id}`);
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const renameWf = useMutation({
    mutationFn: async ({ id, name }: { id: string; name: string }) =>
      api.patch(`/workflows/${id}`, { name }),
    onSuccess: () => {
      pushToast("success", "Renamed");
      qc.invalidateQueries({ queryKey: ["workflows"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const duplicateWf = useMutation({
    mutationFn: async (id: string) => api.post(`/workflows/${id}/duplicate`),
    onSuccess: () => {
      pushToast("success", "Duplicated");
      qc.invalidateQueries({ queryKey: ["workflows"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const archiveWf = useMutation({
    mutationFn: async (id: string) => api.post(`/workflows/${id}/archive`),
    onSuccess: () => {
      pushToast("success", "Archived");
      qc.invalidateQueries({ queryKey: ["workflows"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const deleteWf = useMutation({
    mutationFn: async (id: string) => api.delete(`/workflows/${id}`),
    onSuccess: () => {
      pushToast("success", "Deleted");
      qc.invalidateQueries({ queryKey: ["workflows"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold">Workflows</h1>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!newName.trim()) {
              pushToast("error", "Enter a workflow name");
              return;
            }
            createWf.mutate();
          }}
          className="flex gap-2"
        >
          <input
            required
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="New workflow name"
            className="border border-slate-300 rounded px-3 py-1.5 text-sm bg-white"
          />
          <button
            type="submit"
            disabled={createWf.isPending}
            className="px-4 py-1.5 bg-indigo-600 text-white rounded text-sm font-medium hover:bg-indigo-700"
          >
            Create
          </button>
        </form>
      </div>

      <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
        {isLoading ? (
          <p className="p-4 text-sm text-slate-500">Loading workflows...</p>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-slate-50 border-b border-slate-200 text-left">
              <tr>
                <th className="p-3">Name</th>
                <th className="p-3">Status</th>
                <th className="p-3">Webhook URL</th>
                <th className="p-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {workflows.map((wf) => {
                const hookUrl = `${window.location.origin}/api/hooks/${wf.webhook_token}`;
                return (
                  <tr
                    key={wf.id}
                    onClick={() => navigate(`/workflows/${wf.id}`)}
                    className="hover:bg-slate-50 cursor-pointer"
                  >
                    <td className="p-3 font-medium text-indigo-700">{wf.name}</td>
                    <td className="p-3"><StatusBadge status={wf.status} /></td>
                    <td className="p-3" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center gap-2">
                        <code className="text-xs bg-slate-100 px-2 py-0.5 rounded truncate max-w-xs">
                          /hooks/{wf.webhook_token}
                        </code>
                        <button
                          type="button"
                          onClick={() => {
                            navigator.clipboard.writeText(hookUrl);
                            pushToast("success", "Webhook URL copied");
                          }}
                          className="text-xs px-2 py-0.5 border border-slate-300 rounded hover:bg-slate-100"
                        >
                          Copy
                        </button>
                      </div>
                    </td>
                    <td className="p-3 text-right space-x-1.5" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        onClick={() => {
                          const next = window.prompt("Rename workflow", wf.name);
                          if (next && next.trim()) renameWf.mutate({ id: wf.id, name: next.trim() });
                        }}
                        className="text-xs px-2 py-1 border border-slate-300 rounded hover:bg-slate-100"
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        onClick={() => duplicateWf.mutate(wf.id)}
                        className="text-xs px-2 py-1 border border-slate-300 rounded hover:bg-slate-100"
                      >
                        Duplicate
                      </button>
                      {wf.status === "active" && (
                        <button
                          type="button"
                          onClick={() => archiveWf.mutate(wf.id)}
                          className="text-xs px-2 py-1 border border-amber-300 text-amber-800 rounded hover:bg-amber-50"
                        >
                          Archive
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          if (window.confirm(`Delete workflow "${wf.name}"?`)) {
                            deleteWf.mutate(wf.id);
                          }
                        }}
                        className="text-xs px-2 py-1 border border-rose-300 text-rose-700 rounded hover:bg-rose-50"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                );
              })}
              {workflows.length === 0 && (
                <tr><td colSpan={4} className="p-6 text-center text-slate-500">No workflows yet. Create one above.</td></tr>
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
