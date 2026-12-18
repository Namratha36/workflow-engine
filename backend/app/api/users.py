from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, require_admin
from app.core.security import hash_password
from app.models.task import Notification, Task
from app.models.user import User
from app.schemas.user import UserCreate, UserOut, UserUpdate
from app.services.audit import log_audit

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> UserOut:
    """Create a user inside the authenticated admin's tenant."""
    new_user = User(
        tenant_id=user.tenant_id,
        email=body.email.lower(),
        name=body.name,
        role=body.role,
        password_hash=hash_password(body.password),
    )
    session.add(new_user)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already exists in this tenant",
        ) from exc

    await log_audit(
        session=session,
        user=user,
        action="user.create",
        resource_type="user",
        resource_id=new_user.id,
        details={"email": new_user.email, "role": new_user.role},
    )
    return UserOut.model_validate(new_user)


@router.get("", response_model=list[UserOut])
async def list_users(
    _: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> list[UserOut]:
    """List all users in the current tenant."""
    rows = (
        await session.execute(select(User).order_by(User.created_at.asc()))
    ).scalars().all()
    return [UserOut.model_validate(u) for u in rows]


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: UUID,
    _: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> UserOut:
    """Fetch a single user in the current tenant."""
    target = (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserOut.model_validate(target)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: UUID,
    body: UserUpdate,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> UserOut:
    """Update a user's name, role, or active status."""
    target = (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    changes: dict[str, object] = {}
    if body.name is not None:
        target.name = body.name
        changes["name"] = body.name
    if body.role is not None:
        target.role = body.role
        changes["role"] = body.role
    if body.is_active is not None:
        target.is_active = body.is_active
        changes["is_active"] = body.is_active

    await log_audit(
        session=session,
        user=user,
        action="user.update",
        resource_type="user",
        resource_id=target.id,
        details=changes,
    )
    await session.flush()
    return UserOut.model_validate(target)


@router.post("/{user_id}/deactivate", response_model=UserOut)
async def deactivate_user(
    user_id: UUID,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> UserOut:
    """Deactivate a user in the current tenant."""
    target = (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    target.is_active = False

    pending_tasks = (
        await session.execute(
            select(Task).where(Task.assignee_id == target.id, Task.status == "pending")
        )
    ).scalars().all()
    if pending_tasks:
        admins = (
            await session.execute(
                select(User).where(User.role == "admin", User.is_active.is_(True))
            )
        ).scalars().all()
        for t in pending_tasks:
            t.status = "reassign_needed"
            for admin in admins:
                session.add(
                    Notification(
                        tenant_id=user.tenant_id,
                        user_id=admin.id,
                        task_id=t.id,
                        message=f"Task '{t.title}' needs reassignment (assignee deactivated)",
                        link=f"/tasks/{t.id}",
                    )
                )

    await log_audit(
        session=session,
        user=user,
        action="user.deactivate",
        resource_type="user",
        resource_id=target.id,
        details={"is_active": False},
    )
    await session.flush()
    return UserOut.model_validate(target)
