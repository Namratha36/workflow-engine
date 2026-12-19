from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task_type import TaskType
from app.models.user import User


async def build_tenant_context(session: AsyncSession) -> dict[str, Any]:
    """Return strictly scoped task_types and active users for the current tenant."""
    task_types = (
        await session.execute(select(TaskType).order_by(TaskType.created_at.asc()))
    ).scalars().all()

    active_users = (
        await session.execute(
            select(User)
            .where(User.is_active.is_(True))
            .order_by(User.created_at.asc())
        )
    ).scalars().all()

    return {
        "task_types": [
            {
                "id": str(tt.id),
                "name": tt.name,
                "field_schema": tt.field_schema or [],
            }
            for tt in task_types
        ],
        "users": [
            {
                "id": str(u.id),
                "name": u.name,
                "email": u.email,
                "role": u.role,
            }
            for u in active_users
        ],
    }
