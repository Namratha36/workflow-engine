from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, get_current_user
from app.models.task import Notification
from app.schemas.task import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> list[NotificationOut]:
    rows = (
        await session.execute(
            select(Notification)
            .where(Notification.user_id == user.user_id)
            .order_by(Notification.created_at.desc())
        )
    ).scalars().all()
    return [NotificationOut.model_validate(r) for r in rows]


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def mark_notification_read(
    notification_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> NotificationOut:
    notif = (
        await session.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user.user_id,
            )
        )
    ).scalar_one_or_none()
    if notif is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found"
        )
    notif.read = True
    await session.flush()
    return NotificationOut.model_validate(notif)


@router.post("/read-all")
async def mark_all_notifications_read(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_authed_session),
) -> dict[str, int]:
    res = await session.execute(
        update(Notification)
        .where(Notification.user_id == user.user_id, Notification.read.is_(False))
        .values(read=True)
    )
    return {"updated": int(res.rowcount or 0)}
