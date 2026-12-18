from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, get_current_user
from app.api.workflows import _get_draft_version, _get_workflow_or_404
from app.engine.validator import SessionTenantLookup, validate_graph
from app.models.workflow import WorkflowVersion
from app.schemas.workflow import (
    DraftSaveRequest,
    DraftSaveResponse,
    ValidateRequest,
    ValidateResponse,
    WorkflowVersionOut,
)
from app.services.audit import log_audit

router = APIRouter(prefix="/workflows", tags=["workflow-versions"])


async def _next_version_number(session: AsyncSession, workflow_id: UUID) -> int:
    max_num = await session.scalar(
        select(func.coalesce(func.max(WorkflowVersion.version_number), 0)).where(
            WorkflowVersion.workflow_id == workflow_id
        )
    )
    return int(max_num or 0) + 1


@router.put("/{workflow_id}/draft", response_model=DraftSaveResponse)
async def save_draft(
    workflow_id: UUID,
    body: DraftSaveRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> DraftSaveResponse:
    wf = await _get_workflow_or_404(session, workflow_id)
    lookup = SessionTenantLookup(session)

    structural_errors = await validate_graph(body.graph, lookup, strict=False)
    if structural_errors:
        raise HTTPException(
            status_code=422,
            detail=[e.model_dump() for e in structural_errors],
        )

    draft = await _get_draft_version(session, wf.id)
    if draft is None:
        next_num = await _next_version_number(session, wf.id)
        draft = WorkflowVersion(
            tenant_id=user.tenant_id,
            workflow_id=wf.id,
            version_number=next_num,
            state="draft",
            graph=body.graph,
            created_by=user.user_id,
        )
        session.add(draft)
    else:
        draft.graph = body.graph

    await session.flush()
    await log_audit(
        session=session,
        user=user,
        action="workflow.draft.save",
        resource_type="workflow_version",
        resource_id=draft.id,
        details={"workflow_id": str(wf.id), "version_number": draft.version_number},
    )

    warnings = await validate_graph(body.graph, lookup, strict=True)
    return DraftSaveResponse(
        version=WorkflowVersionOut.model_validate(draft),
        warnings=warnings,
    )


@router.post("/{workflow_id}/validate", response_model=ValidateResponse)
async def validate_workflow(
    workflow_id: UUID,
    body: ValidateRequest | None = None,
    session: AsyncSession = Depends(get_authed_session),
) -> ValidateResponse:
    wf = await _get_workflow_or_404(session, workflow_id)
    graph = body.graph if (body is not None and body.graph is not None) else None
    if graph is None:
        draft = await _get_draft_version(session, wf.id)
        if draft is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No draft version found to validate",
            )
        graph = draft.graph

    errors = await validate_graph(graph, SessionTenantLookup(session), strict=True)
    return ValidateResponse(valid=len(errors) == 0, errors=errors)


@router.post("/{workflow_id}/publish", response_model=WorkflowVersionOut)
async def publish_workflow(
    workflow_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowVersionOut:
    wf = await _get_workflow_or_404(session, workflow_id)
    draft = await _get_draft_version(session, wf.id)
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No draft version available to publish",
        )

    errors = await validate_graph(draft.graph, SessionTenantLookup(session), strict=True)
    if errors:
        raise HTTPException(
            status_code=422,
            detail=[e.model_dump() for e in errors],
        )

    current_pub = (
        await session.execute(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == wf.id,
                WorkflowVersion.state == "published",
            )
        )
    ).scalar_one_or_none()
    if current_pub is not None:
        current_pub.state = "superseded"

    draft.state = "published"
    draft.published_at = datetime.now(UTC)
    wf.current_published_version_id = draft.id
    await session.flush()

    await log_audit(
        session=session,
        user=user,
        action="workflow.publish",
        resource_type="workflow_version",
        resource_id=draft.id,
        details={"workflow_id": str(wf.id), "version_number": draft.version_number},
    )
    return WorkflowVersionOut.model_validate(draft)


@router.get("/{workflow_id}/versions", response_model=list[WorkflowVersionOut])
async def list_versions(
    workflow_id: UUID,
    session: AsyncSession = Depends(get_authed_session),
) -> list[WorkflowVersionOut]:
    wf = await _get_workflow_or_404(session, workflow_id)
    rows = (
        await session.execute(
            select(WorkflowVersion)
            .where(WorkflowVersion.workflow_id == wf.id)
            .order_by(WorkflowVersion.version_number.desc())
        )
    ).scalars().all()
    return [WorkflowVersionOut.model_validate(r) for r in rows]


@router.post("/{workflow_id}/rollback/{version_id}", response_model=WorkflowVersionOut)
async def rollback_workflow(
    workflow_id: UUID,
    version_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> WorkflowVersionOut:
    wf = await _get_workflow_or_404(session, workflow_id)
    target = (
        await session.execute(
            select(WorkflowVersion).where(
                WorkflowVersion.id == version_id,
                WorkflowVersion.workflow_id == wf.id,
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target workflow version not found",
        )

    current_pub = (
        await session.execute(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == wf.id,
                WorkflowVersion.state == "published",
            )
        )
    ).scalar_one_or_none()
    if current_pub is not None:
        current_pub.state = "superseded"

    next_num = await _next_version_number(session, wf.id)
    new_pub = WorkflowVersion(
        tenant_id=user.tenant_id,
        workflow_id=wf.id,
        version_number=next_num,
        state="published",
        graph=target.graph,
        published_at=datetime.now(UTC),
        created_by=user.user_id,
    )
    session.add(new_pub)
    await session.flush()

    wf.current_published_version_id = new_pub.id
    await session.flush()

    await log_audit(
        session=session,
        user=user,
        action="workflow.rollback",
        resource_type="workflow_version",
        resource_id=new_pub.id,
        details={
            "workflow_id": str(wf.id),
            "rolled_back_from_version_id": str(target.id),
            "version_number": new_pub.version_number,
        },
    )
    return WorkflowVersionOut.model_validate(new_pub)
