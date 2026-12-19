import json
from typing import Any, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph

from app.ai.layout import assign_positions_and_ids
from app.ai.prompts import build_system_prompt
from app.ai.schemas import (
    AnalyzeResult,
    GeneratedWorkflow,
    GeneratedWorkflowLLM,
    to_generated_workflow,
)
from app.engine.validator import TenantLookup, validate_graph


class WorkflowAgentState(TypedDict):
    messages: list[BaseMessage]
    tenant_context: dict[str, Any]
    prior_graph: dict[str, Any] | None
    decision: dict[str, Any] | None
    workflow_meta: dict[str, str] | None
    graph: dict[str, Any] | None
    errors: list[dict[str, Any]]
    retries: int


def build_workflow_agent(llm: Any, tenant_lookup: TenantLookup) -> Any:
    """Build and compile the LangGraph workflow-creation StateGraph."""

    async def analyze_node(state: WorkflowAgentState) -> dict[str, Any]:
        sys_msg = SystemMessage(content=build_system_prompt(state["tenant_context"]))
        extra: list[BaseMessage] = [sys_msg]
        if state.get("prior_graph"):
            extra.append(
                SystemMessage(
                    content=f"CURRENT WORKFLOW GRAPH:\n{json.dumps(state['prior_graph'])}"
                )
            )
        runner = llm.with_structured_output(AnalyzeResult)
        res: AnalyzeResult = await runner.ainvoke([*extra, *state["messages"]])
        return {"decision": res.model_dump()}

    async def generate_node(state: WorkflowAgentState) -> dict[str, Any]:
        sys_msg = SystemMessage(content=build_system_prompt(state["tenant_context"]))
        extra: list[BaseMessage] = [sys_msg]
        if state.get("prior_graph"):
            extra.append(
                SystemMessage(
                    content=f"MODIFY THIS EXISTING GRAPH PER USER REQUEST:\n{json.dumps(state['prior_graph'])}"
                )
            )
        if state.get("errors"):
            extra.append(
                HumanMessage(
                    content=(
                        "Your previous graph failed strict validation with these errors; fix ALL of them:\n"
                        + json.dumps(state["errors"])
                    )
                )
            )
        runner = llm.with_structured_output(GeneratedWorkflowLLM)
        raw_generated = await runner.ainvoke([*extra, *state["messages"]])
        if isinstance(raw_generated, GeneratedWorkflowLLM):
            generated = to_generated_workflow(raw_generated)
        else:
            generated = GeneratedWorkflow.model_validate(raw_generated)
        positioned = assign_positions_and_ids(generated)
        return {
            "workflow_meta": {
                "name": generated.name,
                "description": generated.description,
            },
            "graph": positioned,
        }

    async def validate_node(state: WorkflowAgentState) -> dict[str, Any]:
        graph = state.get("graph") or {"nodes": [], "edges": []}
        errs = await validate_graph(graph, tenant_lookup, strict=True)
        err_dicts = [e.model_dump() for e in errs]
        next_retries = state.get("retries", 0) + (1 if err_dicts else 0)
        return {"errors": err_dicts, "retries": next_retries}

    def route_after_analyze(state: WorkflowAgentState) -> str:
        decision = state.get("decision") or {}
        if decision.get("needs_clarification"):
            return "clarify"
        return "generate"

    def route_after_validate(state: WorkflowAgentState) -> str:
        errors = state.get("errors") or []
        if not errors:
            return "done"
        if state.get("retries", 0) <= 2:
            return "retry"
        return "done"

    builder = StateGraph(WorkflowAgentState)
    builder.add_node("analyze", analyze_node)
    builder.add_node("generate", generate_node)
    builder.add_node("validate", validate_node)

    builder.set_entry_point("analyze")
    builder.add_conditional_edges(
        "analyze",
        route_after_analyze,
        {"clarify": END, "generate": "generate"},
    )
    builder.add_edge("generate", "validate")
    builder.add_conditional_edges(
        "validate",
        route_after_validate,
        {"retry": "generate", "done": END},
    )
    return builder.compile()
