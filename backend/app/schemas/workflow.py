from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class WorkflowUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class DraftSaveRequest(BaseModel):
    graph: dict[str, Any]


class ValidateRequest(BaseModel):
    graph: dict[str, Any] | None = None


class WorkflowVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    workflow_id: UUID
    version_number: int
    state: str
    graph: dict[str, Any]
    published_at: datetime | None
    created_by: UUID | None
    created_at: datetime


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    status: str
    current_published_version_id: UUID | None
    webhook_token: str
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime
    draft_version: WorkflowVersionOut | None = None


class ValidationErrorOut(BaseModel):
    node_id: str | None = None
    edge_id: str | None = None
    code: str
    message: str


class DraftSaveResponse(BaseModel):
    version: WorkflowVersionOut
    warnings: list[ValidationErrorOut] = Field(default_factory=list)


class ValidateResponse(BaseModel):
    valid: bool
    errors: list[ValidationErrorOut] = Field(default_factory=list)
