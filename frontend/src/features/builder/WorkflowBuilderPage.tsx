import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import {
  Background,
  Controls,
  ReactFlow,
  addEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type ReactFlowInstance,
} from "@xyflow/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { useToast } from "../../components/Toast";
import { getAuthState } from "../../hooks/useAuth";
import type {
  GraphEdge,
  GraphNode,
  NodeType,
  SourceHandle,
  TaskType,
  UserItem,
  ValidationError,
  Workflow,
  WorkflowGraph,
} from "../../types/api";
import { TestRunPanel, VersionsDrawer } from "./BuilderPanels";
import { NodeConfigPanel } from "./NodeConfigPanel";
import { WorkflowNodeCard, type BuilderNodeData } from "./WorkflowNodeCard";

const nodeTypes = { workflowNode: WorkflowNodeCard };

function defaultConfig(type: NodeType, firstTaskTypeId: string): Record<string, unknown> {
  if (type === "condition") {
    return { logic: "AND", expressions: [{ left: "{{trigger.payload.x}}", operator: "==", right: "" }] };
  }
  if (type === "webhook") {
    return {
      method: "POST",
      url: "https://example.com/webhook",
      headers: {},
      body: null,
      timeout_sec: 10,
      retry: { attempts: 1, backoff_sec: 1 },
      on_failure: "halt",
    };
  }
  if (type === "task") {
    return {
      task_type_id: firstTaskTypeId,
      assignee: { mode: "template", template: "{{trigger.payload.email}}" },
      title_template: "Review {{trigger.payload.id}}",
    };
  }
  return {};
}

