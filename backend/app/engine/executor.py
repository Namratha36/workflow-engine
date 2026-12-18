import copy
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.db.session import tenant_session
from app.engine.nodes import NODE_HANDLERS, NodeResult
from app.engine.state_machine import transition_run_status
from app.models.run import NodeRun, WorkflowRun
from app.models.workflow import WorkflowVersion
from app.schemas.graph import GraphEdge, GraphNode, WorkflowGraph


def _find_next_node(
    edges: list[GraphEdge], source_id: str, handle: str
) -> str | None:
    for edge in edges:
        if edge.source == source_id and edge.source_handle == handle:
            return edge.target
    return None


async def execute_run(
    run_id: UUID,
    tenant_id: UUID,
    transport: httpx.AsyncBaseTransport | None = None,
    skip_ssrf_for_mock: bool = False,
) -> None:
    """Execute or resume a WorkflowRun, committing DB state after every node."""
    async with tenant_session(tenant_id) as session:
        run = (
            await session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
        ).scalar_one_or_none()
        if run is None or run.status in ("success", "failed", "paused"):
            return

        version = (
            await session.execute(
                select(WorkflowVersion).where(WorkflowVersion.id == run.version_id)
            )
        ).scalar_one()
        graph = WorkflowGraph.model_validate(version.graph)
        node_map: dict[str, GraphNode] = {n.id: n for n in graph.nodes}
        triggers = [n for n in graph.nodes if n.type == "trigger"]

        if run.status == "pending":
            run.status = transition_run_status(run.status, "running")
            run.started_at = datetime.now(UTC)
            if not run.context:
                run.context = {"trigger": {"payload": run.input_payload}, "nodes": {}}
            if not run.current_node_id and triggers:
                run.current_node_id = triggers[0].id

        current_node_id = run.current_node_id or (triggers[0].id if triggers else None)
        context = copy.deepcopy(run.context)

    if current_node_id is None or current_node_id not in node_map:
        async with tenant_session(tenant_id) as session:
            run = (
                await session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
            ).scalar_one()
            run.status = transition_run_status(run.status, "failed")
            run.error = "No valid start node found in workflow graph"
            run.finished_at = datetime.now(UTC)
        return

    runtime_opts: dict[str, Any] = {
        "transport": transport,
        "skip_ssrf_for_mock": skip_ssrf_for_mock,
    }

    for _ in range(settings.max_steps):
        node = node_map[current_node_id]

        # Step 1: Persist node_run(running) and current_node_id before executing node.
        async with tenant_session(tenant_id) as session:
            run = (
                await session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
            ).scalar_one()
            existing_nr = (
                await session.execute(
                    select(NodeRun)
                    .where(
                        NodeRun.run_id == run_id,
                        NodeRun.node_id == node.id,
                        NodeRun.status == "running",
                    )
                    .order_by(NodeRun.started_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if existing_nr is None:
                nr = NodeRun(
                    tenant_id=tenant_id,
                    run_id=run_id,
                    node_id=node.id,
                    node_type=node.type,
                    status="running",
                )
                session.add(nr)
                await session.flush()
                node_run_id = nr.id
            else:
                node_run_id = existing_nr.id
            run.current_node_id = node.id

        # Step 2: Execute node handler outside DB transaction.
        runtime_opts["tenant_id"] = tenant_id
        runtime_opts["run_id"] = run_id
        runtime_opts["node_run_id"] = node_run_id
        handler = NODE_HANDLERS.get(node.type)
        if handler is None:
            result = NodeResult(
                status="failed",
                handle="halt",
                error=f"Unknown node type: {node.type}",
            )
        else:
            try:
                result = await handler(node, context, runtime_opts)
            except Exception as exc:
                result = NodeResult(
                    status="failed",
                    handle="halt",
                    error=str(exc),
                )

        # Step 3: Persist node_run result, run.context, and transition/advance.
        async with tenant_session(tenant_id) as session:
            run = (
                await session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
            ).scalar_one()
            nr = (
                await session.execute(select(NodeRun).where(NodeRun.id == node_run_id))
            ).scalar_one()
            nr.status = result.status
            nr.input = result.node_input
            nr.output = result.output
            nr.error = result.error
            nr.attempt = result.attempt
            nr.finished_at = datetime.now(UTC)

            if result.output is not None or result.status == "success":
                new_ctx = copy.deepcopy(run.context)
                new_ctx.setdefault("nodes", {})[node.id] = {"output": result.output}
                run.context = new_ctx
                context = new_ctx

            if result.status == "failed" and result.handle == "halt":
                run.status = transition_run_status(run.status, "failed")
                run.error = result.error
                run.finished_at = datetime.now(UTC)
                return

            if result.status == "paused":
                run.status = transition_run_status(run.status, "paused")
                return

            next_id = _find_next_node(graph.edges, node.id, result.handle)
            if next_id is None:
                run.status = transition_run_status(run.status, "success")
                run.output = result.output
                run.finished_at = datetime.now(UTC)
                return

            if next_id not in node_map:
                run.status = transition_run_status(run.status, "failed")
                run.error = f"Target node '{next_id}' not found in graph"
                run.finished_at = datetime.now(UTC)
                return

            run.current_node_id = next_id
            current_node_id = next_id

    async with tenant_session(tenant_id) as session:
        run = (
            await session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
        ).scalar_one()
        run.status = transition_run_status(run.status, "failed")
        run.error = f"Exceeded MAX_STEPS ({settings.max_steps})"
        run.finished_at = datetime.now(UTC)
