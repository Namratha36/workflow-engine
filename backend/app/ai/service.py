import asyncio
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.context import build_tenant_context
from app.ai.graph import build_workflow_agent
from app.ai.llm import get_llm
from app.core.config import settings
from app.engine.validator import SessionTenantLookup
from app.models.ai import AiConversation, AiMessage

_MAX_MESSAGE_CHARS = 4000
_MAX_MESSAGES_PER_CONV = 30
_IN_FLIGHT_LOCKS: dict[UUID, asyncio.Lock] = {}


class AiUnavailableError(Exception):
    """Raised when the LLM provider times out or fails."""


def _get_conv_lock(conv_id: UUID) -> asyncio.Lock:
    lock = _IN_FLIGHT_LOCKS.get(conv_id)
    if lock is None:
        lock = asyncio.Lock()
        _IN_FLIGHT_LOCKS[conv_id] = lock
    return lock


def _to_lc_messages(history: list[AiMessage], new_text: str) -> list[BaseMessage]:
    lc: list[BaseMessage] = []
    for msg in history:
        if msg.role == "user":
            lc.append(HumanMessage(content=str(msg.content.get("text", ""))))
        else:
            if msg.type == "question":
                qs = msg.content.get("questions", [])
                lc.append(AIMessage(content="Questions: " + "; ".join(qs)))
            elif msg.type == "workflow":
                lc.append(
                    AIMessage(
                        content=f"Generated workflow '{msg.content.get('name', '')}'."
                    )
                )
            else:
                lc.append(AIMessage(content=str(msg.content)))
    lc.append(HumanMessage(content=new_text))
    return lc


async def run_turn(
    session: AsyncSession,
    conversation: AiConversation,
    user_message: str,
) -> dict[str, Any]:
    """Execute one AI conversation turn, persisting messages only on LLM success."""
    if len(user_message) > _MAX_MESSAGE_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"Message exceeds {_MAX_MESSAGE_CHARS} characters",
        )
    if conversation.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Conversation is '{conversation.status}' and cannot accept messages",
        )

    lock = _get_conv_lock(conversation.id)
    if lock.locked():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another turn is already in progress for this conversation",
        )

    async with lock:
        history = (
            await session.execute(
                select(AiMessage)
                .where(AiMessage.conversation_id == conversation.id)
                .order_by(AiMessage.created_at.asc())
            )
        ).scalars().all()

        if len(history) + 2 > _MAX_MESSAGES_PER_CONV:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Conversation reached the {_MAX_MESSAGES_PER_CONV}-message limit",
            )

        tenant_ctx = await build_tenant_context(session)
        llm = get_llm()
        agent = build_workflow_agent(llm, SessionTenantLookup(session))

        initial_state = {
            "messages": _to_lc_messages(list(history), user_message),
            "tenant_context": tenant_ctx,
            "prior_graph": conversation.current_graph,
            "decision": None,
            "workflow_meta": None,
            "graph": None,
            "errors": [],
            "retries": 0,
        }

        try:
            final_state = await asyncio.wait_for(
                agent.ainvoke(initial_state),
                timeout=settings.ai_timeout_sec,
            )
        except Exception as exc:
            raise AiUnavailableError(str(exc)) from exc

        decision = final_state.get("decision") or {}
        if decision.get("needs_clarification"):
            assistant_type = "question"
            assistant_content: dict[str, Any] = {
                "questions": decision.get("questions", []),
                "summary": decision.get("summary", ""),
            }
        elif final_state.get("errors"):
            assistant_type = "error"
            assistant_content = {"errors": final_state["errors"]}
        else:
            meta = final_state.get("workflow_meta") or {}
            graph = final_state.get("graph")
            assistant_type = "workflow"
            assistant_content = {
                "name": meta.get("name", "AI Workflow"),
                "description": meta.get("description", ""),
                "graph": graph,
            }
            conversation.current_graph = graph

        session.add(
            AiMessage(
                tenant_id=conversation.tenant_id,
                conversation_id=conversation.id,
                role="user",
                type="text",
                content={"text": user_message},
            )
        )
        session.add(
            AiMessage(
                tenant_id=conversation.tenant_id,
                conversation_id=conversation.id,
                role="assistant",
                type=assistant_type,
                content=assistant_content,
            )
        )
        await session.flush()

        return {"type": assistant_type, **assistant_content}
