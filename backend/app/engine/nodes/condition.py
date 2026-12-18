from typing import Any

from app.engine.conditions import evaluate
from app.engine.nodes.base import NodeResult, register_node_handler
from app.schemas.graph import ConditionNode, GraphNode


async def handle_condition(
    node: GraphNode,
    context: dict[str, Any],
    runtime_opts: dict[str, Any],
) -> NodeResult:
    assert isinstance(node, ConditionNode)
    matched = evaluate(node.config, context)
    return NodeResult(
        output={"result": matched},
        handle="true" if matched else "false",
        status="success",
        node_input=node.config.model_dump(),
    )


register_node_handler("condition", handle_condition)
