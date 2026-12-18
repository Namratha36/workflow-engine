from typing import Any

from app.engine.nodes.base import NodeResult, register_node_handler
from app.schemas.graph import GraphNode


async def handle_trigger(
    node: GraphNode,
    context: dict[str, Any],
    runtime_opts: dict[str, Any],
) -> NodeResult:
    payload = context.get("trigger", {}).get("payload", {})
    return NodeResult(
        output=payload,
        handle="default",
        status="success",
        node_input=payload,
    )


register_node_handler("trigger", handle_trigger)
