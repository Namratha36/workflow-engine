from collections import defaultdict, deque
from typing import Any, Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task_type import TaskType
from app.models.user import User
from app.schemas.graph import GraphNode, WorkflowGraph
from app.schemas.workflow import ValidationErrorOut


class TenantLookup(Protocol):
    """Abstraction for tenant-scoped DB checks used by validate_graph."""

    async def task_type_exists(self, task_type_id: UUID) -> bool: ...
    async def active_user_exists(self, user_id: UUID) -> bool: ...


class SessionTenantLookup:
    """TenantLookup backed by an RLS-scoped AsyncSession."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def task_type_exists(self, task_type_id: UUID) -> bool:
        row = await self._session.scalar(
            select(TaskType.id).where(TaskType.id == task_type_id)
        )
        return row is not None

    async def active_user_exists(self, user_id: UUID) -> bool:
        row = await self._session.scalar(
            select(User.id).where(User.id == user_id, User.is_active.is_(True))
        )
        return row is not None


def _has_balanced_templates(value: str) -> bool:
    """Verify `{{...}}` template placeholders are balanced and non-empty."""
    i = 0
    n = len(value)
    while i < n:
        if value[i : i + 2] == "{{":
            end = value.find("}}", i + 2)
            if end == -1:
                return False
            inner = value[i + 2 : end]
            if not inner.strip() or "{{" in inner:
                return False
            i = end + 2
        elif value[i : i + 2] == "}}":
            return False
        else:
            i += 1
    return True


def _collect_strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        out: list[str] = []
        for v in obj.values():
            out.extend(_collect_strings(v))
        return out
    if isinstance(obj, list):
        out = []
        for item in obj:
            out.extend(_collect_strings(item))
        return out
    return []


def _handle_rules(node: GraphNode) -> tuple[set[str], set[str]]:
    """Return (allowed_handles, required_handles) for a node."""
    if node.type == "trigger":
        return {"default"}, {"default"}
    if node.type == "condition":
        return {"true", "false"}, {"true", "false"}
    if node.type == "task":
        return {"success", "failure"}, set()
    # webhook
    if node.config.on_failure == "branch":
        return {"default", "failure"}, {"failure"}
    return {"default"}, set()


def _detect_cycle(node_ids: set[str], adj: dict[str, list[str]]) -> bool:
    """Return True if directed graph contains a cycle."""
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done

    def dfs(nid: str) -> bool:
        state[nid] = 1
        for nxt in adj.get(nid, []):
            nxt_state = state.get(nxt, 0)
            if nxt_state == 1:
                return True
            if nxt_state == 0 and dfs(nxt):
                return True
        state[nid] = 2
        return False

    return any(state.get(nid, 0) == 0 and dfs(nid) for nid in node_ids)


async def _validate_node_config(
    node: GraphNode,
    tenant_lookup: TenantLookup,
    errors: list[ValidationErrorOut],
) -> None:
    if node.type == "webhook":
        if not node.config.url.strip():
            errors.append(
                ValidationErrorOut(
                    node_id=node.id,
                    code="INVALID_URL",
                    message="Webhook URL must not be empty.",
                )
            )
        for text_val in [node.config.url, *node.config.headers.values(), *_collect_strings(node.config.body)]:
            if not _has_balanced_templates(text_val):
                errors.append(
                    ValidationErrorOut(
                        node_id=node.id,
                        code="INVALID_TEMPLATE",
                        message="Malformed {{...}} template syntax in webhook config.",
                    )
                )
                break
    elif node.type == "condition":
        if not node.config.expressions:
            errors.append(
                ValidationErrorOut(
                    node_id=node.id,
                    code="EMPTY_CONDITIONS",
                    message="Condition node must define at least one expression.",
                )
            )
        for expr in node.config.expressions:
            if not expr.left.strip():
                errors.append(
                    ValidationErrorOut(
                        node_id=node.id,
                        code="INVALID_CONDITION",
                        message="Condition expression 'left' must not be empty.",
                    )
                )
            for s in _collect_strings([expr.left, expr.right]):
                if not _has_balanced_templates(s):
                    errors.append(
                        ValidationErrorOut(
                            node_id=node.id,
                            code="INVALID_TEMPLATE",
                            message="Malformed {{...}} template syntax in condition.",
                        )
                    )
                    break
    elif node.type == "task":
        if not node.config.title_template.strip():
            errors.append(
                ValidationErrorOut(
                    node_id=node.id,
                    code="INVALID_TITLE_TEMPLATE",
                    message="Task title_template must not be empty.",
                )
            )
        elif not _has_balanced_templates(node.config.title_template):
            errors.append(
                ValidationErrorOut(
                    node_id=node.id,
                    code="INVALID_TEMPLATE",
                    message="Malformed {{...}} template syntax in title_template.",
                )
            )

        if not await tenant_lookup.task_type_exists(node.config.task_type_id):
            errors.append(
                ValidationErrorOut(
                    node_id=node.id,
                    code="TASK_TYPE_NOT_FOUND",
                    message=f"Task type {node.config.task_type_id} does not exist in this tenant.",
                )
            )

        if node.config.assignee.mode == "fixed":
            if node.config.assignee.user_id is None:
                errors.append(
                    ValidationErrorOut(
                        node_id=node.id,
                        code="MISSING_ASSIGNEE",
                        message="Fixed assignee requires user_id.",
                    )
                )
            elif not await tenant_lookup.active_user_exists(node.config.assignee.user_id):
                errors.append(
                    ValidationErrorOut(
                        node_id=node.id,
                        code="ASSIGNEE_INVALID",
                        message="Fixed assignee user does not exist or is inactive in this tenant.",
                    )
                )
        else:
            tmpl = node.config.assignee.template or ""
            if not tmpl.strip() or not _has_balanced_templates(tmpl):
                errors.append(
                    ValidationErrorOut(
                        node_id=node.id,
                        code="INVALID_TEMPLATE",
                        message="Template assignee requires valid {{...}} syntax.",
                    )
                )


async def validate_graph(
    graph: dict[str, Any] | WorkflowGraph,
    tenant_lookup: TenantLookup,
    strict: bool = True,
) -> list[ValidationErrorOut]:
    """Validate a workflow graph; returns structured errors without raising."""
    errors: list[ValidationErrorOut] = []

    if isinstance(graph, dict):
        try:
            parsed = WorkflowGraph.model_validate(graph)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err["loc"])
                errors.append(
                    ValidationErrorOut(
                        code="SCHEMA_ERROR",
                        message=f"{loc}: {err['msg']}",
                    )
                )
            return errors
    else:
        parsed = graph

    node_map: dict[str, GraphNode] = {}
    for node in parsed.nodes:
        if node.id in node_map:
            errors.append(
                ValidationErrorOut(
                    node_id=node.id,
                    code="DUPLICATE_NODE_ID",
                    message=f"Duplicate node id '{node.id}'.",
                )
            )
        else:
            node_map[node.id] = node

    triggers = [n for n in parsed.nodes if n.type == "trigger"]
    if len(triggers) == 0:
        errors.append(
            ValidationErrorOut(
                code="MISSING_TRIGGER",
                message="Workflow must have exactly one trigger node.",
            )
        )
    elif len(triggers) > 1:
        for extra in triggers[1:]:
            errors.append(
                ValidationErrorOut(
                    node_id=extra.id,
                    code="MULTIPLE_TRIGGERS",
                    message="Workflow cannot have more than one trigger node.",
                )
            )

    trigger_ids = {t.id for t in triggers}
    adj: dict[str, list[str]] = defaultdict(list)
    outgoing_handles: dict[str, set[str]] = defaultdict(set)

    for edge in parsed.edges:
        src_exists = edge.source in node_map
        tgt_exists = edge.target in node_map
        if not src_exists:
            errors.append(
                ValidationErrorOut(
                    edge_id=edge.id,
                    code="MISSING_SOURCE_NODE",
                    message=f"Edge '{edge.id}' references unknown source '{edge.source}'.",
                )
            )
        if not tgt_exists:
            errors.append(
                ValidationErrorOut(
                    edge_id=edge.id,
                    code="MISSING_TARGET_NODE",
                    message=f"Edge '{edge.id}' references unknown target '{edge.target}'.",
                )
            )
        if src_exists and tgt_exists:
            if edge.target in trigger_ids:
                errors.append(
                    ValidationErrorOut(
                        node_id=edge.target,
                        edge_id=edge.id,
                        code="TRIGGER_HAS_INCOMING",
                        message="Trigger node cannot have incoming edges.",
                    )
                )
            allowed, _ = _handle_rules(node_map[edge.source])
            if edge.source_handle not in allowed:
                errors.append(
                    ValidationErrorOut(
                        node_id=edge.source,
                        edge_id=edge.id,
                        code="INVALID_SOURCE_HANDLE",
                        message=(
                            f"Handle '{edge.source_handle}' is invalid for "
                            f"node type '{node_map[edge.source].type}'."
                        ),
                    )
                )
            adj[edge.source].append(edge.target)
            outgoing_handles[edge.source].add(edge.source_handle)

    if _detect_cycle(set(node_map.keys()), adj):
        errors.append(
            ValidationErrorOut(
                code="CYCLE_DETECTED",
                message="Workflow graph contains a cycle.",
            )
        )

    for node in node_map.values():
        await _validate_node_config(node, tenant_lookup, errors)

    if strict:
        for node in node_map.values():
            _, required = _handle_rules(node)
            connected = outgoing_handles.get(node.id, set())
            for handle in sorted(required - connected):
                errors.append(
                    ValidationErrorOut(
                        node_id=node.id,
                        code="UNCONNECTED_HANDLE",
                        message=f"Node '{node.id}' is missing required outgoing edge for '{handle}'.",
                    )
                )

        if triggers:
            reachable: set[str] = set()
            q: deque[str] = deque([triggers[0].id])
            while q:
                cur = q.popleft()
                if cur in reachable:
                    continue
                reachable.add(cur)
                for nxt in adj.get(cur, []):
                    if nxt not in reachable:
                        q.append(nxt)
            for nid in node_map:
                if nid not in reachable:
                    errors.append(
                        ValidationErrorOut(
                            node_id=nid,
                            code="ORPHAN_NODE",
                            message=f"Node '{nid}' is not reachable from the trigger node.",
                        )
                    )

    return errors
