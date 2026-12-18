from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


class AuditActor(Protocol):
    user_id: UUID
    tenant_id: UUID


async def log_audit(
    session: AsyncSession,
    user: AuditActor,
    action: str,
    resource_type: str,
    resource_id: str | UUID | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit_logs row in the caller's active transaction."""
    entry = AuditLog(
        tenant_id=user.tenant_id,
        user_id=user.user_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        details=details or {},
    )
    session.add(entry)
    await session.flush()
    return entry
