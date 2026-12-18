from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.session import tenant_session


async def _setup_tenant_and_login(
    client: AsyncClient, platform_headers: dict[str, str], slug: str
) -> tuple[UUID, UUID, dict[str, str]]:
    resp = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": f"WF {slug}",
            "slug": slug,
            "admin_email": f"admin@{slug}.test",
            "admin_name": "Admin",
            "admin_password": "StrongPassword123!",
        },
    )
    assert resp.status_code == 201
    tid = UUID(resp.json()["tenant_id"])
    uid = UUID(resp.json()["admin_user_id"])

    login = await client.post(
        "/auth/login",
        json={
            "tenant_slug": slug,
            "email": f"admin@{slug}.test",
            "password": "StrongPassword123!",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    return tid, uid, headers


@pytest.mark.asyncio
async def test_workflow_lifecycle_publish_rollback_duplicate_and_isolation(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug_a = f"wfa-{uuid4().hex[:8]}"
    slug_b = f"wfb-{uuid4().hex[:8]}"
    tid_a, uid_a, headers_a = await _setup_tenant_and_login(client, platform_headers, slug_a)
    tid_b, _, headers_b = await _setup_tenant_and_login(client, platform_headers, slug_b)

    try:
        # Create task type in Tenant A and Tenant B
        tt_a = await client.post(
            "/task-types", headers=headers_a, json={"name": "Approval", "field_schema": []}
        )
        assert tt_a.status_code == 201
        tt_a_id = tt_a.json()["id"]

        tt_b = await client.post(
            "/task-types", headers=headers_b, json={"name": "OtherTask", "field_schema": []}
        )
        assert tt_b.status_code == 201
        tt_b_id = tt_b.json()["id"]

        # Create workflow in Tenant A (starts with draft v1)
        wf_resp = await client.post(
            "/workflows", headers=headers_a, json={"name": "Onboarding"}
        )
        assert wf_resp.status_code == 201
        wf = wf_resp.json()
        wf_id = wf["id"]
        assert len(wf["webhook_token"]) >= 32
        assert wf["draft_version"]["version_number"] == 1

        # Cross-tenant access to Tenant A's workflow returns 404 for Tenant B
        assert (await client.get(f"/workflows/{wf_id}", headers=headers_b)).status_code == 404
        assert (
            await client.patch(
                f"/workflows/{wf_id}", headers=headers_b, json={"name": "Hijack"}
            )
        ).status_code == 404

        # Save draft with unconnected condition branch -> lenient succeeds with warnings, publish blocked (422)
        unconnected_cond_graph = {
            "nodes": [
                {"id": "t-1", "type": "trigger", "position": {"x": 50, "y": 100}, "config": {}},
                {
                    "id": "c-1",
                    "type": "condition",
                    "position": {"x": 200, "y": 100},
                    "config": {
                        "logic": "AND",
                        "expressions": [{"left": "{{trigger.payload.age}}", "operator": ">=", "right": 18}],
                    },
                },
                {
                    "id": "w-1",
                    "type": "webhook",
                    "position": {"x": 350, "y": 100},
                    "config": {"method": "POST", "url": "https://example.com/ok", "on_failure": "halt"},
                },
            ],
            "edges": [
                {"id": "e1", "source": "t-1", "target": "c-1", "source_handle": "default"},
                {"id": "e2", "source": "c-1", "target": "w-1", "source_handle": "true"},
            ],
        }
        save_warn = await client.put(
            f"/workflows/{wf_id}/draft",
            headers=headers_a,
            json={"graph": unconnected_cond_graph},
        )
        assert save_warn.status_code == 200
        assert any(w["code"] == "UNCONNECTED_HANDLE" for w in save_warn.json()["warnings"])

        pub_fail = await client.post(f"/workflows/{wf_id}/publish", headers=headers_a)
        assert pub_fail.status_code == 422

        # Cross-tenant task_type_id rejected by validate/publish
        cross_tt_graph = {
            "nodes": [
                {"id": "t-1", "type": "trigger", "position": {"x": 50, "y": 100}, "config": {}},
                {
                    "id": "task-1",
                    "type": "task",
                    "position": {"x": 200, "y": 100},
                    "config": {
                        "task_type_id": tt_b_id,
                        "assignee": {"mode": "fixed", "user_id": str(uid_a)},
                        "title_template": "Check {{trigger.payload.id}}",
                    },
                },
                {
                    "id": "w-1",
                    "type": "webhook",
                    "position": {"x": 350, "y": 100},
                    "config": {"method": "POST", "url": "https://example.com/done", "on_failure": "halt"},
                },
            ],
            "edges": [
                {"id": "e1", "source": "t-1", "target": "task-1", "source_handle": "default"},
                {"id": "e2", "source": "task-1", "target": "w-1", "source_handle": "success"},
            ],
        }
        val_cross = await client.post(
            f"/workflows/{wf_id}/validate",
            headers=headers_a,
            json={"graph": cross_tt_graph},
        )
        assert val_cross.status_code == 200
        assert val_cross.json()["valid"] is False
        assert any(e["code"] == "TASK_TYPE_NOT_FOUND" for e in val_cross.json()["errors"])

        # Save valid graph with Tenant A's task_type_id and publish v1
        valid_graph_v1 = {
            **cross_tt_graph,
            "nodes": [
                cross_tt_graph["nodes"][0],
                {
                    **cross_tt_graph["nodes"][1],
                    "config": {
                        "task_type_id": tt_a_id,
                        "assignee": {"mode": "fixed", "user_id": str(uid_a)},
                        "title_template": "Check {{trigger.payload.id}}",
                    },
                },
                cross_tt_graph["nodes"][2],
            ],
        }
        assert (
            await client.put(
                f"/workflows/{wf_id}/draft",
                headers=headers_a,
                json={"graph": valid_graph_v1},
            )
        ).status_code == 200

        pub_v1 = await client.post(f"/workflows/{wf_id}/publish", headers=headers_a)
        assert pub_v1.status_code == 200
        v1_id = pub_v1.json()["id"]
        assert pub_v1.json()["state"] == "published"

        # Save a new draft (v2) and publish v2 -> v1 becomes superseded
        valid_graph_v2 = {
            "nodes": [
                {"id": "t-1", "type": "trigger", "position": {"x": 50, "y": 100}, "config": {}},
                {
                    "id": "w-2",
                    "type": "webhook",
                    "position": {"x": 200, "y": 100},
                    "config": {"method": "GET", "url": "https://example.com/v2", "on_failure": "halt"},
                },
            ],
            "edges": [
                {"id": "e1", "source": "t-1", "target": "w-2", "source_handle": "default"},
            ],
        }
        save_v2 = await client.put(
            f"/workflows/{wf_id}/draft", headers=headers_a, json={"graph": valid_graph_v2}
        )
        assert save_v2.status_code == 200
        assert save_v2.json()["version"]["version_number"] == 2

        pub_v2 = await client.post(f"/workflows/{wf_id}/publish", headers=headers_a)
        assert pub_v2.status_code == 200
        assert pub_v2.json()["version_number"] == 2

        # Rollback to v1 -> creates NEW published v3, supersedes v2
        rb = await client.post(
            f"/workflows/{wf_id}/rollback/{v1_id}", headers=headers_a
        )
        assert rb.status_code == 200
        assert rb.json()["version_number"] == 3
        assert rb.json()["state"] == "published"
        assert rb.json()["graph"] == valid_graph_v1

        versions = (
            await client.get(f"/workflows/{wf_id}/versions", headers=headers_a)
        ).json()
        states_by_num = {v["version_number"]: v["state"] for v in versions}
        assert states_by_num == {1: "superseded", 2: "superseded", 3: "published"}

        # Duplicate has a new webhook_token and copies latest graph as draft
        dup = await client.post(f"/workflows/{wf_id}/duplicate", headers=headers_a)
        assert dup.status_code == 201
        assert dup.json()["webhook_token"] != wf["webhook_token"]
        assert dup.json()["draft_version"]["graph"] == valid_graph_v1

        # Only one draft per workflow (partial unique index enforced)
        with pytest.raises(IntegrityError):
            async with tenant_session(tid_a) as session:
                await session.execute(
                    text(
                        """
                        INSERT INTO workflow_versions (tenant_id, workflow_id, version_number, state, graph)
                        VALUES (:tid, :wid, 99, 'draft', '{"nodes":[],"edges":[]}'::jsonb)
                        """
                    ),
                    {"tid": str(tid_a), "wid": dup.json()["id"]},
                )

        # Audit logs recorded for workflow & task_type writes
        audits = (
            await client.get("/audit-logs?limit=50", headers=headers_a)
        ).json()["items"]
        actions = {a["action"] for a in audits}
        assert {
            "task_type.create",
            "workflow.create",
            "workflow.draft.save",
            "workflow.publish",
            "workflow.rollback",
            "workflow.duplicate",
        }.issubset(actions)
    finally:
        await client.delete(f"/platform/tenants/{tid_a}", headers=platform_headers)
        await client.delete(f"/platform/tenants/{tid_b}", headers=platform_headers)
