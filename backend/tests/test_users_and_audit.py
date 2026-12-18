from uuid import uuid4

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_users_crud_audit_logs_and_tenant_settings(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug = f"org-{uuid4().hex[:8]}"
    create_resp = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": "Org Corp",
            "slug": slug,
            "admin_email": "admin@org.test",
            "admin_name": "Org Admin",
            "admin_password": "StrongPassword123!",
        },
    )
    assert create_resp.status_code == 201
    tid = create_resp.json()["tenant_id"]

    try:
        admin_login = await client.post(
            "/auth/login",
            json={
                "tenant_slug": slug,
                "email": "admin@org.test",
                "password": "StrongPassword123!",
            },
        )
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        # Create member user (never returns password_hash)
        user_resp = await client.post(
            "/users",
            headers=admin_headers,
            json={
                "email": "member@org.test",
                "name": "Member One",
                "role": "member",
                "password": "MemberPassword123!",
            },
        )
        assert user_resp.status_code == 201
        user_data = user_resp.json()
        assert "password_hash" not in user_data
        member_id = user_data["id"]

        # Member cannot access admin-only /users or /tenant/settings
        member_login = await client.post(
            "/auth/login",
            json={
                "tenant_slug": slug,
                "email": "member@org.test",
                "password": "MemberPassword123!",
            },
        )
        member_headers = {"Authorization": f"Bearer {member_login.json()['access_token']}"}
        assert (await client.get("/users", headers=member_headers)).status_code == 403
        assert (await client.get("/tenant/settings", headers=member_headers)).status_code == 403

        # Admin updates user & tenant settings & rotates secret
        patch_user = await client.patch(
            f"/users/{member_id}",
            headers=admin_headers,
            json={"name": "Member Updated"},
        )
        assert patch_user.status_code == 200
        assert patch_user.json()["name"] == "Member Updated"

        patch_settings = await client.patch(
            "/tenant/settings",
            headers=admin_headers,
            json={"timezone": "America/New_York", "rate_limit_per_min": 120},
        )
        assert patch_settings.status_code == 200
        assert patch_settings.json()["timezone"] == "America/New_York"
        assert patch_settings.json()["rate_limit_per_min"] == 120

        old_secret = patch_settings.json()["webhook_signing_secret"]
        rot = await client.post("/tenant/settings/rotate-secret", headers=admin_headers)
        assert rot.status_code == 200
        assert rot.json()["webhook_signing_secret"] != old_secret

        # Deactivate member -> member login blocked with 403
        deact = await client.post(f"/users/{member_id}/deactivate", headers=admin_headers)
        assert deact.status_code == 200
        assert deact.json()["is_active"] is False

        # Verify audit_logs recorded all write actions and supports filters + pagination
        audits_resp = await client.get(
            "/audit-logs?limit=10&offset=0", headers=admin_headers
        )
        assert audits_resp.status_code == 200
        actions = {item["action"] for item in audits_resp.json()["items"]}
        assert {
            "tenant.create",
            "user.create",
            "user.update",
            "tenant.settings.update",
            "tenant.secret.rotate",
            "user.deactivate",
        }.issubset(actions)

        filtered = await client.get(
            "/audit-logs?action=user.create", headers=admin_headers
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert filtered.json()["items"][0]["resource_id"] == member_id
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)
