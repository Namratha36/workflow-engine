from uuid import UUID, uuid4

import pytest

from app.engine.validator import validate_graph


class FakeLookup:
    def __init__(self, task_types: set[UUID], users: set[UUID]) -> None:
        self._task_types = task_types
        self._users = users

    async def task_type_exists(self, task_type_id: UUID) -> bool:
        return task_type_id in self._task_types

    async def active_user_exists(self, user_id: UUID) -> bool:
        return user_id in self._users


def _webhook_node(nid: str = "wh-1", on_failure: str = "halt", url: str = "https://example.com/{{trigger.payload.id}}") -> dict:
    return {
        "id": nid,
        "type": "webhook",
        "position": {"x": 200, "y": 100},
        "config": {
            "method": "POST",
            "url": url,
            "headers": {},
            "body": {"hello": "{{trigger.payload.name}}"},
            "timeout_sec": 10,
            "retry": {"attempts": 1, "backoff_sec": 1},
            "on_failure": on_failure,
        },
    }


def _trigger_node(nid: str = "t-1") -> dict:
    return {"id": nid, "type": "trigger", "position": {"x": 50, "y": 100}, "config": {}}


@pytest.mark.asyncio
async def test_validator_trigger_and_structural_rules() -> None:
    lookup = FakeLookup(set(), set())

    # Missing trigger
    errs = await validate_graph({"nodes": [_webhook_node()], "edges": []}, lookup, strict=False)
    assert any(e.code == "MISSING_TRIGGER" for e in errs)

    # Multiple triggers
    errs = await validate_graph(
        {"nodes": [_trigger_node("t-1"), _trigger_node("t-2")], "edges": []},
        lookup,
        strict=False,
    )
    assert any(e.code == "MULTIPLE_TRIGGERS" for e in errs)

    # Duplicate node id
    errs = await validate_graph(
        {"nodes": [_trigger_node("t-1"), _webhook_node("t-1")], "edges": []},
        lookup,
        strict=False,
    )
    assert any(e.code == "DUPLICATE_NODE_ID" for e in errs)

    # Trigger incoming edge
    errs = await validate_graph(
        {
            "nodes": [_trigger_node("t-1"), _webhook_node("wh-1")],
            "edges": [{"id": "e1", "source": "wh-1", "target": "t-1", "source_handle": "default"}],
        },
        lookup,
        strict=False,
    )
    assert any(e.code == "TRIGGER_HAS_INCOMING" for e in errs)

    # Missing edge source/target
    errs = await validate_graph(
        {
            "nodes": [_trigger_node("t-1")],
            "edges": [{"id": "e1", "source": "t-1", "target": "ghost", "source_handle": "default"}],
        },
        lookup,
        strict=False,
    )
    assert any(e.code == "MISSING_TARGET_NODE" for e in errs)


@pytest.mark.asyncio
async def test_validator_cycle_detection() -> None:
    lookup = FakeLookup(set(), set())
    graph = {
        "nodes": [_trigger_node("t-1"), _webhook_node("w1"), _webhook_node("w2")],
        "edges": [
            {"id": "e1", "source": "t-1", "target": "w1", "source_handle": "default"},
            {"id": "e2", "source": "w1", "target": "w2", "source_handle": "default"},
            {"id": "e3", "source": "w2", "target": "w1", "source_handle": "default"},
        ],
    }
    errs = await validate_graph(graph, lookup, strict=False)
    assert any(e.code == "CYCLE_DETECTED" for e in errs)


@pytest.mark.asyncio
async def test_validator_strict_vs_lenient_handles_and_orphans() -> None:
    lookup = FakeLookup(set(), set())
    graph = {
        "nodes": [
            _trigger_node("t-1"),
            {
                "id": "cond-1",
                "type": "condition",
                "position": {"x": 150, "y": 100},
                "config": {
                    "logic": "AND",
                    "expressions": [{"left": "{{trigger.payload.x}}", "operator": "==", "right": 1}],
                },
            },
            _webhook_node("w-true"),
            _webhook_node("w-orphan"),
        ],
        "edges": [
            {"id": "e1", "source": "t-1", "target": "cond-1", "source_handle": "default"},
            {"id": "e2", "source": "cond-1", "target": "w-true", "source_handle": "true"},
        ],
    }

    lenient_errs = await validate_graph(graph, lookup, strict=False)
    assert lenient_errs == []

    strict_errs = await validate_graph(graph, lookup, strict=True)
    codes = {e.code for e in strict_errs}
    assert "UNCONNECTED_HANDLE" in codes
    assert "ORPHAN_NODE" in codes


@pytest.mark.asyncio
async def test_validator_webhook_branch_task_and_templates() -> None:
    tt_id = uuid4()
    uid = uuid4()
    lookup = FakeLookup({tt_id}, {uid})

    graph = {
        "nodes": [
            _trigger_node("t-1"),
            _webhook_node("w-1", on_failure="branch", url="https://api.test/{{unclosed"),
            {
                "id": "task-1",
                "type": "task",
                "position": {"x": 300, "y": 100},
                "config": {
                    "task_type_id": str(tt_id),
                    "assignee": {"mode": "fixed", "user_id": str(uid)},
                    "title_template": "Approve {{trigger.payload.id}}",
                },
            },
            _webhook_node("w-done"),
        ],
        "edges": [
            {"id": "e1", "source": "t-1", "target": "w-1", "source_handle": "default"},
            {"id": "e2", "source": "w-1", "target": "task-1", "source_handle": "default"},
            {"id": "e3", "source": "task-1", "target": "w-done", "source_handle": "success"},
        ],
    }

    errs = await validate_graph(graph, lookup, strict=True)
    codes = {e.code for e in errs}
    assert "INVALID_TEMPLATE" in codes
    assert "UNCONNECTED_HANDLE" in codes  # w-1 missing failure branch
