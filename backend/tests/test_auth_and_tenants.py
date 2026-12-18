from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.db.session import tenant_session


@pytest.mark.asyncio
async def test_login_requires_right_slug_and_password(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug = f"auth-{uuid4().hex[:8]}"
    other_slug = f"other-{uuid4().hex[:8]}"

    create_resp = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": "Auth Corp",
            "slug": slug,
            "admin_email": "alice@auth.test",
            "admin_name": "Alice",
            "admin_password": "StrongPassword123!",
        },
    )
    assert create_resp.status_code == 201
    tid = create_resp.json()["tenant_id"]

    try:
        # Wrong slug fails
        bad_slug = await client.post(
            "/auth/login",
            json={
                "tenant_slug": other_slug,
                "email": "alice@auth.test",
                "password": "StrongPassword123!",
            },
        )
        assert bad_slug.status_code == 401

        # Wrong password fails
        bad_pw = await client.post(
            "/auth/login",
            json={
                "tenant_slug": slug,
                "email": "alice@auth.test",
                "password": "WrongPassword!",
            },
        )
        assert bad_pw.status_code == 401

        # Right slug + password succeeds
        ok = await client.post(
            "/auth/login",
            json={
                "tenant_slug": slug,
                "email": "alice@auth.test",
                "password": "StrongPassword123!",
            },
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["tenant_id"] == tid
        assert body["role"] == "admin"
        assert body["access_token"]
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)


@pytest.mark.asyncio
async def test_suspended_tenant_gets_403_and_reactivation_restores_access(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug = f"susp-{uuid4().hex[:8]}"
    create_resp = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": "Suspend Corp",
            "slug": slug,
            "admin_email": "admin@susp.test",
            "admin_name": "Admin",
            "admin_password": "StrongPassword123!",
        },
    )
    assert create_resp.status_code == 201
    tid = create_resp.json()["tenant_id"]

    try:
        login_resp = await client.post(
            "/auth/login",
            json={
                "tenant_slug": slug,
                "email": "admin@susp.test",
                "password": "StrongPassword123!",
            },
        )
        token = login_resp.json()["access_token"]
        auth_headers = {"Authorization": f"Bearer {token}"}

        # Active tenant can read settings
        ok_resp = await client.get("/tenant/settings", headers=auth_headers)
        assert ok_resp.status_code == 200

        # Suspend tenant -> authed request gets 403
        susp_resp = await client.post(
            f"/platform/tenants/{tid}/suspend", headers=platform_headers
        )
        assert susp_resp.status_code == 200
        blocked_resp = await client.get("/tenant/settings", headers=auth_headers)
        assert blocked_resp.status_code == 403

        # Login while suspended also returns 403
        blocked_login = await client.post(
            "/auth/login",
            json={
                "tenant_slug": slug,
                "email": "admin@susp.test",
                "password": "StrongPassword123!",
            },
        )
        assert blocked_login.status_code == 403

        # Activate tenant -> access restored
        act_resp = await client.post(
            f"/platform/tenants/{tid}/activate", headers=platform_headers
        )
        assert act_resp.status_code == 200
        restored = await client.get("/tenant/settings", headers=auth_headers)
        assert restored.status_code == 200
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)


@pytest.mark.asyncio
async def test_delete_tenant_removes_all_its_data(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug = f"del-{uuid4().hex[:8]}"
    create_resp = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": "Delete Corp",
            "slug": slug,
            "admin_email": "admin@del.test",
            "admin_name": "Admin",
            "admin_password": "StrongPassword123!",
        },
    )
    assert create_resp.status_code == 201
    tid = UUID(create_resp.json()["tenant_id"])

    # Verify tenant, user, and audit_log exist before delete
    async with tenant_session(tid) as session:
        assert await session.scalar(text("SELECT count(*) FROM tenants")) == 1
        assert await session.scalar(text("SELECT count(*) FROM users")) == 1
        assert await session.scalar(text("SELECT count(*) FROM audit_logs")) >= 1

    del_resp = await client.delete(
        f"/platform/tenants/{tid}", headers=platform_headers
    )
    assert del_resp.status_code == 204

    # Verify all tenant data is gone even when setting app.tenant_id to the deleted UUID
    async with tenant_session(tid) as session:
        assert await session.scalar(text("SELECT count(*) FROM tenants")) == 0
        assert await session.scalar(text("SELECT count(*) FROM users")) == 0
        assert await session.scalar(text("SELECT count(*) FROM audit_logs")) == 0

    # Verify it no longer appears in platform list_tenants
    list_resp = await client.get("/platform/tenants", headers=platform_headers)
    assert list_resp.status_code == 200
    assert all(t["id"] != str(tid) for t in list_resp.json())
