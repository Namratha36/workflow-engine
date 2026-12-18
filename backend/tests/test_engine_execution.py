import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.db.session import tenant_session
from app.engine.executor import execute_run
from app.engine.recovery import recover_incomplete_runs
from app.engine.service import create_run
from app.models.run import NodeRun, WorkflowRun
from app.models.workflow import Workflow, WorkflowVersion


async def _create_published_workflow(
    client: AsyncClient,
    platform_headers: dict[str, str],
    slug: str,
    graph: dict,
) -> tuple[UUID, UUID, UUID, dict[str, str]]:
    t_resp = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": f"Exec {slug}",
            "slug": slug,
            "admin_email": f"admin@{slug}.test",
            "admin_name": "Admin",
            "admin_password": "StrongPassword123!",
        },
    )
    assert t_resp.status_code == 201
    tid = UUID(t_resp.json()["tenant_id"])

    login = await client.post(
        "/auth/login",
        json={"tenant_slug": slug, "email": f"admin@{slug}.test", "password": "StrongPassword123!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    wf_resp = await client.post("/workflows", headers=headers, json={"name": "Exec WF"})
    wf_id = UUID(wf_resp.json()["id"])

    assert (
        await client.put(f"/workflows/{wf_id}/draft", headers=headers, json={"graph": graph})
    ).status_code == 200
    pub = await client.post(f"/workflows/{wf_id}/publish", headers=headers)
    assert pub.status_code == 200
    ver_id = UUID(pub.json()["id"])
    return tid, wf_id, ver_id, headers


def _branching_graph() -> dict:
    return {
        "nodes": [
            {"id": "t-1", "type": "trigger", "position": {"x": 0, "y": 0}, "config": {}},
            {
                "id": "c-1",
                "type": "condition",
                "position": {"x": 100, "y": 0},
                "config": {
                    "logic": "AND",
                    "expressions": [{"left": "{{trigger.payload.amount}}", "operator": ">", "right": 100}],
                },
            },
            {
                "id": "w-true",
                "type": "webhook",
                "position": {"x": 200, "y": 0},
                "config": {"method": "POST", "url": "https://api.example.com/high", "on_failure": "branch"},
            },
            {
                "id": "w-false",
                "type": "webhook",
                "position": {"x": 200, "y": 100},
                "config": {"method": "POST", "url": "https://api.example.com/low", "on_failure": "halt"},
            },
            {
                "id": "w-fallback",
                "type": "webhook",
                "position": {"x": 300, "y": 0},
                "config": {"method": "POST", "url": "https://api.example.com/fallback", "on_failure": "halt"},
            },
        ],
        "edges": [
            {"id": "e1", "source": "t-1", "target": "c-1", "source_handle": "default"},
            {"id": "e2", "source": "c-1", "target": "w-true", "source_handle": "true"},
            {"id": "e3", "source": "c-1", "target": "w-false", "source_handle": "false"},
            {"id": "e4", "source": "w-true", "target": "w-fallback", "source_handle": "failure"},
        ],
    }


@pytest.mark.asyncio
async def test_traversal_branches_and_max_steps(
    client: AsyncClient, platform_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    slug = f"trav-{uuid4().hex[:8]}"
    tid, wf_id, ver_id, _ = await _create_published_workflow(
        client, platform_headers, slug, _branching_graph()
    )

    try:
        def transport_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/high":
                return httpx.Response(500, text="boom")
            return httpx.Response(200, json={"path": req.url.path})

        transport = httpx.MockTransport(transport_handler)

        # True branch -> w-true fails -> w-fallback succeeds
        async with tenant_session(tid) as s:
            wf = (await s.execute(select(Workflow).where(Workflow.id == wf_id))).scalar_one()
            ver = (await s.execute(select(WorkflowVersion).where(WorkflowVersion.id == ver_id))).scalar_one()
            run_true, _ = await create_run(s, wf, ver, {"amount": 250})

        await execute_run(run_true.id, tid, transport=transport, skip_ssrf_for_mock=True)

        async with tenant_session(tid) as s:
            r = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run_true.id))).scalar_one()
            nrs = (
                await s.execute(select(NodeRun).where(NodeRun.run_id == r.id).order_by(NodeRun.started_at.asc()))
            ).scalars().all()
            assert r.status == "success"
            assert [nr.node_id for nr in nrs] == ["t-1", "c-1", "w-true", "w-fallback"]
            assert r.output["body"] == {"path": "/fallback"}

        # False branch -> w-false fails with halt -> run failed
        async with tenant_session(tid) as s:
            wf = (await s.execute(select(Workflow).where(Workflow.id == wf_id))).scalar_one()
            ver = (await s.execute(select(WorkflowVersion).where(WorkflowVersion.id == ver_id))).scalar_one()
            run_false, _ = await create_run(s, wf, ver, {"amount": 10})

        fail_transport = httpx.MockTransport(lambda req: httpx.Response(502, text="bad gw"))
        await execute_run(run_false.id, tid, transport=fail_transport, skip_ssrf_for_mock=True)

        async with tenant_session(tid) as s:
            r = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run_false.id))).scalar_one()
            assert r.status == "failed"
            assert "502" in (r.error or "")

        # Max steps guard
        monkeypatch.setattr(settings, "max_steps", 2)
        async with tenant_session(tid) as s:
            wf = (await s.execute(select(Workflow).where(Workflow.id == wf_id))).scalar_one()
            ver = (await s.execute(select(WorkflowVersion).where(WorkflowVersion.id == ver_id))).scalar_one()
            run_max, _ = await create_run(s, wf, ver, {"amount": 10})

        await execute_run(run_max.id, tid, transport=transport, skip_ssrf_for_mock=True)
        async with tenant_session(tid) as s:
            r = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run_max.id))).scalar_one()
            assert r.status == "failed"
            assert "MAX_STEPS" in (r.error or "")
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)


