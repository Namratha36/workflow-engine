import asyncio
from sqlalchemy import text

from app.db.session import AsyncSessionLocal
from app.engine.service import start_async


async def recover_incomplete_runs() -> list[asyncio.Task[None]]:
    """Resume any runs left in status='running' across active tenants."""
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(text("SELECT * FROM list_incomplete_runs()"))).fetchall()

    tasks: list[asyncio.Task[None]] = []
    for row in rows:
        tasks.append(start_async(row.run_id, row.tenant_id))
    return tasks
