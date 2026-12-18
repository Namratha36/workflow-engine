import logging
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import tenant_session
from app.engine.nodes.base import NodeResult, register_node_handler
from app.engine.template import resolve_template
from app.models.task import Notification, Task
from app.models.task_type import TaskType
from app.models.user import User
from app.schemas.graph import GraphNode, TaskNode

logger = logging.getLogger(__name__)


async def _resolve_assignee(
    session: AsyncSession, node: TaskNode, context: dict[str, Any]
) -> User:
    if node.config.assignee.mode == "fixed":
        uid = node.config.assignee.user_id
        if uid is None:
            raise ValueError("Task node fixed assignee missing user_id")
        user = (
            await session.execute(
                select(User).where(User.id == uid, User.is_active.is_(True))
            )
        ).scalar_one_or_none()
        if user is None:
            raise ValueError(f"Assignee user {uid} not found or inactive in tenant")
        return user

    raw_target = resolve_template(node.config.assignee.template or "", context)
    if raw_target is None or not str(raw_target).strip():
        raise ValueError("Template assignee resolved to empty value")

    target_str = str(raw_target).strip()
    user: User | None = None
    try:
        target_uuid = UUID(target_str)
        user = (
            await session.execute(
                select(User).where(User.id == target_uuid, User.is_active.is_(True))
            )
        ).scalar_one_or_none()
    except ValueError:
        user = (
            await session.execute(
                select(User).where(
                    func.lower(User.email) == target_str.lower(),
                    User.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()

    if user is None:
        raise ValueError(f"Template assignee '{target_str}' not found or inactive in tenant")
    return user


async def handle_task(
    node: GraphNode,
    context: dict[str, Any],
    runtime_opts: dict[str, Any],
) -> NodeResult:
    assert isinstance(node, TaskNode)
    tenant_id: UUID = runtime_opts["tenant_id"]
    run_id: UUID = runtime_opts["run_id"]
    node_run_id: UUID = runtime_opts["node_run_id"]

    title = str(resolve_template(node.config.title_template, context))

    async with tenant_session(tenant_id) as session:
        assignee = await _resolve_assignee(session, node, context)
        task_type = (
            await session.execute(
                select(TaskType).where(TaskType.id == node.config.task_type_id)
            )
        ).scalar_one_or_none()
        if task_type is None:
            raise ValueError(f"TaskType {node.config.task_type_id} not found in tenant")

        form_defaults = {
            f["name"]: f["default"]
            for f in (task_type.field_schema or [])
            if f.get("default") is not None
        }

        task = Task(
            tenant_id=tenant_id,
            run_id=run_id,
            node_run_id=node_run_id,
            node_id=node.id,
            task_type_id=task_type.id,
            assignee_id=assignee.id,
            title=title,
            form_defaults=form_defaults,
            status="pending",
        )
        session.add(task)
        await session.flush()

        notification = Notification(
            tenant_id=tenant_id,
            user_id=assignee.id,
            task_id=task.id,
            message=f"New task assigned: {title}",
            link=f"/tasks/{task.id}",
        )
        session.add(notification)
        await session.flush()

        logger.info(
            "[EMAIL STUB] email sent to %s for task %s (%s)",
            assignee.email,
            task.id,
            title,
        )

        return NodeResult(
            output={"task_id": str(task.id)},
            handle="paused",
            status="paused",
            node_input={"title": title, "assignee_id": str(assignee.id)},
        )


register_node_handler("task", handle_task)
