"""Smoke test running one real AI turn against the configured LLM provider.

Usage (from backend/):
    .\.venv\Scripts\python.exe scripts/ai_smoke.py
"""
import asyncio
import json
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.ai.service import AiUnavailableError, run_turn
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal, app_engine, tenant_session
from app.models.ai import AiConversation
from app.models.task_type import TaskType


async def main() -> int:
    print(
        f"Provider={settings.llm_provider} Model={settings.llm_model} "
        f"AI_MOCK={settings.ai_mock} Timeout={settings.ai_timeout_sec}s"
    )
    slug = f"smoke-{uuid4().hex[:8]}"
    async with AsyncSessionLocal() as s:
        async with s.begin():
            row = (
                await s.execute(
                    text(
                        "SELECT * FROM platform_create_tenant(:n, :s, 'UTC', 'sec', 'admin@smoke.test', 'Smoke Admin', :pw)"
                    ),
                    {"n": "Smoke Org", "s": slug, "pw": hash_password("SmokePass123!")},
                )
            ).one()
            tid: UUID = row.tenant_id
            uid: UUID = row.admin_user_id

    try:
        async with tenant_session(tid) as session:
            tt = TaskType(tenant_id=tid, name="Approval", field_schema=[])
            session.add(tt)
            await session.flush()

            conv = AiConversation(tenant_id=tid, user_id=uid, title="Smoke Test")
            session.add(conv)
            await session.flush()

            t0 = time.perf_counter()
            result = await run_turn(
                session,
                conv,
                (
                    "Assume defaults. Build a workflow: when trigger.payload.amount > 1000, "
                    "send a POST webhook to https://example.com/high-value; otherwise create an "
                    "Approval task assigned to Smoke Admin with title 'Review {{trigger.payload.id}}'."
                ),
            )
            elapsed = time.perf_counter() - t0
            print(f"Elapsed: {elapsed:.2f}s")
            print(json.dumps(result, indent=2, default=str))
            return 0
    except AiUnavailableError as exc:
        cause = exc.__cause__ or exc
        print(f"AI_UNAVAILABLE ({type(cause).__name__}): {cause}", file=sys.stderr)
        return 1
    finally:
        async with AsyncSessionLocal() as s:
            async with s.begin():
                await s.execute(
                    text("SELECT platform_delete_tenant(:tid)"), {"tid": str(tid)}
                )
        await app_engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
