import json
import re
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from app.ai.schemas import (
    AnalyzeResult,
    GeneratedConditionNode,
    GeneratedEdge,
    GeneratedTaskNode,
    GeneratedTriggerNode,
    GeneratedWebhookNode,
    GeneratedWorkflow,
    GeneratedWorkflowLLM,
)
from app.core.config import settings
from app.schemas.graph import (
    ConditionConfig,
    ConditionExpression,
    TaskAssignee,
    TaskConfig,
    WebhookConfig,
)


def _extract_tenant_context(messages: list[BaseMessage]) -> dict[str, Any]:
    for msg in messages:
        if isinstance(msg, SystemMessage) and isinstance(msg.content, str):
            marker = "TENANT CONTEXT (ONLY valid IDs you may reference):\n"
            idx = msg.content.find(marker)
            if idx != -1:
                rest = msg.content[idx + len(marker) :]
                end_idx = rest.find("\n\nSTRICT RULES:")
                raw_json = rest[:end_idx] if end_idx != -1 else rest
                try:
                    return json.loads(raw_json)
                except ValueError:
                    pass
    return {"task_types": [], "users": []}


class _FakeStructuredRunner:
    def __init__(
        self,
        schema: type[BaseModel],
        recorded_prompts: list[list[BaseMessage]] | None = None,
    ) -> None:
        self._schema = schema
        self._recorded_prompts = recorded_prompts

    async def ainvoke(self, messages: list[BaseMessage]) -> BaseModel:
        if self._recorded_prompts is not None:
            self._recorded_prompts.append(list(messages))

        if self._schema is AnalyzeResult:
            has_prior_assistant = any(isinstance(m, AIMessage) for m in messages)
            human_texts = [
                str(m.content) for m in messages if isinstance(m, HumanMessage)
            ]
            latest = human_texts[-1].lower() if human_texts else ""
            if not has_prior_assistant and "assume" not in latest:
                return AnalyzeResult(
                    needs_clarification=True,
                    questions=[
                        "What threshold amount should route to the webhook vs. human task, and which user should be assigned?"
                    ],
                    summary="Need threshold and assignee clarification.",
                )
            return AnalyzeResult(
                needs_clarification=False,
                questions=[],
                summary="Sufficient details provided.",
            )

        if self._schema in (GeneratedWorkflow, GeneratedWorkflowLLM):
            ctx = _extract_tenant_context(messages)
            task_types = ctx.get("task_types") or []
            users = ctx.get("users") or []

            if settings.fake_llm_invalid:
                # Deliberately omit the 'false' branch so strict validation fails.
                return GeneratedWorkflow(
                    name="Invalid Draft",
                    description="Missing false branch",
                    nodes=[
                        GeneratedTriggerNode(id="t-1", type="trigger"),
                        GeneratedConditionNode(
                            id="c-1",
                            type="condition",
                            config=ConditionConfig(
                                logic="AND",
                                expressions=[
                                    ConditionExpression(
                                        left="{{trigger.payload.amount}}",
                                        operator=">",
                                        right=1000,
                                    )
                                ],
                            ),
                        ),
                        GeneratedWebhookNode(
                            id="w-1",
                            type="webhook",
                            config=WebhookConfig(
                                method="POST",
                                url="https://example.com/notify",
                            ),
                        ),
                    ],
                    edges=[
                        GeneratedEdge(
                            id="e1", source="t-1", target="c-1", source_handle="default"
                        ),
                        GeneratedEdge(
                            id="e2", source="c-1", target="w-1", source_handle="true"
                        ),
                    ],
                )

            if not task_types or not users:
                raise ValueError("Tenant context must have at least one task_type and active user")

            tt_id = task_types[0]["id"]
            user_id = users[0]["id"]

            human_texts = " ".join(
                str(m.content) for m in messages if isinstance(m, HumanMessage)
            )
            threshold = 5000 if re.search(r"\b5000\b", human_texts) else 1000

            return GeneratedWorkflow(
                name="AI Generated Approval Workflow",
                description="Routes high-amount payloads to webhook and others to human review.",
                nodes=[
                    GeneratedTriggerNode(id="t-1", type="trigger"),
                    GeneratedConditionNode(
                        id="c-1",
                        type="condition",
                        config=ConditionConfig(
                            logic="AND",
                            expressions=[
                                ConditionExpression(
                                    left="{{trigger.payload.amount}}",
                                    operator=">",
                                    right=threshold,
                                )
                            ],
                        ),
                    ),
                    GeneratedWebhookNode(
                        id="w-1",
                        type="webhook",
                        config=WebhookConfig(
                            method="POST",
                            url="https://example.com/high-value",
                            body={"amount": "{{trigger.payload.amount}}"},
                        ),
                    ),
                    GeneratedTaskNode(
                        id="task-1",
                        type="task",
                        config=TaskConfig(
                            task_type_id=tt_id,
                            assignee=TaskAssignee(mode="fixed", user_id=user_id),
                            title_template="Review {{trigger.payload.id}}",
                        ),
                    ),
                ],
                edges=[
                    GeneratedEdge(
                        id="e1", source="t-1", target="c-1", source_handle="default"
                    ),
                    GeneratedEdge(
                        id="e2", source="c-1", target="w-1", source_handle="true"
                    ),
                    GeneratedEdge(
                        id="e3", source="c-1", target="task-1", source_handle="false"
                    ),
                ],
            )

        raise ValueError(f"Unsupported structured output schema: {self._schema}")


class FakeLLM:
    """Deterministic mock LLM used when AI_MOCK=true."""

    def __init__(self) -> None:
        self.recorded_prompts: list[list[BaseMessage]] = []

    def with_structured_output(self, schema: type[BaseModel]) -> _FakeStructuredRunner:
        return _FakeStructuredRunner(schema, self.recorded_prompts)


def get_llm() -> Any:
    """Return configured LLM client or FakeLLM when AI_MOCK=true."""
    if settings.ai_mock:
        return FakeLLM()

    provider = settings.llm_provider.lower()
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.llm_model,
            google_api_key=settings.google_api_key,
            temperature=0,
        )
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=settings.llm_model,
            api_key=settings.anthropic_api_key,
            temperature=0,
        )
    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.llm_model,
            api_key=settings.openai_api_key,
            temperature=0,
        )
    raise ValueError(f"Unsupported LLM_PROVIDER: {settings.llm_provider}")
