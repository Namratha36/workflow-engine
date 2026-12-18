from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import Header
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

# Runtime engine uses the least-privilege wf_app role (never owner/superuser).
app_engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=20,
    max_overflow=30,
    future=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=app_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


@asynccontextmanager
async def tenant_session(tenant_id: UUID | None) -> AsyncGenerator[AsyncSession, None]:
    """Open a transaction-scoped session with optional `app.tenant_id` GUC set."""
    async with AsyncSessionLocal() as session:
        async with session.begin():
            if tenant_id is not None:
                await session.execute(
                    text("SELECT set_config('app.tenant_id', :tid, true)"),
                    {"tid": str(tenant_id)},
                )
            yield session


async def get_tenant_session(
    x_tenant_id: UUID = Header(..., alias="X-Tenant-ID"),
) -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency: opens a transaction and sets `app.tenant_id` locally."""
    async with tenant_session(x_tenant_id) as session:
        yield session


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Non-tenant-scoped session for system health checks only."""
    async with AsyncSessionLocal() as session:
        yield session
