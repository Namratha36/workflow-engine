import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { clearAuth, getAuthState } from "../hooks/useAuth";
import type { NotificationItem } from "../types/api";

export function Layout() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { claims, meta } = getAuthState();
  const isAdmin = claims?.role === "admin";
  const [bellOpen, setBellOpen] = useState(false);

  const { data: notifications = [] } = useQuery<NotificationItem[]>({
    queryKey: ["notifications"],
    queryFn: async () => (await api.get("/notifications")).data,
    refetchInterval: 15_000,
    enabled: Boolean(claims),
  });

  const markRead = useMutation({
    mutationFn: async (id: string) => api.post(`/notifications/${id}/read`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const markAllRead = useMutation({
    mutationFn: async () => api.post("/notifications/read-all"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const unreadCount = notifications.filter((n) => !n.read).length;

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `block px-3 py-2 rounded text-sm font-medium ${
      isActive ? "bg-indigo-600 text-white" : "text-slate-700 hover:bg-slate-100"
    }`;

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900">
      <aside className="w-56 bg-white border-r border-slate-200 flex flex-col p-3 gap-1 shrink-0">
        <div className="px-3 py-2 mb-2 font-bold text-base text-indigo-700">
          Workflow Engine
        </div>
        <NavLink to="/workflows" className={linkClass}>Workflows</NavLink>
        <NavLink to="/runs" className={linkClass}>Runs</NavLink>
        <NavLink to="/tasks" className={linkClass}>My Tasks</NavLink>
        <NavLink to="/ai" className={linkClass}>AI Assistant</NavLink>
        {isAdmin && (
          <>
            <div className="mt-4 px-3 text-xs font-semibold uppercase text-slate-400">
              Admin
            </div>
            <NavLink to="/admin/task-types" className={linkClass}>Task Types</NavLink>
            <NavLink to="/admin/users" className={linkClass}>Users & Reassign</NavLink>
            <NavLink to="/admin/settings" className={linkClass}>Tenant Settings</NavLink>
            <NavLink to="/admin/audit" className={linkClass}>Audit Logs</NavLink>
          </>
        )}
        <div className="mt-auto pt-4 border-t border-slate-200">
          <NavLink to="/platform" className={linkClass}>Platform Demo</NavLink>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 bg-white border-b border-slate-200 px-6 flex items-center justify-between">
          <div className="text-sm text-slate-600">
            Tenant: <span className="font-semibold text-slate-900">{meta?.tenantSlug ?? claims?.tenant_id}</span>
            {" · "}
            User: <span className="font-medium text-slate-800">{meta?.email ?? claims?.user_id}</span>
            {" "}
            <span className="text-xs px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">
              {claims?.role}
            </span>
          </div>

          <div className="flex items-center gap-4 relative">
            <button
              type="button"
              onClick={() => setBellOpen((o) => !o)}
              className="relative px-2.5 py-1.5 rounded border border-slate-200 hover:bg-slate-50 text-sm"
              aria-label="Notifications"
            >
              Bell
              {unreadCount > 0 && (
                <span className="ml-1.5 px-1.5 py-0.5 text-xs rounded-full bg-rose-600 text-white">
                  {unreadCount}
                </span>
              )}
            </button>

            {bellOpen && (
              <div className="absolute right-20 top-12 w-80 bg-white border border-slate-200 rounded-lg shadow-xl z-40 p-3">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-semibold uppercase text-slate-500">
                    Notifications
                  </span>
                  <button
                    type="button"
                    onClick={() => markAllRead.mutate()}
                    className="text-xs text-indigo-600 hover:underline"
                  >
                    Mark all read
                  </button>
                </div>
                {notifications.length === 0 ? (
                  <p className="text-xs text-slate-500 py-3 text-center">No notifications</p>
                ) : (
                  <div className="max-h-64 overflow-y-auto divide-y divide-slate-100">
                    {notifications.map((n) => (
                      <button
                        key={n.id}
                        type="button"
                        onClick={() => {
                          if (!n.read) markRead.mutate(n.id);
                          setBellOpen(false);
                          navigate(n.link);
                        }}
                        className={`w-full text-left py-2 px-1.5 text-xs hover:bg-slate-50 ${
                          n.read ? "text-slate-500" : "font-semibold text-slate-900"
                        }`}
                      >
                        <div>{n.message}</div>
                        <div className="text-[10px] text-slate-400 mt-0.5">
                          {new Date(n.created_at).toLocaleString()}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            <button
              type="button"
              onClick={() => {
                clearAuth();
                navigate("/login");
              }}
              className="px-3 py-1.5 text-sm rounded border border-slate-300 hover:bg-slate-100"
            >
              Logout
            </button>
          </div>
        </header>

        <main className="flex-1 p-6 overflow-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
