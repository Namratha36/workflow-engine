from collections.abc import AsyncGenerator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.db.session import app_engine
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def dispose_app_engine() -> AsyncGenerator[None, None]:
    """Dispose pooled asyncpg connections before pytest-asyncio closes the loop."""
    yield
    await app_engine.dispose()


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client bound to the FastAPI app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def rls_probe_table() -> AsyncGenerator[None, None]:
    """Ensure `_rls_probe` exists for RLS tests even after migration 0002 drops it."""
    owner_engine = create_async_engine(settings.migration_database_url, future=True)
    created_by_fixture = False

    async with owner_engine.begin() as conn:
        exists = await conn.scalar(
            text("SELECT to_regclass('public._rls_probe') IS NOT NULL")
        )
        if not exists:
            created_by_fixture = True
            await conn.execute(
                text(
                    """
                    CREATE TABLE _rls_probe (
                        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                        tenant_id UUID NOT NULL,
                        note TEXT NOT NULL
                    );
                    """
                )
            )
            await conn.execute(text("ALTER TABLE _rls_probe ENABLE ROW LEVEL SECURITY;"))
            await conn.execute(text("ALTER TABLE _rls_probe FORCE ROW LEVEL SECURITY;"))
            await conn.execute(
                text(
                    """
                    CREATE POLICY _rls_probe_tenant_isolation ON _rls_probe
                        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
                    """
                )
            )
            await conn.execute(
                text("GRANT SELECT, INSERT, UPDATE, DELETE ON _rls_probe TO wf_app;")
            )

    try:
        yield
    finally:
        if created_by_fixture:
            async with owner_engine.begin() as conn:
                await conn.execute(text("DROP TABLE IF EXISTS _rls_probe;"))
        await owner_engine.dispose()
