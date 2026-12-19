import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { useToast } from "../../components/Toast";
import type { TenantSettings } from "../../types/api";

export function SettingsPage() {
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const [timezone, setTimezone] = useState("UTC");
  const [rateLimit, setRateLimit] = useState(60);
  const [requireSig, setRequireSig] = useState(false);
  const [newSecret, setNewSecret] = useState<string | null>(null);

  const { data: settings } = useQuery<TenantSettings>({
    queryKey: ["tenant-settings"],
    queryFn: async () => (await api.get("/tenant/settings")).data,
  });

  useEffect(() => {
    if (!settings) return;
    setTimezone(settings.timezone);
    setRateLimit(settings.rate_limit_per_min);
    setRequireSig(settings.require_signature);
  }, [settings]);

  const saveMut = useMutation({
    mutationFn: async () =>
      api.patch("/tenant/settings", {
        timezone,
        rate_limit_per_min: rateLimit,
        require_signature: requireSig,
      }),
    onSuccess: () => {
      pushToast("success", "Settings saved");
      qc.invalidateQueries({ queryKey: ["tenant-settings"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const rotateMut = useMutation({
    mutationFn: async () => (await api.post("/tenant/settings/rotate-secret")).data,
    onSuccess: (data: { webhook_signing_secret: string }) => {
      setNewSecret(data.webhook_signing_secret);
      pushToast("success", "Signing secret rotated");
      qc.invalidateQueries({ queryKey: ["tenant-settings"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  return (
    <div className="max-w-xl bg-white border border-slate-200 rounded-lg p-6 space-y-5 text-sm">
      <h1 className="text-xl font-bold">Tenant Settings</h1>
      <div className="space-y-4">
        <div>
          <label className="block font-medium mb-1">Timezone</label>
          <input value={timezone} onChange={(e) => setTimezone(e.target.value)} className="w-full border border-slate-300 rounded px-3 py-2" />
        </div>
        <div>
          <label className="block font-medium mb-1">Rate Limit (requests/min)</label>
          <input type="number" min={1} value={rateLimit} onChange={(e) => setRateLimit(Number(e.target.value))} className="w-full border border-slate-300 rounded px-3 py-2" />
        </div>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={requireSig} onChange={(e) => setRequireSig(e.target.checked)} />
          Require HMAC X-Signature on public webhook triggers
        </label>
        <button type="button" onClick={() => saveMut.mutate()} className="px-4 py-2 bg-indigo-600 text-white rounded font-medium">
          Save Settings
        </button>
      </div>

      <div className="pt-4 border-t border-slate-200 space-y-2">
        <div className="font-semibold">Webhook Signing Secret</div>
        <button
          type="button"
          onClick={() => rotateMut.mutate()}
          className="px-3 py-1.5 border border-amber-300 text-amber-800 rounded hover:bg-amber-50"
        >
          Rotate Secret
        </button>
        {newSecret && (
          <div className="p-3 bg-emerald-50 border border-emerald-200 rounded text-xs">
            <div className="font-semibold mb-1">New secret (copy now):</div>
            <code className="break-all">{newSecret}</code>
          </div>
        )}
      </div>
    </div>
  );
}
