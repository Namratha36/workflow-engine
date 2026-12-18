import secrets

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_authed_session, require_admin
from app.models.tenant import Tenant
from app.schemas.tenant import (
    RotateSecretResponse,
    TenantSettingsOut,
    TenantSettingsPatch,
)
from app.services.audit import log_audit

router = APIRouter(prefix="/tenant/settings", tags=["tenant"])


@router.get("", response_model=TenantSettingsOut)
async def get_tenant_settings(
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> TenantSettingsOut:
    """Return settings for the authenticated admin's tenant."""
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == user.tenant_id))
    ).scalar_one()
    return TenantSettingsOut(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        status=tenant.status,
        timezone=tenant.timezone,
        rate_limit_per_min=tenant.rate_limit_per_min,
        require_signature=tenant.require_signature,
        webhook_signing_secret=tenant.webhook_signing_secret,
        created_at=tenant.created_at,
    )


@router.patch("", response_model=TenantSettingsOut)
async def update_tenant_settings(
    body: TenantSettingsPatch,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> TenantSettingsOut:
    """Update timezone, rate_limit_per_min, or require_signature for the current tenant."""
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == user.tenant_id))
    ).scalar_one()

    changes: dict[str, object] = {}
    if body.timezone is not None:
        tenant.timezone = body.timezone
        changes["timezone"] = body.timezone
    if body.rate_limit_per_min is not None:
        tenant.rate_limit_per_min = body.rate_limit_per_min
        changes["rate_limit_per_min"] = body.rate_limit_per_min
    if body.require_signature is not None:
        tenant.require_signature = body.require_signature
        changes["require_signature"] = body.require_signature

    await log_audit(
        session=session,
        user=user,
        action="tenant.settings.update",
        resource_type="tenant",
        resource_id=tenant.id,
        details=changes,
    )
    await session.flush()

    return TenantSettingsOut(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        status=tenant.status,
        timezone=tenant.timezone,
        rate_limit_per_min=tenant.rate_limit_per_min,
        require_signature=tenant.require_signature,
        webhook_signing_secret=tenant.webhook_signing_secret,
        created_at=tenant.created_at,
    )


@router.post("/rotate-secret", response_model=RotateSecretResponse)
async def rotate_webhook_secret(
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_authed_session),
) -> RotateSecretResponse:
    """Rotate the tenant's webhook signing secret."""
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == user.tenant_id))
    ).scalar_one()
    tenant.webhook_signing_secret = secrets.token_hex(32)

    await log_audit(
        session=session,
        user=user,
        action="tenant.secret.rotate",
        resource_type="tenant",
        resource_id=tenant.id,
        details={"rotated": True},
    )
    await session.flush()
    return RotateSecretResponse(webhook_signing_secret=tenant.webhook_signing_secret)
