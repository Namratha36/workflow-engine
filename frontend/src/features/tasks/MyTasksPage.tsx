import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import type { TaskItem } from "../../types/api";

export function MyTasksPage() {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("pending");

  const { data: tasks = [], isLoading } = useQuery<TaskItem[]>({
    queryKey: ["my-tasks", statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : "";
      return (await api.get(`/tasks/mine${q}`)).data;
    },
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold">My Tasks</h1>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="border border-slate-300 rounded px-2.5 py-1.5 text-sm bg-white"
        >
          <option value="">All</option>
          <option value="pending">pending</option>
          <option value="completed">completed</option>
          <option value="rejected">rejected</option>
          <option value="reassign_needed">reassign_needed</option>
        </select>
      </div>

      <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
        {isLoading ? (
          <p className="p-4 text-sm text-slate-500">Loading tasks...</p>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-slate-50 border-b border-slate-200 text-left">
              <tr>
                <th className="p-3">Title</th>
                <th className="p-3">Status</th>
                <th className="p-3">Created</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {tasks.map((t) => (
                <tr
                  key={t.id}
                  onClick={() => navigate(`/tasks/${t.id}`)}
                  className="hover:bg-slate-50 cursor-pointer"
                >
                  <td className="p-3 font-medium text-indigo-700">{t.title}</td>
                  <td className="p-3"><StatusBadge status={t.status} /></td>
                  <td className="p-3 text-slate-500">{new Date(t.created_at).toLocaleString()}</td>
                </tr>
              ))}
              {tasks.length === 0 && (
                <tr><td colSpan={3} className="p-6 text-center text-slate-500">No tasks</td></tr>
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
