from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, get_current_user, require_admin
from app.engine.resume import resume_run
from app.engine.service import start_async
from app.models.run import WorkflowRun
from app.models.task import Notification, Task
from app.models.task_type import TaskType
from app.models.user import User
from app.schemas.task import (
    TaskCompleteRequest,
    TaskDetailOut,
    TaskOut,
    TaskReassignRequest,
    TaskRejectRequest,
)
from app.services.audit import log_audit
from app.services.task_form import validate_form_data

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("/mine", response_model=list[TaskOut])
async def list_my_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> list[TaskOut]:
    stmt = select(Task).where(Task.assignee_id == user.user_id)
    if status_filter is not None:
        stmt = stmt.where(Task.status == status_filter)
    rows = (await session.execute(stmt.order_by(Task.created_at.desc()))).scalars().all()
    return [TaskOut.model_validate(r) for r in rows]


@router.get("", response_model=list[TaskOut])
async def list_all_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    assignee_id: UUID | None = Query(default=None),
    _: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> list[TaskOut]:
    stmt = select(Task)
    if status_filter is not None:
        stmt = stmt.where(Task.status == status_filter)
    if assignee_id is not None:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    rows = (await session.execute(stmt.order_by(Task.created_at.desc()))).scalars().all()
    return [TaskOut.model_validate(r) for r in rows]


@router.get("/{task_id}", response_model=TaskDetailOut)
async def get_task_detail(
    task_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> TaskDetailOut:
    task = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    if task.assignee_id != user.user_id and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view task")

    tt = (
        await session.execute(select(TaskType).where(TaskType.id == task.task_type_id))
    ).scalar_one()
    out = TaskDetailOut.model_validate(task)
    out.field_schema = tt.field_schema or []
    return out


@router.post("/{task_id}/complete", response_model=TaskOut)
async def complete_task(
    task_id: UUID,
    body: TaskCompleteRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> TaskOut:
    task = (
        await session.execute(select(Task).where(Task.id == task_id).with_for_update())
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    if task.assignee_id != user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assignee can complete this task")
    if task.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Task is already '{task.status}'")

    tt = (
        await session.execute(select(TaskType).where(TaskType.id == task.task_type_id))
    ).scalar_one()
    field_errors = await validate_form_data(tt.field_schema or [], body.form_data, session)
    if field_errors:
        raise HTTPException(status_code=422, detail={"errors": field_errors})

    now = datetime.now(UTC)
    task.form_data = body.form_data
    task.status = "completed"
    task.completed_at = now
    task.completed_by = user.user_id

    run = (
        await session.execute(select(WorkflowRun).where(WorkflowRun.id == task.run_id).with_for_update())
    ).scalar_one()
    output = {
        "status": "completed",
        "form_data": body.form_data,
        "completed_by": str(user.user_id),
        "completed_at": now.isoformat(),
    }
    should_schedule = await resume_run(session, run, task, "success", output)

    await log_audit(
        session=session,
        user=user,
        action="task.complete",
        resource_type="task",
        resource_id=task.id,
        details={"run_id": str(run.id)},
    )
    out = TaskOut.model_validate(task)
    await session.commit()

    if should_schedule:
        start_async(run.id, user.tenant_id)
    return out


@router.post("/{task_id}/reject", response_model=TaskOut)
async def reject_task(
    task_id: UUID,
    body: TaskRejectRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> TaskOut:
    task = (
        await session.execute(select(Task).where(Task.id == task_id).with_for_update())
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    if task.assignee_id != user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assignee can reject this task")
    if task.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Task is already '{task.status}'")

    now = datetime.now(UTC)
    task.status = "rejected"
    task.rejection_reason = body.reason
    task.completed_at = now
    task.completed_by = user.user_id

    run = (
        await session.execute(select(WorkflowRun).where(WorkflowRun.id == task.run_id).with_for_update())
    ).scalar_one()
    output = {
        "status": "rejected",
        "reason": body.reason,
        "completed_by": str(user.user_id),
        "completed_at": now.isoformat(),
    }
    should_schedule = await resume_run(session, run, task, "failure", output)

    await log_audit(
        session=session,
        user=user,
        action="task.reject",
        resource_type="task",
        resource_id=task.id,
        details={"run_id": str(run.id), "reason": body.reason},
    )
    out = TaskOut.model_validate(task)
    await session.commit()

    if should_schedule:
        start_async(run.id, user.tenant_id)
    return out


@router.post("/{task_id}/reassign", response_model=TaskOut)
async def reassign_task(
    task_id: UUID,
    body: TaskReassignRequest,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> TaskOut:
    task = (
        await session.execute(select(Task).where(Task.id == task_id).with_for_update())
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    if task.status not in ("pending", "reassign_needed"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reassign task in status '{task.status}'",
        )

    new_assignee = (
        await session.execute(
            select(User).where(User.id == body.user_id, User.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if new_assignee is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New assignee must be an active user in this tenant",
        )

    task.assignee_id = new_assignee.id
    task.status = "pending"
    session.add(
        Notification(
            tenant_id=user.tenant_id,
            user_id=new_assignee.id,
            task_id=task.id,
            message=f"Task reassigned to you: {task.title}",
            link=f"/tasks/{task.id}",
        )
    )
    await log_audit(
        session=session,
        user=user,
        action="task.reassign",
        resource_type="task",
        resource_id=task.id,
        details={"new_assignee_id": str(new_assignee.id)},
    )
    await session.flush()
    return TaskOut.model_validate(task)
