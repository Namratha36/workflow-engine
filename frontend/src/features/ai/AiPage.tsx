import { useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Background, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import { useToast } from "../../components/Toast";
import type { ValidationError, WorkflowGraph } from "../../types/api";
import { WorkflowNodeCard, type BuilderNodeData } from "../builder/WorkflowNodeCard";

interface AiMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  type: "text" | "question" | "workflow" | "error";
  content: Record<string, unknown>;
  created_at: string;
}

interface AiConversation {
  id: string;
  title: string;
  status: "active" | "accepted" | "discarded";
  current_graph: WorkflowGraph | null;
  workflow_id: string | null;
  created_at: string;
  messages?: AiMessage[];
}

const previewNodeTypes = { workflowNode: WorkflowNodeCard };

function WorkflowPreview({ graph }: { graph: WorkflowGraph }) {
  const nodes: Node<BuilderNodeData>[] = useMemo(
    () =>
      graph.nodes.map((n) => ({
        id: n.id,
        type: "workflowNode",
        position: n.position,
        draggable: false,
        selectable: false,
        connectable: false,
        data: { nodeType: n.type, config: n.config as Record<string, unknown>, hasError: false },
      })),
    [graph]
  );

  const edges: Edge[] = useMemo(
    () =>
      graph.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: e.source_handle,
        label: e.source_handle,
      })),
    [graph]
  );

  return (
    <div className="h-64 border border-slate-200 rounded bg-slate-50">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={previewNodeTypes}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        fitView
      >
        <Background />
      </ReactFlow>
    </div>
  );
}

