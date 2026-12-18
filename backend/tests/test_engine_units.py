import httpx
import pytest

from app.engine.conditions import ConditionError, evaluate
from app.engine.nodes.webhook import SSRFBlockedError, handle_webhook
from app.engine.state_machine import InvalidTransition, transition_run_status
from app.engine.template import TemplateError, resolve_template
from app.schemas.graph import WebhookNode


def test_template_resolution_and_errors() -> None:
    ctx = {
        "trigger": {"payload": {"email": "a@b.com", "count": 42, "items": [{"id": "x1"}]}},
        "nodes": {"w1": {"output": {"status_code": 200}}},
    }
    assert resolve_template("{{trigger.payload.email}}", ctx) == "a@b.com"
    assert resolve_template("{{trigger.payload.count}}", ctx) == 42  # raw typed
    assert resolve_template("id={{trigger.payload.items.0.id}}", ctx) == "id=x1"
    assert resolve_template({"code": "{{nodes.w1.output.status_code}}"}, ctx) == {"code": 200}

    with pytest.raises(TemplateError, match="trigger.payload.missing"):
        resolve_template("{{trigger.payload.missing}}", ctx)


def test_conditions_all_operators_and_errors() -> None:
    ctx = {
        "trigger": {
            "payload": {
                "age": "25",
                "tags": ["vip", "beta"],
                "name": "Alice",
                "empty_str": "",
                "empty_list": [],
                "empty_dict": {},
                "none_val": None,
                "bad_num": "abc",
            }
        }
    }

    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.name}}", "operator": "==", "right": "Alice"}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.name}}", "operator": "!=", "right": "Bob"}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.age}}", "operator": ">", "right": 20}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.age}}", "operator": ">=", "right": 25}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.age}}", "operator": "<", "right": 30}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.age}}", "operator": "<=", "right": 25}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.name}}", "operator": "contains", "right": "lic"}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.tags}}", "operator": "contains", "right": "vip"}]}, ctx) is True
    assert evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.name}}", "operator": "starts_with", "right": "Al"}]}, ctx) is True

    for key in ("empty_str", "empty_list", "empty_dict", "none_val"):
        assert evaluate({"logic": "AND", "expressions": [{"left": f"{{{{trigger.payload.{key}}}}}", "operator": "is_empty"}]}, ctx) is True

    # AND / OR logic
    assert evaluate(
        {
            "logic": "OR",
            "expressions": [
                {"left": "{{trigger.payload.name}}", "operator": "==", "right": "Nobody"},
                {"left": "{{trigger.payload.age}}", "operator": ">", "right": 18},
            ],
        },
        ctx,
    ) is True

    # Numeric coercion error
    with pytest.raises(ConditionError):
        evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.bad_num}}", "operator": ">", "right": 10}]}, ctx)

    # Missing var error
    with pytest.raises(TemplateError):
        evaluate({"logic": "AND", "expressions": [{"left": "{{trigger.payload.nope}}", "operator": "==", "right": 1}]}, ctx)


def test_state_machine_transitions() -> None:
    assert transition_run_status("pending", "running") == "running"
    assert transition_run_status("running", "paused") == "paused"
    assert transition_run_status("paused", "running") == "running"
    assert transition_run_status("running", "success") == "success"

    for cur, nxt in [("pending", "success"), ("success", "running"), ("failed", "running")]:
        with pytest.raises(InvalidTransition):
            transition_run_status(cur, nxt)


@pytest.mark.asyncio
async def test_webhook_node_mock_transport_retry_timeout_branch_and_ssrf() -> None:
    ctx = {"trigger": {"payload": {"id": 7}}, "nodes": {}}

    # 1. Success
    node_ok = WebhookNode.model_validate(
        {
            "id": "w1",
            "type": "webhook",
            "position": {"x": 0, "y": 0},
            "config": {"method": "POST", "url": "https://api.example.com/items/{{trigger.payload.id}}"},
        }
    )
    res_ok = await handle_webhook(
        node_ok,
        ctx,
        {
            "transport": httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True})),
            "skip_ssrf_for_mock": True,
        },
    )
    assert res_ok.status == "success"
    assert res_ok.handle == "default"
    assert res_ok.output["status_code"] == 200

    # 2. Retry then success
    calls = {"n": 0}

    def retry_handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 2:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(201, json={"created": True})

    node_retry = WebhookNode.model_validate(
        {
            "id": "w2",
            "type": "webhook",
            "position": {"x": 0, "y": 0},
            "config": {
                "method": "POST",
                "url": "https://api.example.com/retry",
                "retry": {"attempts": 2, "backoff_sec": 0},
            },
        }
    )
    res_retry = await handle_webhook(
        node_retry,
        ctx,
        {"transport": httpx.MockTransport(retry_handler), "skip_ssrf_for_mock": True},
    )
    assert res_retry.status == "success"
    assert res_retry.attempt == 2

    # 3. Timeout
    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    res_timeout = await handle_webhook(
        node_ok,
        ctx,
        {"transport": httpx.MockTransport(timeout_handler), "skip_ssrf_for_mock": True},
    )
    assert res_timeout.status == "failed"
    assert res_timeout.handle == "halt"

    # 4. 4xx failure with on_failure=branch
    node_branch = WebhookNode.model_validate(
        {
            "id": "w3",
            "type": "webhook",
            "position": {"x": 0, "y": 0},
            "config": {"method": "GET", "url": "https://api.example.com/404", "on_failure": "branch"},
        }
    )
    res_branch = await handle_webhook(
        node_branch,
        ctx,
        {
            "transport": httpx.MockTransport(lambda req: httpx.Response(404, text="missing")),
            "skip_ssrf_for_mock": True,
        },
    )
    assert res_branch.status == "failed"
    assert res_branch.handle == "failure"

    # 5. SSRF blocked
    for bad_url in ("http://127.0.0.1:8000/secret", "http://localhost/admin", "http://169.254.169.254/latest"):
        node_ssrf = WebhookNode.model_validate(
            {
                "id": "w-ssrf",
                "type": "webhook",
                "position": {"x": 0, "y": 0},
                "config": {"method": "GET", "url": bad_url},
            }
        )
        with pytest.raises(SSRFBlockedError):
            await handle_webhook(node_ssrf, ctx, {"allow_private_webhooks": False})
