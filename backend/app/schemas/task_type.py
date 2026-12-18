from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TaskTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    field_schema: list[dict[str, Any]] = Field(default_factory=list)


class TaskTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    field_schema: list[dict[str, Any]] | None = None


class TaskTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    field_schema: list[dict[str, Any]]
    created_at: datetime
