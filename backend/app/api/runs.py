from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, get_current_user
from app.api.workflows import _get_workflow_or_404
from app.db.session import tenant_session
from app.engine.executor import execute_run
from app.engine.service import create_run
from app.models.run import NodeRun, WorkflowRun
from app.models.workflow import WorkflowVersion
from app.schemas.run import (
    NodeRunOut,
    RunHistoryItem,
    RunHistoryPage,
    TestRunRequest,
    WorkflowRunOut,
)
from app.services.audit import log_audit

router = APIRouter(tags=["runs"])


def _duration_ms(started_at: datetime | None, finished_at: datetime | None) -> int | None:
    if started_at is None or finished_at is None:
        return None
    return int((finished_at - started_at).total_seconds() * 1000)


@router.get("/runs", response_model=RunHistoryPage)
async def list_runs(
    status_filter: str | None = Query(default=None, alias="status"),
    workflow_id: UUID | None = Query(default=None),
    from_dt: datetime | None = Query(default=None, alias="from"),
    to_dt: datetime | None = Query(default=None, alias="to"),
    cursor: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    session: AsyncSession = Depends(get_authed_session),
) -> RunHistoryPage:
    """List tenant-scoped workflow runs with filters and cursor pagination."""
    stmt = select(WorkflowRun)
    if status_filter is not None:
        stmt = stmt.where(WorkflowRun.status == status_filter)
    if workflow_id is not None:
        stmt = stmt.where(WorkflowRun.workflow_id == workflow_id)
    if from_dt is not None:
        stmt = stmt.where(WorkflowRun.created_at >= from_dt)
    if to_dt is not None:
        stmt = stmt.where(WorkflowRun.created_at <= to_dt)
    if cursor is not None:
        stmt = stmt.where(WorkflowRun.created_at < cursor)

    rows = (
        await session.execute(
            stmt.order_by(WorkflowRun.created_at.desc()).limit(limit + 1)
        )
    ).scalars().all()

    has_more = len(rows) > limit
    page_rows = rows[:limit]
    items = [
        RunHistoryItem(
            id=r.id,
            workflow_id=r.workflow_id,
            status=r.status,
            mode=r.mode,
            started_at=r.started_at,
            finished_at=r.finished_at,
            duration_ms=_duration_ms(r.started_at, r.finished_at),
            created_at=r.created_at,
        )
        for r in page_rows
    ]
    next_cursor = page_rows[-1].created_at if has_more and page_rows else None
    return RunHistoryPage(items=items, next_cursor=next_cursor)


@router.get("/runs/{run_id}", response_model=WorkflowRunOut)
async def get_run_detail(
    run_id: UUID,
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowRunOut:
    """Return a single workflow run with its ordered node_runs."""
    run = (
        await session.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    node_runs = (
        await session.execute(
            select(NodeRun)
            .where(NodeRun.run_id == run.id)
            .order_by(NodeRun.started_at.asc())
        )
    ).scalars().all()
    out = WorkflowRunOut.model_validate(run)
    out.node_runs = [NodeRunOut.model_validate(nr) for nr in node_runs]
    return out


@router.post("/workflows/{workflow_id}/test-run", response_model=WorkflowRunOut)
async def test_run_workflow(
    workflow_id: UUID,
    body: TestRunRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowRunOut:
    """Execute a workflow's published version synchronously for testing."""
    wf = await _get_workflow_or_404(session, workflow_id)
    if wf.current_published_version_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Workflow has no published version",
        )

    version = (
        await session.execute(
            select(WorkflowVersion).where(
                WorkflowVersion.id == wf.current_published_version_id
            )
        )
    ).scalar_one()

    run, _ = await create_run(
        session=session,
        workflow=wf,
        version=version,
        payload=body.payload,
        mode="sync",
    )
    await log_audit(
        session=session,
        user=user,
        action="workflow.test_run",
        resource_type="workflow_run",
        resource_id=run.id,
        details={"workflow_id": str(wf.id), "version_id": str(version.id)},
    )
    await session.commit()

    await execute_run(run.id, user.tenant_id)

    async with tenant_session(user.tenant_id) as read_session:
        finished_run = (
            await read_session.execute(
                select(WorkflowRun).where(WorkflowRun.id == run.id)
            )
        ).scalar_one()
        node_runs = (
            await read_session.execute(
                select(NodeRun)
                .where(NodeRun.run_id == run.id)
                .order_by(NodeRun.started_at.asc())
            )
        ).scalars().all()
        out = WorkflowRunOut.model_validate(finished_run)
        out.node_runs = [NodeRunOut.model_validate(nr) for nr in node_runs]
        return out
