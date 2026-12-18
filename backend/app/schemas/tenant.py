from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class TenantSettingsOut(BaseModel):
    id: UUID
    name: str
    slug: str
    status: str
    timezone: str
    rate_limit_per_min: int
    require_signature: bool
    webhook_signing_secret: str
    created_at: datetime


class TenantSettingsPatch(BaseModel):
    timezone: str | None = Field(default=None, min_length=1, max_length=100)
    rate_limit_per_min: int | None = Field(default=None, ge=1, le=100000)
    require_signature: bool | None = None


class RotateSecretResponse(BaseModel):
    webhook_signing_secret: str
