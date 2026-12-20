import copy
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.state_machine import transition_run_status
from app.models.run import NodeRun, WorkflowRun
from app.models.task import Task
from app.models.workflow import WorkflowVersion
from app.schemas.graph import WorkflowGraph


async def resume_run(
    session: AsyncSession,
    run: WorkflowRun,
    task: Task,
    handle: str,
    output: dict[str, Any],
) -> bool:
    """Persist task node completion/rejection and advance run in caller's transaction.

    Returns True if execute_run should be scheduled after the caller commits.
    """
    node_run = (
        await session.execute(select(NodeRun).where(NodeRun.id == task.node_run_id))
    ).scalar_one()
    node_run.status = "success" if handle == "success" else "failed"
    node_run.output = output
    node_run.finished_at = datetime.now(UTC)

    new_ctx = copy.deepcopy(run.context)
    new_ctx.setdefault("nodes", {})[task.node_id] = {"output": output}
    run.context = new_ctx

    version = (
        await session.execute(
            select(WorkflowVersion).where(WorkflowVersion.id == run.version_id)
        )
    ).scalar_one()
    graph = WorkflowGraph.model_validate(version.graph)
    next_edge = next(
        (
            e
            for e in graph.edges
            if e.source == task.node_id and e.source_handle == handle
        ),
        None,
    )

    if next_edge is None:
        if handle == "success":
            run.status = transition_run_status(run.status, "success")
            run.output = output
        else:
            run.status = transition_run_status(run.status, "failed")
            run.error = "task rejected, no failure branch"
        run.finished_at = datetime.now(UTC)
        await session.flush()
        return False

    run.status = transition_run_status(run.status, "running")
    run.current_node_id = next_edge.target
    await session.flush()
    return True
