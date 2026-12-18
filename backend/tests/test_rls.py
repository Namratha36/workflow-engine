from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import tenant_session


@pytest.mark.asyncio
async def test_app_role_is_not_superuser_or_owner(rls_probe_table: None) -> None:
    async with tenant_session(None) as session:
        row = (
            await session.execute(
                text(
                    """
                    SELECT
                        r.rolsuper,
                        (SELECT t.tableowner FROM pg_tables t WHERE t.tablename = '_rls_probe') = current_user AS is_owner
                    FROM pg_roles r
                    WHERE r.rolname = current_user
                    """
                )
            )
        ).one()
        assert row.rolsuper is False
        assert row.is_owner is False


@pytest.mark.asyncio
async def test_tenant_a_cannot_read_tenant_b_rows(rls_probe_table: None) -> None:
    tenant_a = uuid4()
    tenant_b = uuid4()

    async with tenant_session(tenant_a) as session:
        await session.execute(
            text("INSERT INTO _rls_probe (tenant_id, note) VALUES (:tid, :note)"),
            {"tid": str(tenant_a), "note": "secret-a"},
        )

    async with tenant_session(tenant_b) as session:
        rows = (
            await session.execute(text("SELECT note FROM _rls_probe"))
        ).fetchall()
        assert rows == []

    async with tenant_session(tenant_a) as session:
        rows = (
            await session.execute(text("SELECT note FROM _rls_probe"))
        ).fetchall()
        assert [r.note for r in rows] == ["secret-a"]


@pytest.mark.asyncio
async def test_session_without_tenant_returns_zero_rows(rls_probe_table: None) -> None:
    tenant_a = uuid4()

    async with tenant_session(tenant_a) as session:
        await session.execute(
            text("INSERT INTO _rls_probe (tenant_id, note) VALUES (:tid, :note)"),
            {"tid": str(tenant_a), "note": "isolated-row"},
        )

    async with tenant_session(None) as session:
        rows = (
            await session.execute(text("SELECT id, tenant_id, note FROM _rls_probe"))
        ).fetchall()
        assert rows == []


@pytest.mark.asyncio
async def test_insert_with_wrong_tenant_id_is_rejected(rls_probe_table: None) -> None:
    tenant_a = uuid4()
    tenant_b = uuid4()

    with pytest.raises(DBAPIError):
        async with tenant_session(tenant_a) as session:
            await session.execute(
                text("INSERT INTO _rls_probe (tenant_id, note) VALUES (:tid, :note)"),
                {"tid": str(tenant_b), "note": "cross-tenant-write"},
            )
