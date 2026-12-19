import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, extractErrorMessage } from "../api/client";
import { saveAuth } from "../hooks/useAuth";
import { useToast } from "../components/Toast";

export function LoginPage() {
  const navigate = useNavigate();
  const { pushToast } = useToast();
  const [tenantSlug, setTenantSlug] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      const { data } = await api.post("/auth/login", {
        tenant_slug: tenantSlug.trim(),
        email: email.trim(),
        password,
      });
      saveAuth(data.access_token, { tenantSlug: tenantSlug.trim(), email: email.trim() });
      pushToast("success", "Signed in");
      navigate("/workflows");
    } catch (err) {
      pushToast("error", extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 p-4">
      <div className="w-full max-w-md bg-white rounded-lg border border-slate-200 shadow-sm p-6">
        <h1 className="text-xl font-bold mb-1">Sign in to Workflow Engine</h1>
        <p className="text-sm text-slate-500 mb-5">Enter your tenant slug and credentials.</p>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium mb-1">Tenant Slug</label>
            <input
              required
              value={tenantSlug}
              onChange={(e) => setTenantSlug(e.target.value)}
              placeholder="acme"
              className="w-full border border-slate-300 rounded px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Email</label>
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="admin@acme.test"
              className="w-full border border-slate-300 rounded px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Password</label>
            <input
              required
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full border border-slate-300 rounded px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="w-full bg-indigo-600 text-white rounded py-2 text-sm font-medium hover:bg-indigo-700 disabled:opacity-50"
          >
            {loading ? "Signing in..." : "Sign in"}
          </button>
        </form>
        <div className="mt-4 pt-4 border-t border-slate-200 text-center">
          <Link to="/platform" className="text-xs text-indigo-600 hover:underline">
            Need to provision a tenant? Open Platform Demo
          </Link>
        </div>
      </div>
    </div>
  );
}
