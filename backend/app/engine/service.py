import asyncio
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.executor import execute_run
from app.models.run import WorkflowRun
from app.models.workflow import Workflow, WorkflowVersion

_background_tasks: set[asyncio.Task[None]] = set()


async def create_run(
    session: AsyncSession,
    workflow: Workflow,
    version: WorkflowVersion,
    payload: dict[str, Any],
    mode: str = "sync",
    idempotency_key: str | None = None,
) -> tuple[WorkflowRun, bool]:
    """Create a WorkflowRun idempotently; returns (run, created)."""
    stmt = (
        pg_insert(WorkflowRun)
        .values(
            tenant_id=workflow.tenant_id,
            workflow_id=workflow.id,
            version_id=version.id,
            status="pending",
            mode=mode,
            idempotency_key=idempotency_key,
            input_payload=payload,
            context={"trigger": {"payload": payload}, "nodes": {}},
        )
        .on_conflict_do_nothing(
            index_elements=["tenant_id", "workflow_id", "idempotency_key"],
            index_where=text("idempotency_key IS NOT NULL"),
        )
        .returning(WorkflowRun.id)
    )
    inserted_id = (await session.execute(stmt)).scalar_one_or_none()
    if inserted_id is not None:
        run = (
            await session.execute(
                select(WorkflowRun).where(WorkflowRun.id == inserted_id)
            )
        ).scalar_one()
        return run, True

    # Conflict on idempotency_key: fetch the existing row (brief retry if concurrent TX uncommitted).
    for _ in range(20):
        existing = (
            await session.execute(
                select(WorkflowRun).where(
                    WorkflowRun.workflow_id == workflow.id,
                    WorkflowRun.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing, False
        await asyncio.sleep(0.02)

    raise RuntimeError("Idempotent run conflict could not be resolved")


def start_async(run_id: UUID, tenant_id: UUID) -> asyncio.Task[None]:
    """Schedule execute_run in the background and retain task reference."""
    task = asyncio.create_task(execute_run(run_id, tenant_id))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task
