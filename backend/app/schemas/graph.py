from typing import Annotated, Any, Literal, Union
from uuid import UUID

from pydantic import BaseModel, Field


class NodePosition(BaseModel):
    x: float
    y: float


class TriggerConfig(BaseModel):
    pass


ConditionOperator = Literal[
    "==",
    "!=",
    ">",
    ">=",
    "<",
    "<=",
    "contains",
    "starts_with",
    "is_empty",
]


class ConditionExpression(BaseModel):
    left: str
    operator: ConditionOperator
    right: Any = None


class ConditionConfig(BaseModel):
    logic: Literal["AND", "OR"] = "AND"
    expressions: list[ConditionExpression] = Field(default_factory=list)


class WebhookRetryConfig(BaseModel):
    attempts: int = Field(default=1, ge=1, le=10)
    backoff_sec: float = Field(default=1.0, ge=0.0, le=60.0)


class WebhookConfig(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "POST"
    url: str
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None
    timeout_sec: int = Field(default=10, ge=1, le=300)
    retry: WebhookRetryConfig = Field(default_factory=WebhookRetryConfig)
    on_failure: Literal["halt", "branch"] = "halt"


class TaskAssignee(BaseModel):
    mode: Literal["fixed", "template"]
    user_id: UUID | None = None
    template: str | None = None


class TaskConfig(BaseModel):
    task_type_id: UUID
    assignee: TaskAssignee
    title_template: str


class TriggerNode(BaseModel):
    id: str = Field(min_length=1)
    type: Literal["trigger"]
    position: NodePosition
    config: TriggerConfig = Field(default_factory=TriggerConfig)


class ConditionNode(BaseModel):
    id: str = Field(min_length=1)
    type: Literal["condition"]
    position: NodePosition
    config: ConditionConfig


class WebhookNode(BaseModel):
    id: str = Field(min_length=1)
    type: Literal["webhook"]
    position: NodePosition
    config: WebhookConfig


class TaskNode(BaseModel):
    id: str = Field(min_length=1)
    type: Literal["task"]
    position: NodePosition
    config: TaskConfig


GraphNode = Annotated[
    Union[TriggerNode, ConditionNode, WebhookNode, TaskNode],
    Field(discriminator="type"),
]

SourceHandle = Literal["default", "true", "false", "success", "failure"]


class GraphEdge(BaseModel):
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    source_handle: SourceHandle = "default"


class WorkflowGraph(BaseModel):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


def default_empty_graph() -> dict[str, Any]:
    """Return a minimal valid draft graph containing a single trigger node."""
    return {
        "nodes": [
            {
                "id": "trigger-1",
                "type": "trigger",
                "position": {"x": 100, "y": 100},
                "config": {},
            }
        ],
        "edges": [],
    }
