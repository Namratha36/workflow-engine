from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, require_admin
from app.models.task_type import TaskType
from app.schemas.task_type import TaskTypeCreate, TaskTypeOut, TaskTypeUpdate
from app.services.audit import log_audit

router = APIRouter(prefix="/task-types", tags=["task-types"])


@router.post("", response_model=TaskTypeOut, status_code=status.HTTP_201_CREATED)
async def create_task_type(
    body: TaskTypeCreate,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> TaskTypeOut:
    tt = TaskType(
        tenant_id=user.tenant_id,
        name=body.name,
        field_schema=body.field_schema,
    )
    session.add(tt)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task type name already exists in this tenant",
        ) from exc

    await log_audit(
        session=session,
        user=user,
        action="task_type.create",
        resource_type="task_type",
        resource_id=tt.id,
        details={"name": tt.name},
    )
    return TaskTypeOut.model_validate(tt)


@router.get("", response_model=list[TaskTypeOut])
async def list_task_types(
    _: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> list[TaskTypeOut]:
    rows = (
        await session.execute(select(TaskType).order_by(TaskType.created_at.asc()))
    ).scalars().all()
    return [TaskTypeOut.model_validate(r) for r in rows]


@router.patch("/{task_type_id}", response_model=TaskTypeOut)
async def update_task_type(
    task_type_id: UUID,
    body: TaskTypeUpdate,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> TaskTypeOut:
    tt = (
        await session.execute(select(TaskType).where(TaskType.id == task_type_id))
    ).scalar_one_or_none()
    if tt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task type not found")

    changes: dict[str, object] = {}
    if body.name is not None:
        tt.name = body.name
        changes["name"] = body.name
    if body.field_schema is not None:
        tt.field_schema = body.field_schema
        changes["field_schema"] = body.field_schema

    try:
        await session.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task type name already exists in this tenant",
        ) from exc

    await log_audit(
        session=session,
        user=user,
        action="task_type.update",
        resource_type="task_type",
        resource_id=tt.id,
        details=changes,
    )
    return TaskTypeOut.model_validate(tt)


@router.delete("/{task_type_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task_type(
    task_type_id: UUID,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> None:
    tt = (
        await session.execute(select(TaskType).where(TaskType.id == task_type_id))
    ).scalar_one_or_none()
    if tt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task type not found")

    await session.delete(tt)
    await session.flush()
    await log_audit(
        session=session,
        user=user,
        action="task_type.delete",
        resource_type="task_type",
        resource_id=task_type_id,
        details={"name": tt.name},
    )
