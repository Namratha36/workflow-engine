from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.schemas.graph import GraphNode


@dataclass
class NodeResult:
    output: Any = None
    handle: str = "default"
    status: str = "success"  # success | failed | paused
    error: str | None = None
    attempt: int = 1
    node_input: Any = None


NodeHandler = Callable[[GraphNode, dict[str, Any], dict[str, Any]], Awaitable[NodeResult]]

NODE_HANDLERS: dict[str, NodeHandler] = {}


def register_node_handler(node_type: str, handler: NodeHandler) -> None:
    NODE_HANDLERS[node_type] = handler
