const COLORS: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-800",
  success: "bg-emerald-100 text-emerald-800",
  completed: "bg-emerald-100 text-emerald-800",
  published: "bg-emerald-100 text-emerald-800",
  archived: "bg-slate-200 text-slate-700",
  superseded: "bg-slate-200 text-slate-700",
  suspended: "bg-amber-100 text-amber-800",
  paused: "bg-amber-100 text-amber-800",
  pending: "bg-amber-100 text-amber-800",
  reassign_needed: "bg-orange-100 text-orange-800",
  running: "bg-sky-100 text-sky-800",
  draft: "bg-sky-100 text-sky-800",
  failed: "bg-rose-100 text-rose-800",
  rejected: "bg-rose-100 text-rose-800",
};

export function StatusBadge({ status }: { status: string }) {
  const cls = COLORS[status] ?? "bg-slate-100 text-slate-700";
  return (
    <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${cls}`}>
      {status}
    </span>
  );
}
