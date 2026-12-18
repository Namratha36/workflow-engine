import asyncio
from uuid import UUID, uuid4

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.db.session import tenant_session
from app.engine.recovery import recover_incomplete_runs
from app.engine.resume import resume_run
from app.models.run import WorkflowRun
from app.models.task import Notification, Task


async def _create_tenant_admin(
    client: AsyncClient, platform_headers: dict[str, str], slug: str
) -> tuple[UUID, UUID, dict[str, str]]:
    r = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": f"T {slug}",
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
    return tid, uid, {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _create_member(
    client: AsyncClient, admin_headers: dict[str, str], slug: str, email: str
) -> tuple[UUID, dict[str, str]]:
    r = await client.post(
        "/users",
        headers=admin_headers,
        json={"email": email, "name": email.split("@")[0], "role": "member", "password": "MemberPassword123!"},
    )
    assert r.status_code == 201
    uid = UUID(r.json()["id"])
    login = await client.post(
        "/auth/login",
        json={"tenant_slug": slug, "email": email, "password": "MemberPassword123!"},
    )
    return uid, {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _wait_for_run_terminal(tid: UUID, run_id: UUID, timeout: float = 5.0) -> WorkflowRun:
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        async with tenant_session(tid) as s:
            r = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))).scalar_one()
            if r.status in ("success", "failed"):
                return r
        await asyncio.sleep(0.05)
    raise AssertionError(f"Run {run_id} did not reach terminal status within {timeout}s")


@pytest.mark.asyncio
async def test_task_type_field_schema_validation_and_delete_409(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug = f"tt-{uuid4().hex[:8]}"
    tid, uid, headers = await _create_tenant_admin(client, platform_headers, slug)
    try:
        # Reject duplicate names, missing select options, invalid default
        bad_dup = await client.post(
            "/task-types",
            headers=headers,
            json={
                "name": "Dup",
                "field_schema": [
                    {"name": "a", "label": "A", "type": "text"},
                    {"name": "a", "label": "A2", "type": "text"},
                ],
            },
        )
        assert bad_dup.status_code == 422

        bad_opts = await client.post(
            "/task-types",
            headers=headers,
            json={
                "name": "NoOpts",
                "field_schema": [{"name": "choice", "label": "Choice", "type": "single_select"}],
            },
        )
        assert bad_opts.status_code == 422

        bad_def = await client.post(
            "/task-types",
            headers=headers,
            json={
                "name": "BadDef",
                "field_schema": [
                    {"name": "choice", "label": "Choice", "type": "single_select", "options": ["x"], "default": "y"}
                ],
            },
        )
        assert bad_def.status_code == 422

        # Valid task type with all 7 field types
        good = await client.post(
            "/task-types",
            headers=headers,
            json={
                "name": "FullForm",
                "field_schema": [
                    {"name": "notes", "label": "Notes", "type": "text", "required": True, "default": "ok"},
                    {"name": "score", "label": "Score", "type": "number", "required": True, "default": 5},
                    {"name": "due", "label": "Due", "type": "date", "required": True, "default": "2026-12-31"},
                    {"name": "prio", "label": "Priority", "type": "single_select", "options": ["low", "high"], "default": "low"},
                    {"name": "tags", "label": "Tags", "type": "multi_select", "options": ["a", "b"], "default": ["a"]},
                    {"name": "doc", "label": "Doc", "type": "file_upload", "required": False},
                    {"name": "reviewer", "label": "Reviewer", "type": "user_picker", "required": True, "default": str(uid)},
                ],
            },
        )
        assert good.status_code == 201
        tt_id = good.json()["id"]

        # Reference in workflow version -> DELETE returns 409
        wf = (await client.post("/workflows", headers=headers, json={"name": "RefWF"})).json()
        await client.put(
            f"/workflows/{wf['id']}/draft",
            headers=headers,
            json={
                "graph": {
                    "nodes": [
                        {"id": "t-1", "type": "trigger", "position": {"x": 0, "y": 0}, "config": {}},
                        {
                            "id": "task-1",
                            "type": "task",
                            "position": {"x": 100, "y": 0},
                            "config": {
                                "task_type_id": tt_id,
                                "assignee": {"mode": "fixed", "user_id": str(uid)},
                                "title_template": "Review",
                            },
                        },
                    ],
                    "edges": [{"id": "e1", "source": "t-1", "target": "task-1", "source_handle": "default"}],
                }
            },
        )
        assert (await client.delete(f"/task-types/{tt_id}", headers=headers)).status_code == 409
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)


