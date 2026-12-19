import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import { useToast } from "../../components/Toast";
import type { TaskItem, UserItem } from "../../types/api";

export function UsersAdminPage() {
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const [form, setForm] = useState({ email: "", name: "", role: "member", password: "" });

  const { data: users = [] } = useQuery<UserItem[]>({
    queryKey: ["users"],
    queryFn: async () => (await api.get("/users")).data,
  });

  const { data: reassignTasks = [] } = useQuery<TaskItem[]>({
    queryKey: ["admin-reassign-tasks"],
    queryFn: async () => (await api.get("/tasks?status=reassign_needed")).data,
  });

  const createUser = useMutation({
    mutationFn: async () => api.post("/users", form),
    onSuccess: () => {
      pushToast("success", "User created");
      setForm({ email: "", name: "", role: "member", password: "" });
      qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const deactivate = useMutation({
    mutationFn: async (id: string) => api.post(`/users/${id}/deactivate`),
    onSuccess: () => {
      pushToast("success", "User deactivated");
      qc.invalidateQueries({ queryKey: ["users"] });
      qc.invalidateQueries({ queryKey: ["admin-reassign-tasks"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const reassign = useMutation({
    mutationFn: async ({ taskId, userId }: { taskId: string; userId: string }) =>
      api.post(`/tasks/${taskId}/reassign`, { user_id: userId }),
    onSuccess: () => {
      pushToast("success", "Task reassigned");
      qc.invalidateQueries({ queryKey: ["admin-reassign-tasks"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const activeUsers = users.filter((u) => u.is_active);

  return (
    <div className="space-y-6">
      {reassignTasks.length > 0 && (
        <div className="p-4 bg-orange-50 border border-orange-200 rounded-lg space-y-2">
          <div className="font-semibold text-sm text-orange-900">
            {reassignTasks.length} task(s) need reassignment
          </div>
          {reassignTasks.map((t) => (
            <div key={t.id} className="flex items-center justify-between text-xs bg-white p-2 rounded border border-orange-200">
              <span>{t.title}</span>
              <select
                defaultValue=""
                onChange={(e) => {
                  if (e.target.value) reassign.mutate({ taskId: t.id, userId: e.target.value });
                }}
                className="border border-slate-300 rounded px-2 py-1"
              >
                <option value="">Reassign to...</option>
                {activeUsers.map((u) => (
                  <option key={u.id} value={u.id}>{u.name} ({u.email})</option>
                ))}
              </select>
            </div>
          ))}
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          createUser.mutate();
        }}
        className="bg-white border border-slate-200 rounded-lg p-4 space-y-3 text-sm"
      >
        <h2 className="font-bold">Create User</h2>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <input required type="email" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5" />
          <input required placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5" />
          <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5">
            <option value="member">member</option>
            <option value="admin">admin</option>
          </select>
          <input required type="password" placeholder="Password (8+ chars)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5" />
        </div>
        <button type="submit" className="px-4 py-1.5 bg-indigo-600 text-white rounded font-medium">
          Add User
        </button>
      </form>

      <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 border-b border-slate-200 text-left">
            <tr>
              <th className="p-3">Name</th>
              <th className="p-3">Email</th>
              <th className="p-3">Role</th>
              <th className="p-3">Status</th>
              <th className="p-3 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.map((u) => (
              <tr key={u.id}>
                <td className="p-3 font-medium">{u.name}</td>
                <td className="p-3">{u.email}</td>
                <td className="p-3">{u.role}</td>
                <td className="p-3"><StatusBadge status={u.is_active ? "active" : "suspended"} /></td>
                <td className="p-3 text-right">
                  {u.is_active && (
                    <button
                      type="button"
                      onClick={() => deactivate.mutate(u.id)}
                      className="text-xs px-2 py-1 border border-rose-300 text-rose-700 rounded hover:bg-rose-50"
                    >
                      Deactivate
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
