from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, get_current_user
from app.api.workflows import _get_workflow_or_404
from app.db.session import tenant_session
from app.engine.executor import execute_run
from app.engine.service import create_run
from app.models.run import NodeRun, WorkflowRun
from app.models.workflow import WorkflowVersion
from app.schemas.run import NodeRunOut, TestRunRequest, WorkflowRunOut
from app.services.audit import log_audit

router = APIRouter(prefix="/workflows", tags=["runs"])


@router.post("/{workflow_id}/test-run", response_model=WorkflowRunOut)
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