@pytest.mark.asyncio
async def test_task_pause_complete_reject_concurrent_and_form_errors(
    client: AsyncClient, platform_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    slug = f"taskflow-{uuid4().hex[:8]}"
    tid, admin_id, admin_h = await _create_tenant_admin(client, platform_headers, slug)
    m1_id, m1_h = await _create_member(client, admin_h, slug, "m1@taskflow.test")
    _, m2_h = await _create_member(client, admin_h, slug, "m2@taskflow.test")

    _orig = httpx.AsyncClient
    _mock_tr = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True, "url": str(req.url)}))
    monkeypatch.setattr("app.engine.nodes.webhook.httpx.AsyncClient", lambda *a, **kw: _orig(*a, **{**kw, "transport": _mock_tr}))
    monkeypatch.setattr(settings, "allow_private_webhooks", True)

    try:
        tt = (
            await client.post(
                "/task-types",
                headers=admin_h,
                json={
                    "name": "Approval",
                    "field_schema": [
                        {"name": "amount", "label": "Amount", "type": "number", "required": True},
                        {"name": "decision", "label": "Decision", "type": "single_select", "options": ["yes", "no"], "required": True},
                    ],
                },
            )
        ).json()

        wf = (await client.post("/workflows", headers=admin_h, json={"name": "ApproveWF"})).json()
        graph = {
            "nodes": [
                {"id": "t-1", "type": "trigger", "position": {"x": 0, "y": 0}, "config": {}},
                {
                    "id": "task-1",
                    "type": "task",
                    "position": {"x": 100, "y": 0},
                    "config": {
                        "task_type_id": tt["id"],
                        "assignee": {"mode": "template", "template": "{{trigger.payload.assignee_email}}"},
                        "title_template": "Approve {{trigger.payload.item}}",
                    },
                },
                {
                    "id": "w-ok",
                    "type": "webhook",
                    "position": {"x": 200, "y": 0},
                    "config": {"method": "POST", "url": "https://api.example.com/approved"},
                },
                {
                    "id": "w-rej",
                    "type": "webhook",
                    "position": {"x": 200, "y": 100},
                    "config": {"method": "POST", "url": "https://api.example.com/rejected"},
                },
            ],
            "edges": [
                {"id": "e1", "source": "t-1", "target": "task-1", "source_handle": "default"},
                {"id": "e2", "source": "task-1", "target": "w-ok", "source_handle": "success"},
                {"id": "e3", "source": "task-1", "target": "w-rej", "source_handle": "failure"},
            ],
        }
        assert (await client.put(f"/workflows/{wf['id']}/draft", headers=admin_h, json={"graph": graph})).status_code == 200
        assert (await client.post(f"/workflows/{wf['id']}/publish", headers=admin_h)).status_code == 200

        # 1. Start test-run -> pauses at task-1, creates task + notification
        tr = await client.post(
            f"/workflows/{wf['id']}/test-run",
            headers=admin_h,
            json={"payload": {"item": "Laptop", "assignee_email": "m1@taskflow.test"}},
        )
        assert tr.status_code == 200
        assert tr.json()["status"] == "paused"
        run1_id = UUID(tr.json()["id"])

        mine = (await client.get("/tasks/mine?status=pending", headers=m1_h)).json()
        assert len(mine) == 1
        task_id = mine[0]["id"]
        assert mine[0]["title"] == "Approve Laptop"

        notifs = (await client.get("/notifications", headers=m1_h)).json()
        assert len(notifs) == 1 and notifs[0]["link"] == f"/tasks/{task_id}"
        assert (await client.post(f"/notifications/{notifs[0]['id']}/read", headers=m1_h)).json()["read"] is True

        # Detail includes field_schema
        detail = (await client.get(f"/tasks/{task_id}", headers=m1_h)).json()
        assert len(detail["field_schema"]) == 2

        # Wrong user gets 403
        assert (await client.post(f"/tasks/{task_id}/complete", headers=m2_h, json={"form_data": {}})).status_code == 403

        # Per-field validation errors (422)
        bad_form = await client.post(
            f"/tasks/{task_id}/complete",
            headers=m1_h,
            json={"form_data": {"amount": "not-a-number", "decision": "maybe"}},
        )
        assert bad_form.status_code == 422
        assert set(bad_form.json()["detail"]["errors"].keys()) == {"amount", "decision"}

        # Concurrent complete calls -> exactly one 200, others 409
        resps = await asyncio.gather(
            *[
                client.post(
                    f"/tasks/{task_id}/complete",
                    headers=m1_h,
                    json={"form_data": {"amount": 500, "decision": "yes"}},
                )
                for _ in range(5)
            ]
        )
        codes = [r.status_code for r in resps]
        assert codes.count(200) == 1
        assert codes.count(409) == 4

        finished = await _wait_for_run_terminal(tid, run1_id)
        assert finished.status == "success"
        assert finished.output["body"]["url"].endswith("/approved")

        # 2. Reject -> failure branch continues and finishes
        tr2 = await client.post(
            f"/workflows/{wf['id']}/test-run",
            headers=admin_h,
            json={"payload": {"item": "Desk", "assignee_email": "m1@taskflow.test"}},
        )
        run2_id = UUID(tr2.json()["id"])
        task2_id = (await client.get("/tasks/mine?status=pending", headers=m1_h)).json()[0]["id"]
        rej = await client.post(f"/tasks/{task2_id}/reject", headers=m1_h, json={"reason": "Too expensive"})
        assert rej.status_code == 200
        finished2 = await _wait_for_run_terminal(tid, run2_id)
        assert finished2.status == "success"
        assert finished2.output["body"]["url"].endswith("/rejected")

        # 3. Inactive or unknown template assignee fails the node
        tr_bad = await client.post(
            f"/workflows/{wf['id']}/test-run",
            headers=admin_h,
            json={"payload": {"item": "Ghost", "assignee_email": "nobody@other.test"}},
        )
        assert tr_bad.status_code == 200
        assert tr_bad.json()["status"] == "failed"
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)


