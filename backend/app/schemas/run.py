from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TestRunRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


class NodeRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    run_id: UUID
    node_id: str
    node_type: str
    status: str
    input: Any
    output: Any
    error: str | None
    attempt: int
    started_at: datetime
    finished_at: datetime | None


class WorkflowRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    workflow_id: UUID
    version_id: UUID
    status: str
    mode: str
    idempotency_key: str | None
    input_payload: dict[str, Any]
    context: dict[str, Any]
    output: Any
    error: str | None
    current_node_id: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    node_runs: list[NodeRunOut] = Field(default_factory=list)
