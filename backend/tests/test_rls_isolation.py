from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import tenant_session


async def _create_tenant(
    client: AsyncClient, platform_headers: dict[str, str], slug: str
) -> tuple[UUID, UUID]:
    resp = await client.post(
        "/platform/tenants",
        headers=platform_headers,
        json={
            "name": f"Tenant {slug}",
            "slug": slug,
            "timezone": "UTC",
            "admin_email": f"admin@{slug}.test",
            "admin_name": "Admin User",
            "admin_password": "Password123!",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return UUID(data["tenant_id"]), UUID(data["admin_user_id"])


@pytest.mark.asyncio
async def test_cross_tenant_user_read_blocked(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug_a = f"rls-a-{uuid4().hex[:8]}"
    slug_b = f"rls-b-{uuid4().hex[:8]}"
    tid_a, _ = await _create_tenant(client, platform_headers, slug_a)
    tid_b, _ = await _create_tenant(client, platform_headers, slug_b)

    try:
        async with tenant_session(tid_a) as session:
            rows = (await session.execute(text("SELECT tenant_id, email FROM users"))).fetchall()
            assert len(rows) == 1
            assert rows[0].tenant_id == tid_a

        async with tenant_session(tid_b) as session:
            rows = (await session.execute(text("SELECT tenant_id, email FROM users"))).fetchall()
            assert len(rows) == 1
            assert rows[0].tenant_id == tid_b
    finally:
        await client.delete(f"/platform/tenants/{tid_a}", headers=platform_headers)
        await client.delete(f"/platform/tenants/{tid_b}", headers=platform_headers)


@pytest.mark.asyncio
async def test_no_tenant_session_returns_zero_rows(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug = f"rls-none-{uuid4().hex[:8]}"
    tid, _ = await _create_tenant(client, platform_headers, slug)
    try:
        async with tenant_session(None) as session:
            tenants = (await session.execute(text("SELECT id FROM tenants"))).fetchall()
            users = (await session.execute(text("SELECT id FROM users"))).fetchall()
            audits = (await session.execute(text("SELECT id FROM audit_logs"))).fetchall()
            assert tenants == []
            assert users == []
            assert audits == []
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)


@pytest.mark.asyncio
async def test_wrong_tenant_id_insert_rejected(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug_a = f"rls-ins-a-{uuid4().hex[:8]}"
    slug_b = f"rls-ins-b-{uuid4().hex[:8]}"
    tid_a, _ = await _create_tenant(client, platform_headers, slug_a)
    tid_b, _ = await _create_tenant(client, platform_headers, slug_b)

    try:
        with pytest.raises(DBAPIError):
            async with tenant_session(tid_a) as session:
                await session.execute(
                    text(
                        """
                        INSERT INTO users (tenant_id, email, name, role, password_hash)
                        VALUES (:tid, 'intruder@test.local', 'Intruder', 'member', 'hash')
                        """
                    ),
                    {"tid": str(tid_b)},
                )
    finally:
        await client.delete(f"/platform/tenants/{tid_a}", headers=platform_headers)
        await client.delete(f"/platform/tenants/{tid_b}", headers=platform_headers)


@pytest.mark.asyncio
async def test_audit_logs_cannot_be_updated_or_deleted_by_wf_app(
    client: AsyncClient, platform_headers: dict[str, str]
) -> None:
    slug = f"rls-aud-{uuid4().hex[:8]}"
    tid, _ = await _create_tenant(client, platform_headers, slug)
    try:
        with pytest.raises(DBAPIError):
            async with tenant_session(tid) as session:
                await session.execute(
                    text("UPDATE audit_logs SET action = 'tampered'")
                )

        with pytest.raises(DBAPIError):
            async with tenant_session(tid) as session:
                await session.execute(text("DELETE FROM audit_logs"))
    finally:
        await client.delete(f"/platform/tenants/{tid}", headers=platform_headers)