@pytest.mark.asyncio
async def test_reject_without_failure_edge_deactivate_reassign_recovery_and_rls(
    client: AsyncClient, platform_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    slug_a = f"reja-{uuid4().hex[:8]}"
    slug_b = f"rejb-{uuid4().hex[:8]}"
    tid_a, _, admin_a = await _create_tenant_admin(client, platform_headers, slug_a)
    tid_b, _, admin_b = await _create_tenant_admin(client, platform_headers, slug_b)
    m1_id, m1_h = await _create_member(client, admin_a, slug_a, "m1@reja.test")
    m2_id, m2_h = await _create_member(client, admin_a, slug_a, "m2@reja.test")

    _orig = httpx.AsyncClient
    _mock_tr = httpx.MockTransport(lambda req: httpx.Response(200, json={"done": True}))
    monkeypatch.setattr("app.engine.nodes.webhook.httpx.AsyncClient", lambda *a, **kw: _orig(*a, **{**kw, "transport": _mock_tr}))
    monkeypatch.setattr(settings, "allow_private_webhooks", True)

    try:
        tt = (await client.post("/task-types", headers=admin_a, json={"name": "Simple", "field_schema": []})).json()
        wf = (await client.post("/workflows", headers=admin_a, json={"name": "NoFailEdge"})).json()
        graph = {
            "nodes": [
                {"id": "t-1", "type": "trigger", "position": {"x": 0, "y": 0}, "config": {}},
                {
                    "id": "task-1",
                    "type": "task",
                    "position": {"x": 100, "y": 0},
                    "config": {
                        "task_type_id": tt["id"],
                        "assignee": {"mode": "fixed", "user_id": str(m1_id)},
                        "title_template": "Do work",
                    },
                },
                {
                    "id": "w-ok",
                    "type": "webhook",
                    "position": {"x": 200, "y": 0},
                    "config": {"method": "POST", "url": "https://api.example.com/done"},
                },
            ],
            "edges": [
                {"id": "e1", "source": "t-1", "target": "task-1", "source_handle": "default"},
                {"id": "e2", "source": "task-1", "target": "w-ok", "source_handle": "success"},
            ],
        }
        await client.put(f"/workflows/{wf['id']}/draft", headers=admin_a, json={"graph": graph})
        await client.post(f"/workflows/{wf['id']}/publish", headers=admin_a)

        # 1. Reject without failure edge -> run failed with "task rejected, no failure branch"
        tr1 = await client.post(f"/workflows/{wf['id']}/test-run", headers=admin_a, json={"payload": {}})
        run1_id = UUID(tr1.json()["id"])
        t1_id = (await client.get("/tasks/mine?status=pending", headers=m1_h)).json()[0]["id"]
        assert (await client.post(f"/tasks/{t1_id}/reject", headers=m1_h, json={"reason": "no"})).status_code == 200
        async with tenant_session(tid_a) as s:
            r1 = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run1_id))).scalar_one()
            assert r1.status == "failed"
            assert "task rejected, no failure branch" in (r1.error or "")

        # 2. Crash after resume_run commit -> recovery finishes the run
        tr3 = await client.post(f"/workflows/{wf['id']}/test-run", headers=admin_a, json={"payload": {}})
        run3_id = UUID(tr3.json()["id"])
        t3_id = (await client.get("/tasks/mine?status=pending", headers=m1_h)).json()[0]["id"]
        async with tenant_session(tid_a) as s:
            r3 = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run3_id))).scalar_one()
            t3 = (await s.execute(select(Task).where(Task.id == UUID(t3_id)))).scalar_one()
            t3.status = "completed"
            should_sched = await resume_run(s, r3, t3, "success", {"status": "completed"})
            assert should_sched is True
        # Simulate crash before start_async ran -> recovery picks it up
        tasks = await recover_incomplete_runs()
        await asyncio.gather(*tasks)
        r3_done = await _wait_for_run_terminal(tid_a, run3_id)
        assert r3_done.status == "success"

        # 3. Deactivate user -> task becomes reassign_needed -> admin reassigns -> m2 completes -> run finishes
        tr2 = await client.post(f"/workflows/{wf['id']}/test-run", headers=admin_a, json={"payload": {}})
        run2_id = UUID(tr2.json()["id"])
        assert (await client.post(f"/users/{m1_id}/deactivate", headers=admin_a)).status_code == 200
        # Deactivated user gets 403
        assert (await client.get("/tasks/mine", headers=m1_h)).status_code == 403

        reassign_tasks = (await client.get("/tasks?status=reassign_needed", headers=admin_a)).json()
        assert len(reassign_tasks) == 1
        t2_id = reassign_tasks[0]["id"]

        admin_notifs = (await client.get("/notifications", headers=admin_a)).json()
        assert any(n["task_id"] == t2_id for n in admin_notifs)

        assert (await client.post(f"/tasks/{t2_id}/reassign", headers=admin_a, json={"user_id": str(m2_id)})).status_code == 200
        assert (await client.post(f"/tasks/{t2_id}/complete", headers=m2_h, json={"form_data": {}})).status_code == 200
        r2 = await _wait_for_run_terminal(tid_a, run2_id)
        assert r2.status == "success"

        # 4. RLS: Tenant B cannot see Tenant A's tasks or notifications; wf_app cannot DELETE
        assert (await client.get("/tasks", headers=admin_b)).json() == []
        async with tenant_session(tid_b) as s:
            assert (await s.execute(select(Task))).scalars().all() == []
            assert (await s.execute(select(Notification))).scalars().all() == []

        with pytest.raises(DBAPIError):
            async with tenant_session(tid_a) as s:
                await s.execute(text("DELETE FROM tasks"))
    finally:
        await client.delete(f"/platform/tenants/{tid_a}", headers=platform_headers)
        await client.delete(f"/platform/tenants/{tid_b}", headers=platform_headers)
