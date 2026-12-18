from typing import Any

from app.engine.nodes.base import NodeResult, register_node_handler
from app.schemas.graph import GraphNode


async def handle_task(
    node: GraphNode,
    context: dict[str, Any],
    runtime_opts: dict[str, Any],
) -> NodeResult:
    raise NotImplementedError("Task node arrives in Phase 4")


register_node_handler("task", handle_task)