export function AiPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const inputRef = useRef<HTMLInputElement | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [lastFailedMsg, setLastFailedMsg] = useState<string | null>(null);

  const { data: conversations = [] } = useQuery<AiConversation[]>({
    queryKey: ["ai-conversations"],
    queryFn: async () => (await api.get("/ai/conversations")).data,
  });

  const activeId = selectedId ?? conversations[0]?.id ?? null;

  const { data: activeConv } = useQuery<AiConversation>({
    queryKey: ["ai-conversation", activeId],
    queryFn: async () => (await api.get(`/ai/conversations/${activeId}`)).data,
    enabled: Boolean(activeId),
  });

  const createConv = useMutation({
    mutationFn: async () => (await api.post("/ai/conversations", { title: "New Workflow Chat" })).data as AiConversation,
    onSuccess: (conv) => {
      setSelectedId(conv.id);
      setLastFailedMsg(null);
      qc.invalidateQueries({ queryKey: ["ai-conversations"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const sendMsg = useMutation({
    mutationFn: async (text: string) => {
      let cid = activeId;
      if (!cid) {
        const created = (await api.post("/ai/conversations", { title: text.slice(0, 60) })).data as AiConversation;
        cid = created.id;
        setSelectedId(cid);
      }
      return (await api.post(`/ai/conversations/${cid}/messages`, { content: text })).data;
    },
    onSuccess: () => {
      setInput("");
      setLastFailedMsg(null);
      qc.invalidateQueries({ queryKey: ["ai-conversations"] });
      qc.invalidateQueries({ queryKey: ["ai-conversation", activeId] });
    },
    onError: (e: unknown, text: string) => {
      const status = (e as { response?: { status?: number } })?.response?.status;
      if (status === 502) {
        setLastFailedMsg(text);
      }
      pushToast("error", extractErrorMessage(e));
    },
  });

  const acceptMut = useMutation({
    mutationFn: async (cid: string) =>
      (await api.post(`/ai/conversations/${cid}/accept`)).data as { workflow_id: string },
    onSuccess: (res) => {
      pushToast("success", "Draft workflow created");
      qc.invalidateQueries({ queryKey: ["ai-conversations"] });
      navigate(`/workflows/${res.workflow_id}`);
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const discardMut = useMutation({
    mutationFn: async (cid: string) => api.post(`/ai/conversations/${cid}/discard`),
    onSuccess: () => {
      pushToast("success", "Conversation discarded");
      qc.invalidateQueries({ queryKey: ["ai-conversations"] });
      qc.invalidateQueries({ queryKey: ["ai-conversation", activeId] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const messages = activeConv?.messages ?? [];
  const isActive = !activeConv || activeConv.status === "active";

  return (
    <div className="h-[calc(100vh-7rem)] flex border border-slate-200 rounded-lg bg-white overflow-hidden">
      <aside className="w-60 border-r border-slate-200 bg-slate-50 flex flex-col p-3 gap-2 shrink-0">
        <button
          type="button"
          onClick={() => createConv.mutate()}
          className="w-full py-2 px-3 bg-indigo-600 text-white rounded text-xs font-medium hover:bg-indigo-700"
        >
          + New chat
        </button>
        <div className="flex-1 overflow-y-auto space-y-1">
          {conversations.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => { setSelectedId(c.id); setLastFailedMsg(null); }}
              className={`w-full text-left px-2.5 py-2 rounded text-xs flex items-center justify-between gap-2 ${
                c.id === activeId ? "bg-indigo-50 text-indigo-800 font-semibold" : "hover:bg-slate-100"
              }`}
            >
              <span className="truncate">{c.title}</span>
              <StatusBadge status={c.status} />
            </button>
          ))}
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2 bg-sky-50 border-b border-sky-200 text-xs text-sky-900">
          AI suggestions are drafts. Review in the builder, then publish.
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 && (
            <div className="text-center text-sm text-slate-500 py-12">
              Describe the workflow you want to build (triggers, conditions, webhooks, human tasks).
            </div>
          )}

          {messages.map((m) => (
            <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-2xl rounded-lg p-3 text-sm ${
                  m.role === "user"
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 text-slate-900 w-full"
                }`}
              >
                {m.type === "text" && <div>{String(m.content.text ?? "")}</div>}

                {m.type === "question" && (
                  <div className="space-y-1.5">
                    <div className="font-semibold text-xs uppercase text-slate-500">
                      Clarification Needed
                    </div>
                    <ol className="list-decimal list-inside space-y-1">
                      {((m.content.questions as string[]) ?? []).map((q, idx) => (
                        <li key={idx}>{q}</li>
                      ))}
                    </ol>
                  </div>
                )}

                {m.type === "error" && (
                  <div className="space-y-1 text-rose-700 text-xs">
                    <div className="font-semibold">Validation Errors</div>
                    {((m.content.errors as ValidationError[]) ?? []).map((err, i) => (
                      <div key={i}>[{err.code}] {err.message}</div>
                    ))}
                  </div>
                )}

                {m.type === "workflow" && (
                  <div className="space-y-3">
                    <div>
                      <div className="font-bold">{String(m.content.name ?? "Generated Workflow")}</div>
                      {Boolean(m.content.description) && (
                        <p className="text-xs text-slate-600">{String(m.content.description)}</p>
                      )}
                    </div>
                    <WorkflowPreview graph={m.content.graph as WorkflowGraph} />
                    {isActive && activeConv && (
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => acceptMut.mutate(activeConv.id)}
                          disabled={acceptMut.isPending}
                          className="px-3 py-1.5 bg-emerald-600 text-white rounded text-xs font-medium hover:bg-emerald-700"
                        >
                          Accept
                        </button>
                        <button
                          type="button"
                          onClick={() => inputRef.current?.focus()}
                          className="px-3 py-1.5 border border-slate-300 bg-white rounded text-xs font-medium hover:bg-slate-50"
                        >
                          Modify
                        </button>
                        <button
                          type="button"
                          onClick={() => discardMut.mutate(activeConv.id)}
                          className="px-3 py-1.5 border border-rose-300 text-rose-700 bg-white rounded text-xs font-medium hover:bg-rose-50"
                        >
                          Discard
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}

          {sendMsg.isPending && (
            <div className="text-xs text-slate-500 italic">AI assistant is thinking...</div>
          )}

          {lastFailedMsg && (
            <div className="p-3 bg-rose-50 border border-rose-200 rounded flex items-center justify-between text-xs text-rose-800">
              <span>AI service unavailable (502).</span>
              <button
                type="button"
                onClick={() => sendMsg.mutate(lastFailedMsg)}
                className="px-3 py-1 bg-rose-600 text-white rounded font-medium"
              >
                Retry
              </button>
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (input.trim() && !sendMsg.isPending) sendMsg.mutate(input.trim());
          }}
          className="p-3 border-t border-slate-200 flex gap-2"
        >
          <input
            ref={inputRef}
            disabled={!isActive || sendMsg.isPending}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              isActive
                ? "Describe a workflow or ask for modifications..."
                : `Conversation is ${activeConv?.status}`
            }
            className="flex-1 border border-slate-300 rounded px-3 py-2 text-sm disabled:bg-slate-100"
          />
          <button
            type="submit"
            disabled={!isActive || sendMsg.isPending || !input.trim()}
            className="px-4 py-2 bg-indigo-600 text-white rounded text-sm font-medium hover:bg-indigo-700 disabled:opacity-50"
          >
            Send
          </button>
        </form>
      </div>
    </div>
  );
}
