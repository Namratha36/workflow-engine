import logging
import secrets
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas import (
    AcceptWorkflowResponse,
    AiConversationDetailOut,
    AiConversationOut,
    AiMessageOut,
    CreateConversationRequest,
    SendMessageRequest,
)
from app.ai.service import AiUnavailableError, run_turn
from app.api.deps import CurrentUser, get_authed_session, get_current_user
from app.core.config import settings
from app.engine.validator import SessionTenantLookup, validate_graph
from app.models.ai import AiConversation, AiMessage
from app.models.workflow import Workflow, WorkflowVersion
from app.services.audit import log_audit

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai/conversations", tags=["ai"])


async def _get_conv_or_404(
    session: AsyncSession, conv_id: UUID, user_id: UUID
) -> AiConversation:
    conv = (
        await session.execute(
            select(AiConversation).where(
                AiConversation.id == conv_id,
                AiConversation.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    return conv


@router.post("", response_model=AiConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: CreateConversationRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> AiConversationOut:
    conv = AiConversation(
        tenant_id=user.tenant_id,
        user_id=user.user_id,
        title=body.title,
    )
    session.add(conv)
    await session.flush()
    await log_audit(
        session=session,
        user=user,
        action="ai.conversation.create",
        resource_type="ai_conversation",
        resource_id=conv.id,
        details={"title": conv.title},
    )
    return AiConversationOut.model_validate(conv)


@router.get("", response_model=list[AiConversationOut])
async def list_conversations(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> list[AiConversationOut]:
    rows = (
        await session.execute(
            select(AiConversation)
            .where(AiConversation.user_id == user.user_id)
            .order_by(AiConversation.created_at.desc())
        )
    ).scalars().all()
    return [AiConversationOut.model_validate(r) for r in rows]


@router.get("/{conv_id}", response_model=AiConversationDetailOut)
async def get_conversation(
    conv_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> AiConversationDetailOut:
    conv = await _get_conv_or_404(session, conv_id, user.user_id)
    msgs = (
        await session.execute(
            select(AiMessage)
            .where(AiMessage.conversation_id == conv.id)
            .order_by(AiMessage.created_at.asc())
        )
    ).scalars().all()
    out = AiConversationDetailOut.model_validate(conv)
    out.messages = [AiMessageOut.model_validate(m) for m in msgs]
    return out


@router.post("/{conv_id}/messages")
async def send_message(
    conv_id: UUID,
    body: SendMessageRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> Any:
    conv = await _get_conv_or_404(session, conv_id, user.user_id)
    try:
        result = await run_turn(session, conv, body.content)
    except AiUnavailableError as exc:
        await session.rollback()
        cause = exc.__cause__ or exc
        logger.error(
            "AI turn failed (%s): %s",
            type(cause).__name__,
            str(cause),
            exc_info=(type(cause), cause, cause.__traceback__),
        )
        payload: dict[str, Any] = {"error": "ai_unavailable"}
        if settings.debug:
            payload["detail"] = type(cause).__name__
        return JSONResponse(status_code=502, content=payload)

    conv.updated_at = datetime.now(UTC)
    await log_audit(
        session=session,
        user=user,
        action="ai.message.send",
        resource_type="ai_conversation",
        resource_id=conv.id,
        details={"response_type": result["type"]},
    )
    return result


@router.post("/{conv_id}/accept", response_model=AcceptWorkflowResponse)
async def accept_workflow(
    conv_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> AcceptWorkflowResponse:
    conv = await _get_conv_or_404(session, conv_id, user.user_id)
    if conv.status == "accepted":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conversation has already been accepted",
        )
    if conv.status == "discarded" or conv.current_graph is None:
        raise HTTPException(
            status_code=422,
            detail=[{"code": "NO_GRAPH", "message": "No valid workflow graph to accept"}],
        )

    errors = await validate_graph(
        conv.current_graph, SessionTenantLookup(session), strict=True
    )
    if errors:
        raise HTTPException(
            status_code=422,
            detail=[e.model_dump() for e in errors],
        )

    last_wf_msg = (
        await session.execute(
            select(AiMessage)
            .where(
                AiMessage.conversation_id == conv.id,
                AiMessage.type == "workflow",
            )
            .order_by(AiMessage.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    wf_name = (
        str(last_wf_msg.content.get("name"))
        if last_wf_msg and last_wf_msg.content.get("name")
        else conv.title
    )

    wf = Workflow(
        tenant_id=user.tenant_id,
        name=wf_name,
        status="active",
        current_published_version_id=None,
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
        graph=conv.current_graph,
        created_by=user.user_id,
    )
    session.add(draft)
    await session.flush()

    conv.status = "accepted"
    conv.workflow_id = wf.id
    conv.updated_at = datetime.now(UTC)

    await log_audit(
        session=session,
        user=user,
        action="ai.workflow_accepted",
        resource_type="workflow",
        resource_id=wf.id,
        details={"conversation_id": str(conv.id)},
    )
    return AcceptWorkflowResponse(workflow_id=wf.id)


@router.post("/{conv_id}/discard", response_model=AiConversationOut)
async def discard_conversation(
    conv_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> AiConversationOut:
    conv = await _get_conv_or_404(session, conv_id, user.user_id)
    conv.status = "discarded"
    conv.current_graph = None
    conv.updated_at = datetime.now(UTC)
    await log_audit(
        session=session,
        user=user,
        action="ai.conversation.discard",
        resource_type="ai_conversation",
        resource_id=conv.id,
        details={},
    )
    await session.flush()
    return AiConversationOut.model_validate(conv)
