from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class PlatformCreateTenantRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    admin_email: str = Field(min_length=3, max_length=255)
    admin_name: str = Field(min_length=1, max_length=200)
    admin_password: str = Field(min_length=8, max_length=255)


class PlatformCreateTenantResponse(BaseModel):
    tenant_id: UUID
    admin_user_id: UUID
    slug: str


class PlatformTenantOut(BaseModel):
    id: UUID
    name: str
    slug: str
    status: str
    timezone: str
    rate_limit_per_min: int
    created_at: datetime
