import { useParams, Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import type { WorkflowRun } from "../../types/api";

export function RunDetailPage() {
  const { id = "" } = useParams();

  const { data: run, isLoading, isError, error } = useQuery<WorkflowRun>({
    queryKey: ["run", id],
    queryFn: async () => (await api.get(`/runs/${id}`)).data,
    refetchInterval: (q) => {
      const st = q.state.data?.status;
      if (st === "running" || st === "pending") return 2000;
      if (st === "paused") return 5000;
      return false;
    },
  });

  if (isLoading) return <p className="text-sm text-slate-500">Loading run...</p>;
  if (isError || !run) {
    return (
      <p className="text-sm text-rose-600">
        {isError ? extractErrorMessage(error) : "Run not found"}
      </p>
    );
  }

  const durationMs =
    run.started_at && run.finished_at
      ? new Date(run.finished_at).getTime() - new Date(run.started_at).getTime()
      : null;

  const pausedNr = run.status === "paused" ? run.node_runs.find((nr) => nr.status === "paused") : null;
  const pausedTaskId = (pausedNr?.output as { task_id?: string } | null)?.task_id;

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="bg-white border border-slate-200 rounded-lg p-4 flex items-center justify-between">
        <div>
          <h1 className="text-lg font-bold font-mono">{run.id}</h1>
          <div className="text-xs text-slate-500 mt-1">
            Mode: {run.mode} · Duration: {durationMs !== null ? `${durationMs} ms` : "in progress"}
          </div>
        </div>
        <div className="flex items-center gap-3">
          {pausedTaskId && (
            <Link
              to={`/tasks/${pausedTaskId}`}
              className="px-3 py-1.5 rounded bg-amber-600 text-white text-xs font-medium hover:bg-amber-700"
            >
              Open Pending Task
            </Link>
          )}
          <StatusBadge status={run.status} />
        </div>
      </div>

      {run.error && (
        <div className="p-3 rounded bg-rose-50 border border-rose-200 text-sm text-rose-800">
          {run.error}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-lg p-4">
        <h2 className="text-sm font-semibold mb-2">Input Payload</h2>
        <pre className="text-xs bg-slate-50 p-3 rounded overflow-x-auto">
          {JSON.stringify(run.input_payload, null, 2)}
        </pre>
      </div>

      <div className="space-y-3">
        <h2 className="text-sm font-semibold">Step Timeline</h2>
        {run.node_runs.map((nr) => {
          const stepDur =
            nr.finished_at
              ? new Date(nr.finished_at).getTime() - new Date(nr.started_at).getTime()
              : null;
          return (
            <div key={nr.id} className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <div className="flex items-center justify-between">
                <div className="text-sm font-semibold">
                  {nr.node_id}{" "}
                  <span className="text-xs font-normal text-slate-500">
                    ({nr.node_type}, attempt {nr.attempt}, {stepDur !== null ? `${stepDur} ms` : "running"})
                  </span>
                </div>
                <StatusBadge status={nr.status} />
              </div>
              {nr.error && <div className="text-xs text-rose-600">{nr.error}</div>}
              {nr.input !== null && (
                <details className="text-xs">
                  <summary className="cursor-pointer text-slate-600">Input</summary>
                  <pre className="mt-1 bg-slate-50 p-2 rounded overflow-x-auto">
                    {JSON.stringify(nr.input, null, 2)}
                  </pre>
                </details>
              )}
              {nr.output !== null && nr.output !== undefined ? (
                <details open className="text-xs">
                  <summary className="cursor-pointer text-slate-600 font-medium">Output</summary>
                  <pre className="mt-1 bg-slate-50 p-2 rounded overflow-x-auto">
                    {JSON.stringify(nr.output, null, 2)}
                  </pre>
                </details>
              ) : (
                <div className="text-xs text-slate-400">No output</div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
