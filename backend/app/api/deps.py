import hmac
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import tenant_session

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    user_id: UUID
    tenant_id: UUID
    role: str


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> CurrentUser:
    """Validate Bearer JWT and extract user_id, tenant_id, and role."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
        )
    try:
        payload = decode_access_token(credentials.credentials)
        return CurrentUser(
            user_id=UUID(str(payload["user_id"])),
            tenant_id=UUID(str(payload["tenant_id"])),
            role=str(payload["role"]),
        )
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc


async def get_authed_session(
    current_user: CurrentUser = Depends(get_current_user),
) -> AsyncGenerator[AsyncSession, None]:
    """Open tenant-scoped transaction, verify active tenant & user, yield session."""
    async with tenant_session(current_user.tenant_id) as session:
        tenant_status = await session.scalar(
            text("SELECT status FROM tenants WHERE id = :tid"),
            {"tid": str(current_user.tenant_id)},
        )
        if tenant_status != "active":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant is suspended or inactive",
            )

        user_active = await session.scalar(
            text("SELECT is_active FROM users WHERE id = :uid"),
            {"uid": str(current_user.user_id)},
        )
        if not user_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account is inactive",
            )

        yield session


def require_admin(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Require the authenticated user to hold the admin role."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required",
        )
    return current_user


def require_platform_key(
    x_platform_key: str | None = Header(default=None, alias="X-Platform-Key"),
) -> None:
    """Verify the X-Platform-Key header for platform-level operations."""
    if not x_platform_key or not hmac.compare_digest(
        x_platform_key, settings.platform_api_key
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid platform API key",
        )
