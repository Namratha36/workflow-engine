import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_platform_key
from app.core.security import hash_password
from app.db.session import get_db_session
from app.schemas.platform import (
    PlatformCreateTenantRequest,
    PlatformCreateTenantResponse,
    PlatformTenantOut,
)

router = APIRouter(
    prefix="/platform/tenants",
    tags=["platform"],
    dependencies=[Depends(require_platform_key)],
)


@router.post("", response_model=PlatformCreateTenantResponse, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    body: PlatformCreateTenantRequest,
    session: AsyncSession = Depends(get_db_session),
) -> PlatformCreateTenantResponse:
    """Create a new tenant and its initial admin user."""
    secret = secrets.token_hex(32)
    pw_hash = hash_password(body.admin_password)
    try:
        async with session.begin():
            row = (
                await session.execute(
                    text(
                        """
                        SELECT * FROM platform_create_tenant(
                            :name, :slug, :tz, :secret, :email, :admin_name, :pw_hash
                        )
                        """
                    ),
                    {
                        "name": body.name,
                        "slug": body.slug,
                        "tz": body.timezone,
                        "secret": secret,
                        "email": body.admin_email,
                        "admin_name": body.admin_name,
                        "pw_hash": pw_hash,
                    },
                )
            ).one()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tenant slug already exists",
        ) from exc

    return PlatformCreateTenantResponse(
        tenant_id=row.tenant_id,
        admin_user_id=row.admin_user_id,
        slug=body.slug,
    )


@router.get("", response_model=list[PlatformTenantOut])
async def list_all_tenants(
    session: AsyncSession = Depends(get_db_session),
) -> list[PlatformTenantOut]:
    """List all tenants for platform administration."""
    rows = (await session.execute(text("SELECT * FROM list_tenants()"))).fetchall()
    return [
        PlatformTenantOut(
            id=r.id,
            name=r.name,
            slug=r.slug,
            status=r.status,
            timezone=r.timezone,
            rate_limit_per_min=r.rate_limit_per_min,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/{tenant_id}/suspend")
async def suspend_tenant(
    tenant_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    """Suspend an active tenant."""
    async with session.begin():
        updated = await session.scalar(
            text("SELECT platform_set_tenant_status(:tid, 'suspended')"),
            {"tid": str(tenant_id)},
        )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return {"status": "suspended"}


@router.post("/{tenant_id}/activate")
async def activate_tenant(
    tenant_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    """Activate a suspended tenant."""
    async with session.begin():
        updated = await session.scalar(
            text("SELECT platform_set_tenant_status(:tid, 'active')"),
            {"tid": str(tenant_id)},
        )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return {"status": "active"}


@router.delete("/{tenant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tenant(
    tenant_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Hard-delete a tenant and cascade all tenant-owned data."""
    async with session.begin():
        deleted = await session.scalar(
            text("SELECT platform_delete_tenant(:tid)"),
            {"tid": str(tenant_id)},
        )
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
