import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, get_current_user
from app.core.config import settings
from app.models.workflow import Workflow, WorkflowVersion
from app.schemas.graph import default_empty_graph
from app.schemas.run import WebhookInfoOut
from app.schemas.workflow import (
    WorkflowCreate,
    WorkflowOut,
    WorkflowUpdate,
    WorkflowVersionOut,
)
from app.services.audit import log_audit

router = APIRouter(prefix="/workflows", tags=["workflows"])


async def _get_workflow_or_404(session: AsyncSession, workflow_id: UUID) -> Workflow:
    wf = (
        await session.execute(select(Workflow).where(Workflow.id == workflow_id))
    ).scalar_one_or_none()
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
    return wf


async def _get_draft_version(
    session: AsyncSession, workflow_id: UUID
) -> WorkflowVersion | None:
    return (
        await session.execute(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == workflow_id,
                WorkflowVersion.state == "draft",
            )
        )
    ).scalar_one_or_none()


@router.post("", response_model=WorkflowOut, status_code=status.HTTP_201_CREATED)
async def create_workflow(
    body: WorkflowCreate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowOut:
    wf = Workflow(
        tenant_id=user.tenant_id,
        name=body.name,
        webhook_token=secrets.token_urlsafe(32),
        created_by=user.user_id,
    )
    session.add(wf)
    await session.flush()

    draft = WorkflowVersion(
        tenant_id=user.tenant_id,
        workflow_id=wf.id,
        version_number=1,
        state="draft",
        graph=default_empty_graph(),
        created_by=user.user_id,
    )
    session.add(draft)
    await session.flush()

    await log_audit(
        session=session,
        user=user,
        action="workflow.create",
        resource_type="workflow",
        resource_id=wf.id,
        details={"name": wf.name},
    )
    out = WorkflowOut.model_validate(wf)
    out.draft_version = WorkflowVersionOut.model_validate(draft)
    return out


@router.get("", response_model=list[WorkflowOut])
async def list_workflows(
    session: AsyncSession = Depends(get_authed_session),
) -> list[WorkflowOut]:
    rows = (
        await session.execute(select(Workflow).order_by(Workflow.created_at.desc()))
    ).scalars().all()
    return [WorkflowOut.model_validate(w) for w in rows]


@router.get("/{workflow_id}", response_model=WorkflowOut)
async def get_workflow(
    workflow_id: UUID,
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowOut:
    wf = await _get_workflow_or_404(session, workflow_id)
    draft = await _get_draft_version(session, wf.id)
    out = WorkflowOut.model_validate(wf)
    if draft is not None:
        out.draft_version = WorkflowVersionOut.model_validate(draft)
    return out


@router.patch("/{workflow_id}", response_model=WorkflowOut)
async def rename_workflow(
    workflow_id: UUID,
    body: WorkflowUpdate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowOut:
    wf = await _get_workflow_or_404(session, workflow_id)
    wf.name = body.name
    await session.flush()
    await log_audit(
        session=session,
        user=user,
        action="workflow.rename",
        resource_type="workflow",
        resource_id=wf.id,
        details={"name": wf.name},
    )
    return WorkflowOut.model_validate(wf)


@router.post("/{workflow_id}/duplicate", response_model=WorkflowOut, status_code=status.HTTP_201_CREATED)
async def duplicate_workflow(
    workflow_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowOut:
    src = await _get_workflow_or_404(session, workflow_id)
    latest = (
        await session.execute(
            select(WorkflowVersion)
            .where(WorkflowVersion.workflow_id == src.id)
            .order_by(WorkflowVersion.version_number.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    graph = latest.graph if latest is not None else default_empty_graph()

    dup = Workflow(
        tenant_id=user.tenant_id,
        name=f"{src.name} (Copy)",
        webhook_token=secrets.token_urlsafe(32),
        created_by=user.user_id,
    )
    session.add(dup)
    await session.flush()

    draft = WorkflowVersion(
        tenant_id=user.tenant_id,
        workflow_id=dup.id,
        version_number=1,
        state="draft",
        graph=graph,
        created_by=user.user_id,
    )
    session.add(draft)
    await session.flush()

    await log_audit(
        session=session,
        user=user,
        action="workflow.duplicate",
        resource_type="workflow",
        resource_id=dup.id,
        details={"source_workflow_id": str(src.id)},
    )
    out = WorkflowOut.model_validate(dup)
    out.draft_version = WorkflowVersionOut.model_validate(draft)
    return out


@router.post("/{workflow_id}/archive", response_model=WorkflowOut)
async def archive_workflow(
    workflow_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowOut:
    wf = await _get_workflow_or_404(session, workflow_id)
    wf.status = "archived"
    await session.flush()
    await log_audit(
        session=session,
        user=user,
        action="workflow.archive",
        resource_type="workflow",
        resource_id=wf.id,
        details={"status": "archived"},
    )
    return WorkflowOut.model_validate(wf)


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(
    workflow_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> None:
    wf = await _get_workflow_or_404(session, workflow_id)
    await session.delete(wf)
    await session.flush()
    await log_audit(
        session=session,
        user=user,
        action="workflow.delete",
        resource_type="workflow",
        resource_id=workflow_id,
        details={"name": wf.name},
    )


@router.get("/{workflow_id}/webhook-info", response_model=WebhookInfoOut)
async def get_webhook_info(
    workflow_id: UUID,
    session: AsyncSession = Depends(get_authed_session),
) -> WebhookInfoOut:
    """Return full webhook URL and sample sync/async curl commands."""
    wf = await _get_workflow_or_404(session, workflow_id)
    base = settings.base_url.rstrip("/")
    url = f"{base}/hooks/{wf.webhook_token}"
    sync_curl = (
        f"curl -X POST '{url}?mode=sync' "
        f"-H 'Content-Type: application/json' "
        f"-d '{{\"example\": true}}'"
    )
    async_curl = (
        f"curl -X POST '{url}?mode=async' "
        f"-H 'Content-Type: application/json' "
        f"-H 'Idempotency-Key: req-123' "
        f"-d '{{\"example\": true}}'"
    )
    return WebhookInfoOut(
        webhook_url=url,
        sync_curl=sync_curl,
        async_curl=async_curl,
    )
