import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import { useToast } from "../../components/Toast";
import { getAuthState } from "../../hooks/useAuth";
import type { TaskDetail, UserItem } from "../../types/api";

export function TaskDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const isAdmin = getAuthState().claims?.role === "admin";

  const [formData, setFormData] = useState<Record<string, unknown>>({});
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const { data: task, isLoading } = useQuery<TaskDetail>({
    queryKey: ["task", id],
    queryFn: async () => (await api.get(`/tasks/${id}`)).data,
  });

  const { data: users = [] } = useQuery<UserItem[]>({
    queryKey: ["users"],
    queryFn: async () => (await api.get("/users")).data,
    enabled: isAdmin,
  });

  useEffect(() => {
    if (!task) return;
    setFormData(task.form_data ?? task.form_defaults ?? {});
  }, [task]);

  const completeMut = useMutation({
    mutationFn: async () => (await api.post(`/tasks/${id}/complete`, { form_data: formData })).data,
    onSuccess: () => {
      setFieldErrors({});
      pushToast("success", "Task completed; workflow resumed");
      qc.invalidateQueries({ queryKey: ["task", id] });
      qc.invalidateQueries({ queryKey: ["my-tasks"] });
      navigate("/tasks");
    },
    onError: (err: unknown) => {
      const errs = (err as { response?: { data?: { detail?: { errors?: Record<string, string> } } } })
        ?.response?.data?.detail?.errors;
      if (errs) setFieldErrors(errs);
      pushToast("error", extractErrorMessage(err));
    },
  });

  const rejectMut = useMutation({
    mutationFn: async (reason: string) =>
      (await api.post(`/tasks/${id}/reject`, { reason })).data,
    onSuccess: () => {
      pushToast("success", "Task rejected");
      qc.invalidateQueries({ queryKey: ["task", id] });
      navigate("/tasks");
    },
    onError: (err) => pushToast("error", extractErrorMessage(err)),
  });

  if (isLoading || !task) return <p className="text-sm text-slate-500">Loading task...</p>;

  const disabled = task.status !== "pending";
  const activeUsers = users.filter((u) => u.is_active);

  return (
    <div className="max-w-2xl bg-white border border-slate-200 rounded-lg p-6 space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">{task.title}</h1>
          <div className="text-xs text-slate-500 mt-1">Run: {task.run_id}</div>
        </div>
        <StatusBadge status={task.status} />
      </div>

      <div className="space-y-4">
        {task.field_schema.map((f) => {
          const val = formData[f.name];
          const err = fieldErrors[f.name];
          return (
            <div key={f.name}>
              <label className="block text-sm font-medium mb-1">
                {f.label} {f.required && <span className="text-rose-600">*</span>}
              </label>

              {f.type === "text" || f.type === "file_upload" ? (
                <input
                  disabled={disabled}
                  value={val === undefined || val === null ? "" : String(val)}
                  placeholder={f.type === "file_upload" ? "Filename or URL reference" : ""}
                  onChange={(e) => setFormData({ ...formData, [f.name]: e.target.value })}
                  className="w-full border border-slate-300 rounded px-3 py-2 text-sm disabled:bg-slate-100"
                />
              ) : f.type === "number" ? (
                <input
                  disabled={disabled}
                  type="number"
                  value={val === undefined || val === null ? "" : String(val)}
                  onChange={(e) =>
                    setFormData({
                      ...formData,
                      [f.name]: e.target.value === "" ? null : Number(e.target.value),
                    })
                  }
                  className="w-full border border-slate-300 rounded px-3 py-2 text-sm disabled:bg-slate-100"
                />
              ) : f.type === "date" ? (
                <input
                  disabled={disabled}
                  type="date"
                  value={val === undefined || val === null ? "" : String(val)}
                  onChange={(e) => setFormData({ ...formData, [f.name]: e.target.value })}
                  className="w-full border border-slate-300 rounded px-3 py-2 text-sm disabled:bg-slate-100"
                />
              ) : f.type === "single_select" ? (
                <select
                  disabled={disabled}
                  value={val === undefined || val === null ? "" : String(val)}
                  onChange={(e) => setFormData({ ...formData, [f.name]: e.target.value })}
                  className="w-full border border-slate-300 rounded px-3 py-2 text-sm disabled:bg-slate-100"
                >
                  <option value="">Select...</option>
                  {(f.options ?? []).map((opt) => (
                    <option key={opt} value={opt}>{opt}</option>
                  ))}
                </select>
              ) : f.type === "multi_select" ? (
                <div className="flex flex-wrap gap-3">
                  {(f.options ?? []).map((opt) => {
                    const selected = Array.isArray(val) ? (val as string[]) : [];
                    const checked = selected.includes(opt);
                    return (
                      <label key={opt} className="flex items-center gap-1.5 text-sm">
                        <input
                          disabled={disabled}
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...selected, opt]
                              : selected.filter((x) => x !== opt);
                            setFormData({ ...formData, [f.name]: next });
                          }}
                        />
                        {opt}
                      </label>
                    );
                  })}
                </div>
              ) : (
                <select
                  disabled={disabled}
                  value={val === undefined || val === null ? "" : String(val)}
                  onChange={(e) => setFormData({ ...formData, [f.name]: e.target.value })}
                  className="w-full border border-slate-300 rounded px-3 py-2 text-sm disabled:bg-slate-100"
                >
                  <option value="">Select user...</option>
                  {activeUsers.map((u) => (
                    <option key={u.id} value={u.id}>{u.name} ({u.email})</option>
                  ))}
                </select>
              )}

              {err && <p className="text-xs text-rose-600 mt-1">{err}</p>}
            </div>
          );
        })}
      </div>

      {!disabled && (
        <div className="flex gap-3 pt-2">
          <button
            type="button"
            disabled={completeMut.isPending}
            onClick={() => completeMut.mutate()}
            className="px-4 py-2 bg-emerald-600 text-white rounded text-sm font-medium hover:bg-emerald-700"
          >
            Complete
          </button>
          <button
            type="button"
            disabled={rejectMut.isPending}
            onClick={() => {
              const reason = window.prompt("Rejection reason:");
              if (reason && reason.trim()) rejectMut.mutate(reason.trim());
            }}
            className="px-4 py-2 border border-rose-300 text-rose-700 rounded text-sm font-medium hover:bg-rose-50"
          >
            Reject
          </button>
        </div>
      )}
    </div>
  );
}