export function WorkflowBuilderPage() {
  const { id: workflowId = "" } = useParams();
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const isAdmin = getAuthState().claims?.role === "admin";
  const rfInstance = useRef<ReactFlowInstance<Node<BuilderNodeData>, Edge> | null>(null);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node<BuilderNodeData>>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [errors, setErrors] = useState<ValidationError[]>([]);
  const [drawer, setDrawer] = useState<"none" | "versions" | "test">("none");

  const { data: workflow, isLoading } = useQuery<Workflow>({
    queryKey: ["workflow", workflowId],
    queryFn: async () => (await api.get(`/workflows/${workflowId}`)).data,
  });

  const { data: taskTypes = [] } = useQuery<TaskType[]>({
    queryKey: ["task-types"],
    queryFn: async () => (await api.get("/task-types")).data,
    enabled: isAdmin,
  });

  const { data: users = [] } = useQuery<UserItem[]>({
    queryKey: ["users"],
    queryFn: async () => (await api.get("/users")).data,
    enabled: isAdmin,
  });

  useEffect(() => {
    const graph = workflow?.draft_version?.graph;
    if (!graph) return;
    setNodes(
      graph.nodes.map((n) => ({
        id: n.id,
        type: "workflowNode",
        position: n.position,
        deletable: n.type !== "trigger",
        data: { nodeType: n.type, config: n.config as Record<string, unknown>, hasError: false },
      }))
    );
    setEdges(
      graph.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: e.source_handle,
        label: e.source_handle,
      }))
    );
    setDirty(false);
    setErrors([]);
  }, [workflow, setNodes, setEdges]);

  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  const errorNodeIds = useMemo(
    () => new Set(errors.map((e) => e.node_id).filter(Boolean) as string[]),
    [errors]
  );

  const renderedNodes = useMemo(
    () =>
      nodes.map((n) => ({
        ...n,
        data: { ...n.data, hasError: errorNodeIds.has(n.id) },
      })),
    [nodes, errorNodeIds]
  );

  const toBackendGraph = useCallback((): WorkflowGraph => {
    const gNodes: GraphNode[] = nodes.map((n) => ({
      id: n.id,
      type: n.data.nodeType,
      position: n.position,
      config: n.data.config,
    }));
    const gEdges: GraphEdge[] = edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      source_handle: ((e.sourceHandle as SourceHandle) || "default"),
    }));
    return { nodes: gNodes, edges: gEdges };
  }, [nodes, edges]);

  const saveDraft = useMutation({
    mutationFn: async () =>
      (await api.put(`/workflows/${workflowId}/draft`, { graph: toBackendGraph() })).data,
    onSuccess: (data) => {
      setDirty(false);
      setErrors(data.warnings ?? []);
      pushToast("success", data.warnings?.length ? `Draft saved (${data.warnings.length} warnings)` : "Draft saved");
      qc.invalidateQueries({ queryKey: ["workflow", workflowId] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const validateDraft = useMutation({
    mutationFn: async () =>
      (await api.post(`/workflows/${workflowId}/validate`, { graph: toBackendGraph() })).data,
    onSuccess: (data) => {
      setErrors(data.errors ?? []);
      if (data.valid) pushToast("success", "Graph is valid");
      else pushToast("error", `${data.errors.length} validation error(s)`);
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const publishWf = useMutation({
    mutationFn: async () => {
      if (dirty) {
        await api.put(`/workflows/${workflowId}/draft`, { graph: toBackendGraph() });
      }
      return (await api.post(`/workflows/${workflowId}/publish`)).data;
    },
    onSuccess: (v) => {
      setDirty(false);
      setErrors([]);
      pushToast("success", `Published v${v.version_number}`);
      qc.invalidateQueries({ queryKey: ["workflow", workflowId] });
    },
    onError: (e: unknown) => {
      const detail = (e as { response?: { data?: { detail?: ValidationError[] } } })?.response?.data?.detail;
      if (Array.isArray(detail)) setErrors(detail);
      pushToast("error", extractErrorMessage(e));
    },
  });

  const onConnect = useCallback(
    (params: Connection) => {
      setEdges((eds) =>
        addEdge(
          {
            ...params,
            id: `e-${crypto.randomUUID().slice(0, 8)}`,
            label: params.sourceHandle || "default",
          },
          eds
        )
      );
      setDirty(true);
    },
    [setEdges]
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      const nodeType = e.dataTransfer.getData("application/wf-node") as NodeType;
      if (!nodeType || nodeType === "trigger" || !rfInstance.current) return;
      const position = rfInstance.current.screenToFlowPosition({ x: e.clientX, y: e.clientY });
      const newNode: Node<BuilderNodeData> = {
        id: `${nodeType}-${crypto.randomUUID().slice(0, 8)}`,
        type: "workflowNode",
        position,
        data: { nodeType, config: defaultConfig(nodeType, taskTypes[0]?.id ?? ""), hasError: false },
      };
      setNodes((nds) => nds.concat(newNode));
      setSelectedNodeId(newNode.id);
      setDirty(true);
    },
    [setNodes, taskTypes]
  );

  const selectedNode = nodes.find((n) => n.id === selectedNodeId);

  if (isLoading) return <p className="text-sm text-slate-500">Loading builder...</p>;

  return (
    <div className="h-[calc(100vh-7rem)] flex flex-col border border-slate-200 rounded-lg bg-white overflow-hidden">
      <div className="px-4 py-2.5 border-b border-slate-200 flex items-center justify-between gap-2 bg-slate-50">
        <div className="flex items-center gap-2">
          <span className="font-bold text-sm">{workflow?.name}</span>
          {dirty && (
            <span className="text-xs px-2 py-0.5 rounded bg-amber-100 text-amber-800">
              Unsaved changes
            </span>
          )}
        </div>
        <div className="flex items-center gap-2 text-xs">
          <button type="button" onClick={() => saveDraft.mutate()} className="px-3 py-1.5 rounded border border-slate-300 bg-white hover:bg-slate-100">
            Save Draft
          </button>
          <button type="button" onClick={() => validateDraft.mutate()} className="px-3 py-1.5 rounded border border-slate-300 bg-white hover:bg-slate-100">
            Validate
          </button>
          <button type="button" onClick={() => publishWf.mutate()} className="px-3 py-1.5 rounded bg-indigo-600 text-white hover:bg-indigo-700 font-medium">
            Publish
          </button>
          <button type="button" onClick={() => setDrawer(drawer === "versions" ? "none" : "versions")} className="px-3 py-1.5 rounded border border-slate-300 bg-white hover:bg-slate-100">
            Versions
          </button>
          <button type="button" onClick={() => setDrawer(drawer === "test" ? "none" : "test")} className="px-3 py-1.5 rounded border border-slate-300 bg-white hover:bg-slate-100">
            Test
          </button>
        </div>
      </div>

      {errors.length > 0 && (
        <div className="px-4 py-2 bg-rose-50 border-b border-rose-200 text-xs text-rose-800 space-y-1 max-h-28 overflow-y-auto">
          {errors.map((err, i) => (
            <button
              key={i}
              type="button"
              onClick={() => err.node_id && setSelectedNodeId(err.node_id)}
              className="block text-left hover:underline"
            >
              [{err.code}] {err.node_id ? `(${err.node_id}) ` : ""}{err.message}
            </button>
          ))}
        </div>
      )}

      <div className="flex-1 flex min-h-0">
        <div className="w-40 border-r border-slate-200 p-3 space-y-2 bg-slate-50 text-xs">
          <div className="font-semibold uppercase text-slate-400 text-[11px]">Palette</div>
          {(["condition", "webhook", "task"] as NodeType[]).map((t) => (
            <div
              key={t}
              draggable
              onDragStart={(e) => e.dataTransfer.setData("application/wf-node", t)}
              className="p-2 bg-white border border-slate-300 rounded cursor-grab font-medium capitalize hover:border-indigo-500"
            >
              + {t}
            </div>
          ))}
          <p className="text-[11px] text-slate-400 pt-2">
            Drag onto canvas. Press Delete to remove selected node or edge.
          </p>
        </div>

        <div className="flex-1 min-w-0" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
          <ReactFlow
            nodes={renderedNodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onInit={(inst) => { rfInstance.current = inst; }}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeDragStop={() => setDirty(true)}
            onNodesDelete={() => setDirty(true)}
            onEdgesDelete={() => setDirty(true)}
            onConnect={onConnect}
            onNodeClick={(_, n) => setSelectedNodeId(n.id)}
            onPaneClick={() => setSelectedNodeId(null)}
            deleteKeyCode={["Backspace", "Delete"]}
            fitView
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>

        {selectedNode && drawer === "none" && (
          <NodeConfigPanel
            nodeId={selectedNode.id}
            nodeType={selectedNode.data.nodeType}
            config={selectedNode.data.config}
            taskTypes={taskTypes}
            users={users}
            onChange={(nextCfg) => {
              setNodes((nds) =>
                nds.map((n) =>
                  n.id === selectedNode.id ? { ...n, data: { ...n.data, config: nextCfg } } : n
                )
              );
              setDirty(true);
            }}
            onDelete={() => {
              setNodes((nds) => nds.filter((n) => n.id !== selectedNode.id));
              setEdges((eds) =>
                eds.filter((e) => e.source !== selectedNode.id && e.target !== selectedNode.id)
              );
              setSelectedNodeId(null);
              setDirty(true);
            }}
          />
        )}

        {drawer === "versions" && (
          <VersionsDrawer
            workflowId={workflowId}
            onClose={() => setDrawer("none")}
            onRolledBack={() => qc.invalidateQueries({ queryKey: ["workflow", workflowId] })}
          />
        )}

        {drawer === "test" && (
          <TestRunPanel workflowId={workflowId} onClose={() => setDrawer("none")} />
        )}
      </div>
    </div>
  );
}
