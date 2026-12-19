import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../components/Toast";
import type { PlatformTenant } from "../types/api";

const PLATFORM_KEY_STORAGE = "wf_platform_key";

export function PlatformPage() {
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const [platformKey, setPlatformKey] = useState(
    () => sessionStorage.getItem(PLATFORM_KEY_STORAGE) ?? ""
  );
  const [form, setForm] = useState({
    name: "",
    slug: "",
    timezone: "UTC",
    admin_email: "",
    admin_name: "",
    admin_password: "",
  });

  const headers = { "X-Platform-Key": platformKey };

  const { data: tenants = [], isLoading, error } = useQuery<PlatformTenant[]>({
    queryKey: ["platform-tenants", platformKey],
    queryFn: async () => (await api.get("/platform/tenants", { headers })).data,
    enabled: Boolean(platformKey),
    retry: false,
  });

  const createTenant = useMutation({
    mutationFn: async () => (await api.post("/platform/tenants", form, { headers })).data,
    onSuccess: () => {
      pushToast("success", "Tenant created");
      setForm({ name: "", slug: "", timezone: "UTC", admin_email: "", admin_name: "", admin_password: "" });
      qc.invalidateQueries({ queryKey: ["platform-tenants"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const actionMutation = useMutation({
    mutationFn: async ({ id, action }: { id: string; action: "suspend" | "activate" | "delete" }) => {
      if (action === "delete") return api.delete(`/platform/tenants/${id}`, { headers });
      return api.post(`/platform/tenants/${id}/${action}`, {}, { headers });
    },
    onSuccess: () => {
      pushToast("success", "Tenant updated");
      qc.invalidateQueries({ queryKey: ["platform-tenants"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Platform Tenant Provisioning</h1>
          <p className="text-sm text-slate-500">
            Demo screen using X-Platform-Key (stored in sessionStorage only).
          </p>
        </div>
        <Link to="/login" className="text-sm text-indigo-600 hover:underline">
          Go to Login
        </Link>
      </div>

      <div className="bg-white border border-slate-200 rounded-lg p-4">
        <label className="block text-sm font-medium mb-1">Platform API Key</label>
        <input
          type="password"
          value={platformKey}
          onChange={(e) => {
            setPlatformKey(e.target.value);
            sessionStorage.setItem(PLATFORM_KEY_STORAGE, e.target.value);
          }}
          placeholder="Paste PLATFORM_API_KEY"
          className="w-full max-w-md border border-slate-300 rounded px-3 py-2 text-sm"
        />
      </div>

      {platformKey && (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createTenant.mutate();
            }}
            className="bg-white border border-slate-200 rounded-lg p-4 space-y-3"
          >
            <h2 className="font-semibold">Create Tenant + First Admin</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <input required placeholder="Tenant Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5 text-sm" />
              <input required placeholder="slug (lowercase-dashes)" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5 text-sm" />
              <input required placeholder="Timezone (UTC)" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5 text-sm" />
              <input required type="email" placeholder="Admin Email" value={form.admin_email} onChange={(e) => setForm({ ...form, admin_email: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5 text-sm" />
              <input required placeholder="Admin Name" value={form.admin_name} onChange={(e) => setForm({ ...form, admin_name: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5 text-sm" />
              <input required type="password" placeholder="Admin Password (8+ chars)" value={form.admin_password} onChange={(e) => setForm({ ...form, admin_password: e.target.value })} className="border border-slate-300 rounded px-3 py-1.5 text-sm" />
            </div>
            <button
              type="submit"
              disabled={createTenant.isPending}
              className="px-4 py-1.5 bg-indigo-600 text-white rounded text-sm font-medium hover:bg-indigo-700"
            >
              Create Tenant
            </button>
          </form>

          <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
            {isLoading && <p className="p-4 text-sm text-slate-500">Loading tenants...</p>}
            {error && <p className="p-4 text-sm text-rose-600">{extractErrorMessage(error)}</p>}
            {!isLoading && !error && (
              <table className="w-full text-sm">
                <thead className="bg-slate-50 border-b border-slate-200 text-left">
                  <tr>
                    <th className="p-3">Name</th>
                    <th className="p-3">Slug</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Timezone</th>
                    <th className="p-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {tenants.map((t) => (
                    <tr key={t.id}>
                      <td className="p-3 font-medium">{t.name}</td>
                      <td className="p-3 font-mono text-xs">{t.slug}</td>
                      <td className="p-3"><StatusBadge status={t.status} /></td>
                      <td className="p-3">{t.timezone}</td>
                      <td className="p-3 text-right space-x-2">
                        {t.status === "active" ? (
                          <button type="button" onClick={() => actionMutation.mutate({ id: t.id, action: "suspend" })} className="px-2 py-1 text-xs rounded border border-amber-300 text-amber-800 hover:bg-amber-50">Suspend</button>
                        ) : (
                          <button type="button" onClick={() => actionMutation.mutate({ id: t.id, action: "activate" })} className="px-2 py-1 text-xs rounded border border-emerald-300 text-emerald-800 hover:bg-emerald-50">Activate</button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            if (window.confirm(`Delete tenant "${t.name}" and all its data?`)) {
                              actionMutation.mutate({ id: t.id, action: "delete" });
                            }
                          }}
                          className="px-2 py-1 text-xs rounded border border-rose-300 text-rose-700 hover:bg-rose-50"
                        >
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                  {tenants.length === 0 && (
                    <tr><td colSpan={5} className="p-4 text-center text-slate-500">No tenants yet</td></tr>
                  )}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  );
}
