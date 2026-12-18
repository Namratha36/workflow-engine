from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TaskCompleteRequest(BaseModel):
    form_data: dict[str, Any] = Field(default_factory=dict)


class TaskRejectRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class TaskReassignRequest(BaseModel):
    user_id: UUID


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    run_id: UUID
    node_run_id: UUID
    node_id: str
    task_type_id: UUID
    assignee_id: UUID
    title: str
    form_defaults: dict[str, Any]
    form_data: dict[str, Any] | None
    status: str
    rejection_reason: str | None
    created_at: datetime
    completed_at: datetime | None
    completed_by: UUID | None


class TaskDetailOut(TaskOut):
    field_schema: list[dict[str, Any]] = Field(default_factory=list)


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    user_id: UUID
    task_id: UUID | None
    message: str
    link: str
    read: bool
    created_at: datetime