@pytest.mark.asyncio
async def test_idempotency_concurrent_and_rls_and_crash_recovery(
    client: AsyncClient, platform_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    slug_a = f"execa-{uuid4().hex[:8]}"
    slug_b = f"execb-{uuid4().hex[:8]}"
    simple_graph = {
        "nodes": [
            {"id": "t-1", "type": "trigger", "position": {"x": 0, "y": 0}, "config": {}},
            {
                "id": "c-1",
                "type": "condition",
                "position": {"x": 100, "y": 0},
                "config": {"logic": "AND", "expressions": [{"left": "{{trigger.payload.ok}}", "operator": "==", "right": True}]},
            },
            {
                "id": "w-end",
                "type": "webhook",
                "position": {"x": 200, "y": 0},
                "config": {"method": "POST", "url": "https://api.example.com/done", "on_failure": "halt"},
            },
        ],
        "edges": [
            {"id": "e1", "source": "t-1", "target": "c-1", "source_handle": "default"},
            {"id": "e2", "source": "c-1", "target": "w-end", "source_handle": "true"},
            {"id": "e3", "source": "c-1", "target": "w-end", "source_handle": "false"},
        ],
    }

    _orig_async_client = httpx.AsyncClient
    _mock_transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"done": True}))

    def _mock_client(*args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs["transport"] = _mock_transport
        return _orig_async_client(*args, **kwargs)

    monkeypatch.setattr("app.engine.nodes.webhook.httpx.AsyncClient", _mock_client)
    monkeypatch.setattr(settings, "allow_private_webhooks", True)
    tid_a, wf_a, ver_a, headers_a = await _create_published_workflow(
        client, platform_headers, slug_a, simple_graph
    )
    tid_b, _, _, _ = await _create_published_workflow(
        client, platform_headers, slug_b, simple_graph
    )

    try:
        # 1. Test /workflows/{id}/test-run endpoint
        tr = await client.post(
            f"/workflows/{wf_a}/test-run", headers=headers_a, json={"payload": {"ok": True}}
        )
        assert tr.status_code == 200
        assert tr.json()["status"] == "success"
        assert len(tr.json()["node_runs"]) == 3

        # 2. Idempotency: 20 concurrent creates with one key -> exactly 1 run
        async def _create_concurrent() -> tuple[UUID, bool]:
            async with tenant_session(tid_a) as s:
                wf = (await s.execute(select(Workflow).where(Workflow.id == wf_a))).scalar_one()
                ver = (await s.execute(select(WorkflowVersion).where(WorkflowVersion.id == ver_a))).scalar_one()
                run, created = await create_run(s, wf, ver, {"ok": True}, idempotency_key="idem-20")
                return run.id, created

        results = await asyncio.gather(*[_create_concurrent() for _ in range(20)])
        assert len({r[0] for r in results}) == 1
        assert sum(1 for r in results if r[1]) == 1

        # 3. RLS: Tenant B cannot read Tenant A's runs/node_runs; wf_app cannot DELETE
        async with tenant_session(tid_b) as s:
            assert (await s.execute(select(WorkflowRun))).scalars().all() == []
            assert (await s.execute(select(NodeRun))).scalars().all() == []

        with pytest.raises(DBAPIError):
            async with tenant_session(tid_a) as s:
                await s.execute(text("DELETE FROM workflow_runs"))

        # 4. Crash recovery: simulate run paused mid-flight at c-1 (t-1 already succeeded)
        async with tenant_session(tid_a) as s:
            wf = (await s.execute(select(Workflow).where(Workflow.id == wf_a))).scalar_one()
            ver = (await s.execute(select(WorkflowVersion).where(WorkflowVersion.id == ver_a))).scalar_one()
            crashed_run = WorkflowRun(
                tenant_id=tid_a,
                workflow_id=wf.id,
                version_id=ver.id,
                status="running",
                mode="async",
                input_payload={"ok": True},
                context={"trigger": {"payload": {"ok": True}}, "nodes": {"t-1": {"output": {"ok": True}}}},
                current_node_id="c-1",
                started_at=datetime.now(UTC),
            )
            s.add(crashed_run)
            await s.flush()
            s.add(
                NodeRun(
                    tenant_id=tid_a,
                    run_id=crashed_run.id,
                    node_id="t-1",
                    node_type="trigger",
                    status="success",
                    output={"ok": True},
                    finished_at=datetime.now(UTC),
                )
            )
            s.add(
                NodeRun(
                    tenant_id=tid_a,
                    run_id=crashed_run.id,
                    node_id="c-1",
                    node_type="condition",
                    status="running",
                )
            )
            crashed_id = crashed_run.id

        tasks = await recover_incomplete_runs()
        await asyncio.gather(*tasks)

        async with tenant_session(tid_a) as s:
            recovered = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == crashed_id))).scalar_one()
            nrs = (
                await s.execute(select(NodeRun).where(NodeRun.run_id == crashed_id).order_by(NodeRun.started_at.asc()))
            ).scalars().all()
            assert recovered.status == "success"
            assert [nr.node_id for nr in nrs] == ["t-1", "c-1", "w-end"]
    finally:
        await client.delete(f"/platform/tenants/{tid_a}", headers=platform_headers)
        await client.delete(f"/platform/tenants/{tid_b}", headers=platform_headers)
