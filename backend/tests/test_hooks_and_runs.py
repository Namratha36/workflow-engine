import asyncio
import hashlib
import hmac
from uuid import UUID, uuid4

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.core.rate_limit import rate_limiter


def _sign(secret: str, raw: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()


async def _setup_tenant(
    client: AsyncClient, platform_headers: dict[str, str], slug: str
) -> tuple[UUID, UUID, dict[str, str], str]:
    r = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": f"Hook {slug}",
            "slug": slug,
            "admin_email": f"admin@{slug}.test",
            "admin_name": "Admin",
            "admin_password": "StrongPassword123!",
        },
    )
    assert r.status_code == 201
    tid = UUID(r.json()["tenant_id"])
    uid = UUID(r.json()["admin_user_id"])
    login = await client.post(
        "/auth/login",
        json={"tenant_slug": slug, "email": f"admin@{slug}.test", "password": "StrongPassword123!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    t_settings = (await client.get("/tenant/settings", headers=headers)).json()
    return tid, uid, headers, t_settings["webhook_signing_secret"]


async def _create_and_publish_webhook_wf(
    client: AsyncClient, headers: dict[str, str], name: str = "HookWF"
) -> tuple[str, str]:
    wf = (await client.post("/workflows", headers=headers, json={"name": name})).json()
    graph = {
        "nodes": [
            {"id": "t-1", "type": "trigger", "position": {"x": 0, "y": 0}, "config": {}},
            {
                "id": "w-1",
                "type": "webhook",
                "position": {"x": 100, "y": 0},
                "config": {
                    "method": "POST",
                    "url": "https://api.example.com/notify",
                    "body": {"email": "{{trigger.payload.email}}"},
                },
            },
        ],
        "edges": [{"id": "e1", "source": "t-1", "target": "w-1", "source_handle": "default"}],
    }
    assert (await client.put(f"/workflows/{wf['id']}/draft", headers=headers, json={"graph": graph})).status_code == 200
    assert (await client.post(f"/workflows/{wf['id']}/publish", headers=headers)).status_code == 200
    return wf["id"], wf["webhook_token"]


@pytest.mark.asyncio
async def test_public_trigger_validation_hmac_and_rate_limit(
    client: AsyncClient, platform_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    await rate_limiter.reset()
    slug_a = f"hka-{uuid4().hex[:8]}"
    slug_b = f"hkb-{uuid4().hex[:8]}"
    tid_a, _, headers_a, secret_a = await _setup_tenant(client, platform_headers, slug_a)
    tid_b, _, headers_b, _ = await _setup_tenant(client, platform_headers, slug_b)

    seen_bodies: list[bytes] = []
    _orig = httpx.AsyncClient

    def _handler(req: httpx.Request) -> httpx.Response:
        seen_bodies.append(req.content)
        return httpx.Response(200, json={"echo": req.content.decode()})

    _mock_tr = httpx.MockTransport(_handler)
    monkeypatch.setattr("app.engine.nodes.webhook.httpx.AsyncClient", lambda *a, **kw: _orig(*a, **{**kw, "transport": _mock_tr}))
    monkeypatch.setattr(settings, "allow_private_webhooks", True)

    try:
        # 1. Unknown token -> identical 404
        r404_1 = await client.post("/hooks/unknown-token-1", json={})
        r404_2 = await client.post("/hooks/unknown-token-2", json={})
        assert r404_1.status_code == 404
        assert r404_1.json() == r404_2.json() == {"error": "not_found"}

        # 2. Unpublished workflow -> 409
        unpub = (await client.post("/workflows", headers=headers_a, json={"name": "DraftOnly"})).json()
        r409 = await client.post(f"/hooks/{unpub['webhook_token']}", json={})
        assert r409.status_code == 409
        assert r409.json() == {"error": "workflow_not_published"}

        wf_a, tok_a = await _create_and_publish_webhook_wf(client, headers_a, "WF A")
        _, tok_b = await _create_and_publish_webhook_wf(client, headers_b, "WF B")

        # 3. Invalid JSON / non-object -> 422; > 1MB -> 413
        r422 = await client.post(
            f"/hooks/{tok_a}",
            content=b"not-json",
            headers={"Content-Type": "application/json"},
        )
        assert r422.status_code == 422
        assert r422.json() == {"error": "invalid_payload"}

        r413 = await client.post(
            f"/hooks/{tok_a}",
            content=b"{" + b"a" * 1_048_600 + b"}",
            headers={"Content-Type": "application/json"},
        )
        assert r413.status_code == 413

        # 4. HMAC optional when require_signature=false; invalid still 401
        bad_sig = await client.post(
            f"/hooks/{tok_a}?mode=sync",
            content=b'{"email":"opt@test.io"}',
            headers={"X-Signature": "sha256=deadbeef"},
        )
        assert bad_sig.status_code == 401
        assert bad_sig.json() == {"error": "invalid_signature"}

        ok_no_sig = await client.post(
            f"/hooks/{tok_a}?mode=sync",
            content=b'{"email":"opt@test.io"}',
        )
        assert ok_no_sig.status_code == 200
        assert ok_no_sig.json()["status"] == "success"
        assert b'"email":"opt@test.io"' in seen_bodies[-1] or b'"email": "opt@test.io"' in seen_bodies[-1]

        # Enable require_signature -> missing 401, valid 200
        assert (
            await client.patch(
                "/tenant/settings", headers=headers_a, json={"require_signature": True}
            )
        ).status_code == 200
        req_sig_missing = await client.post(f"/hooks/{tok_a}?mode=sync", content=b'{"email":"s@t.io"}')
        assert req_sig_missing.status_code == 401
        assert req_sig_missing.json() == {"error": "signature_required"}

        raw = b'{"email":"signed@t.io"}'
        req_sig_ok = await client.post(
            f"/hooks/{tok_a}?mode=sync",
            content=raw,
            headers={"X-Signature": _sign(secret_a, raw)},
        )
        assert req_sig_ok.status_code == 200
        assert req_sig_ok.json()["status"] == "success"

        # Disable require_signature for rate-limit test
        await client.patch("/tenant/settings", headers=headers_a, json={"require_signature": False})

        # 5. Rate limit: set limit=3 -> 4th call gets 429 + Retry-After; tenant B unaffected
        await rate_limiter.reset()
        await client.patch("/tenant/settings", headers=headers_a, json={"rate_limit_per_min": 3})
        for _ in range(3):
            assert (await client.post(f"/hooks/{tok_a}?mode=async", json={"email": "rl@t.io"})).status_code == 202
        r429 = await client.post(f"/hooks/{tok_a}?mode=async", json={"email": "rl@t.io"})
        assert r429.status_code == 429
        assert "Retry-After" in r429.headers
        assert (await client.post(f"/hooks/{tok_b}?mode=async", json={"email": "b@t.io"})).status_code == 202

        # 6. Suspended tenant -> 403
        await client.post(f"/platform/tenants/{tid_a}/suspend", headers=platform_headers)
        r403 = await client.post(f"/hooks/{tok_a}", json={})
        assert r403.status_code == 403
        assert r403.json() == {"error": "tenant_suspended"}
        await client.post(f"/platform/tenants/{tid_a}/activate", headers=platform_headers)
    finally:
        await client.delete(f"/platform/tenants/{tid_a}", headers=platform_headers)
        await client.delete(f"/platform/tenants/{tid_b}", headers=platform_headers)


@pytest.mark.asyncio
async def test_idempotency_sync_timeout_paused_polling_and_run_history(
    client: AsyncClient, platform_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    await rate_limiter.reset()
    slug_a = f"hpa-{uuid4().hex[:8]}"
    slug_b = f"hpb-{uuid4().hex[:8]}"
    tid_a, uid_a, headers_a, _ = await _setup_tenant(client, platform_headers, slug_a)
    tid_b, _, headers_b, _ = await _setup_tenant(client, platform_headers, slug_b)

    _orig = httpx.AsyncClient
    delay_state = {"delay": 0.0}

    async def _async_handler(req: httpx.Request) -> httpx.Response:
        if delay_state["delay"] > 0:
            await asyncio.sleep(delay_state["delay"])
        return httpx.Response(200, json={"ok": True})

    _mock_tr = httpx.MockTransport(_async_handler)
    monkeypatch.setattr("app.engine.nodes.webhook.httpx.AsyncClient", lambda *a, **kw: _orig(*a, **{**kw, "transport": _mock_tr}))
    monkeypatch.setattr(settings, "allow_private_webhooks", True)

    try:
        wf_a1, tok_a1 = await _create_and_publish_webhook_wf(client, headers_a, "WF A1")
        wf_a2, tok_a2 = await _create_and_publish_webhook_wf(client, headers_a, "WF A2")
        _, tok_b = await _create_and_publish_webhook_wf(client, headers_b, "WF B")

        # 1. Idempotency: same key twice -> 1 run, 2nd call 200 deduplicated
        r1 = await client.post(
            f"/hooks/{tok_a1}?mode=async",
            headers={"Idempotency-Key": "k-1"},
            json={"email": "a@test.io"},
        )
        assert r1.status_code == 202
        r2 = await client.post(
            f"/hooks/{tok_a1}?mode=async",
            headers={"Idempotency-Key": "k-1"},
            json={"email": "a@test.io"},
        )
        assert r2.status_code == 200
        assert r2.json()["deduplicated"] is True
        assert r2.json()["run_id"] == r1.json()["run_id"]

        # Same key on different workflow or tenant creates separate runs
        r_diff_wf = await client.post(
            f"/hooks/{tok_a2}?mode=async",
            headers={"Idempotency-Key": "k-1"},
            json={"email": "a@test.io"},
        )
        assert r_diff_wf.status_code == 202
        assert r_diff_wf.json()["run_id"] != r1.json()["run_id"]

        r_diff_tenant = await client.post(
            f"/hooks/{tok_b}?mode=async",
            headers={"Idempotency-Key": "k-1"},
            json={"email": "b@test.io"},
        )
        assert r_diff_tenant.status_code == 202

        # 20 concurrent calls with one key -> 1 created (202), 19 deduplicated (200)
        conc = await asyncio.gather(
            *[
                client.post(
                    f"/hooks/{tok_a1}?mode=async",
                    headers={"Idempotency-Key": "k-concurrent"},
                    json={"email": "c@test.io"},
                )
                for _ in range(20)
            ]
        )
        assert [c.status_code for c in conc].count(202) == 1
        assert [c.status_code for c in conc].count(200) == 19
        assert len({c.json()["run_id"] for c in conc}) == 1

        # No key -> every call creates a new run
        n1 = await client.post(f"/hooks/{tok_a1}?mode=async", json={"email": "n1@t.io"})
        n2 = await client.post(f"/hooks/{tok_a1}?mode=async", json={"email": "n2@t.io"})
        assert n1.json()["run_id"] != n2.json()["run_id"]

        # 2. Poll public status until success; wrong workflow token -> 404
        for _ in range(40):
            poll = await client.get(f"/hooks/runs/{n1.json()['run_id']}?token={tok_a1}")
            if poll.status_code == 200 and poll.json()["status"] == "success":
                break
            await asyncio.sleep(0.05)
        assert poll.json()["status"] == "success"
        assert (await client.get(f"/hooks/runs/{n1.json()['run_id']}?token={tok_a2}")).status_code == 404

        # 3. Sync timeout -> returns 202, background run still finishes
        monkeypatch.setattr(settings, "sync_timeout_sec", 0.05)
        delay_state["delay"] = 0.25
        slow = await client.post(f"/hooks/{tok_a1}?mode=sync", json={"email": "slow@t.io"})
        assert slow.status_code == 202
        slow_id = slow.json()["run_id"]
        await asyncio.sleep(0.35)
        slow_poll = await client.get(f"/hooks/runs/{slow_id}?token={tok_a1}")
        assert slow_poll.json()["status"] == "success"
        delay_state["delay"] = 0.0
        monkeypatch.setattr(settings, "sync_timeout_sec", 25)

        # 4. Sync with Task node -> returns 202 paused
        tt = (await client.post("/task-types", headers=headers_a, json={"name": "PauseTT", "field_schema": []})).json()
        wf_task = (await client.post("/workflows", headers=headers_a, json={"name": "TaskHookWF"})).json()
        task_graph = {
            "nodes": [
                {"id": "t-1", "type": "trigger", "position": {"x": 0, "y": 0}, "config": {}},
                {
                    "id": "task-1",
                    "type": "task",
                    "position": {"x": 100, "y": 0},
                    "config": {
                        "task_type_id": tt["id"],
                        "assignee": {"mode": "fixed", "user_id": str(uid_a)},
                        "title_template": "Approve",
                    },
                },
            ],
            "edges": [{"id": "e1", "source": "t-1", "target": "task-1", "source_handle": "default"}],
        }
        await client.put(f"/workflows/{wf_task['id']}/draft", headers=headers_a, json={"graph": task_graph})
        await client.post(f"/workflows/{wf_task['id']}/publish", headers=headers_a)
        paused_resp = await client.post(f"/hooks/{wf_task['webhook_token']}?mode=sync", json={})
        assert paused_resp.status_code == 202
        assert paused_resp.json()["status"] == "paused"

        # 5. Webhook info & Run history filters/pagination + cross-tenant 404
        info = await client.get(f"/workflows/{wf_a1}/webhook-info", headers=headers_a)
        assert info.status_code == 200
        assert tok_a1 in info.json()["webhook_url"]

        page1 = (await client.get(f"/runs?workflow_id={wf_a1}&limit=2", headers=headers_a)).json()
        assert len(page1["items"]) == 2
        assert page1["next_cursor"] is not None

        page2 = (
            await client.get(
                f"/runs?workflow_id={wf_a1}&limit=2&cursor={page1['next_cursor']}",
                headers=headers_a,
            )
        ).json()
        assert len(page2["items"]) >= 1
        assert page2["items"][0]["id"] not in {i["id"] for i in page1["items"]}

        detail = await client.get(f"/runs/{n1.json()['run_id']}", headers=headers_a)
        assert detail.status_code == 200
        assert len(detail.json()["node_runs"]) == 2

        # Cross-tenant /runs/{id} -> 404
        assert (await client.get(f"/runs/{n1.json()['run_id']}", headers=headers_b)).status_code == 404
    finally:
        await client.delete(f"/platform/tenants/{tid_a}", headers=platform_headers)
        await client.delete(f"/platform/tenants/{tid_b}", headers=platform_headers)
