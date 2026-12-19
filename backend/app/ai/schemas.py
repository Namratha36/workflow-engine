import json
from datetime import datetime
from typing import Annotated, Any, Literal, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.graph import (
    ConditionConfig,
    SourceHandle,
    TaskConfig,
    TriggerConfig,
    WebhookConfig,
)


class AnalyzeResult(BaseModel):
    needs_clarification: bool
    questions: list[str] = Field(default_factory=list, max_length=4)
    summary: str = ""


class GeneratedTriggerNode(BaseModel):
    id: str = ""
    type: Literal["trigger"]
    config: TriggerConfig = Field(default_factory=TriggerConfig)


class GeneratedConditionNode(BaseModel):
    id: str = ""
    type: Literal["condition"]
    config: ConditionConfig


class GeneratedWebhookNode(BaseModel):
    id: str = ""
    type: Literal["webhook"]
    config: WebhookConfig


class GeneratedTaskNode(BaseModel):
    id: str = ""
    type: Literal["task"]
    config: TaskConfig


GeneratedNode = Annotated[
    Union[
        GeneratedTriggerNode,
        GeneratedConditionNode,
        GeneratedWebhookNode,
        GeneratedTaskNode,
    ],
    Field(discriminator="type"),
]


class GeneratedEdge(BaseModel):
    id: str = ""
    source: str
    target: str
    source_handle: SourceHandle = "default"


class GeneratedWorkflow(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    nodes: list[GeneratedNode] = Field(default_factory=list)
    edges: list[GeneratedEdge] = Field(default_factory=list)


class ConditionExpressionLLM(BaseModel):
    left: str
    operator: str
    right: str = ""


class WebhookHeaderLLM(BaseModel):
    key: str
    value: str


class GeneratedNodeLLM(BaseModel):
    """Flat, union-free node schema compatible with Gemini structured output."""

    id: str = ""
    type: str  # trigger | condition | webhook | task
    condition_logic: str = "AND"
    condition_expressions: list[ConditionExpressionLLM] = Field(default_factory=list)
    webhook_method: str = "POST"
    webhook_url: str = ""
    webhook_headers: list[WebhookHeaderLLM] = Field(default_factory=list)
    webhook_body_json: str = ""
    webhook_timeout_sec: int = 10
    webhook_retry_attempts: int = 1
    webhook_retry_backoff_sec: float = 1.0
    webhook_on_failure: str = "halt"
    task_type_id: str = ""
    task_assignee_mode: str = "fixed"
    task_assignee_user_id: str = ""
    task_assignee_template: str = ""
    task_title_template: str = ""


class GeneratedEdgeLLM(BaseModel):
    id: str = ""
    source: str
    target: str
    source_handle: str = "default"


class GeneratedWorkflowLLM(BaseModel):
    """Flat, union-free workflow schema compatible with Gemini structured output."""

    name: str
    description: str = ""
    nodes: list[GeneratedNodeLLM] = Field(default_factory=list)
    edges: list[GeneratedEdgeLLM] = Field(default_factory=list)


def _coerce_right_value(raw: str) -> Any:
    stripped = raw.strip()
    if stripped == "":
        return None
    try:
        return json.loads(stripped)
    except ValueError:
        return raw


def to_generated_workflow(src: GeneratedWorkflowLLM) -> GeneratedWorkflow:
    """Convert flat LLM output into strictly validated GeneratedWorkflow."""
    nodes_raw: list[dict[str, Any]] = []
    for n in src.nodes:
        if n.type == "trigger":
            nodes_raw.append({"id": n.id, "type": "trigger", "config": {}})
        elif n.type == "condition":
            nodes_raw.append(
                {
                    "id": n.id,
                    "type": "condition",
                    "config": {
                        "logic": n.condition_logic or "AND",
                        "expressions": [
                            {
                                "left": e.left,
                                "operator": e.operator,
                                "right": _coerce_right_value(e.right),
                            }
                            for e in n.condition_expressions
                        ],
                    },
                }
            )
        elif n.type == "webhook":
            body: Any = None
            if n.webhook_body_json.strip():
                try:
                    body = json.loads(n.webhook_body_json)
                except ValueError:
                    body = n.webhook_body_json
            nodes_raw.append(
                {
                    "id": n.id,
                    "type": "webhook",
                    "config": {
                        "method": n.webhook_method or "POST",
                        "url": n.webhook_url,
                        "headers": {h.key: h.value for h in n.webhook_headers if h.key},
                        "body": body,
                        "timeout_sec": n.webhook_timeout_sec,
                        "retry": {
                            "attempts": n.webhook_retry_attempts,
                            "backoff_sec": n.webhook_retry_backoff_sec,
                        },
                        "on_failure": n.webhook_on_failure or "halt",
                    },
                }
            )
        elif n.type == "task":
            assignee: dict[str, Any] = {"mode": n.task_assignee_mode or "fixed"}
            if assignee["mode"] == "fixed":
                assignee["user_id"] = n.task_assignee_user_id or None
            else:
                assignee["template"] = n.task_assignee_template or None
            nodes_raw.append(
                {
                    "id": n.id,
                    "type": "task",
                    "config": {
                        "task_type_id": n.task_type_id,
                        "assignee": assignee,
                        "title_template": n.task_title_template,
                    },
                }
            )
        else:
            nodes_raw.append({"id": n.id, "type": n.type, "config": {}})

    return GeneratedWorkflow.model_validate(
        {
            "name": src.name,
            "description": src.description,
            "nodes": nodes_raw,
            "edges": [e.model_dump() for e in src.edges],
        }
    )


class CreateConversationRequest(BaseModel):
    title: str = Field(default="New Workflow Chat", min_length=1, max_length=200)


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class AiMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    type: str
    content: dict[str, Any]
    created_at: datetime


class AiConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    user_id: UUID
    title: str
    status: str
    current_graph: dict[str, Any] | None
    workflow_id: UUID | None
    created_at: datetime
    updated_at: datetime


class AiConversationDetailOut(AiConversationOut):
    messages: list[AiMessageOut] = Field(default_factory=list)


class AcceptWorkflowResponse(BaseModel):
    workflow_id: UUID
