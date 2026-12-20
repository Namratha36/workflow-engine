from uuid import UUID

import pytest
from sqlalchemy import select, text

from app.db.session import AsyncSessionLocal, tenant_session
from app.engine.validator import SessionTenantLookup, validate_graph
from app.models.task_type import TaskType
from app.models.user import User
from app.models.workflow import Workflow, WorkflowVersion
from seed import seed_all


@pytest.mark.asyncio
async def test_seed_is_idempotent_and_validates_all_node_types() -> None:
    # Run seed twice (--reset first, then idempotent second run)
    await seed_all(reset=True)
    summaries = await seed_all(reset=False)
    assert [s["slug"] for s in summaries] == ["acme", "globex"]

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(text("SELECT * FROM list_tenants()"))).fetchall()
        slug_to_tid = {r.slug: r.id for r in rows}

    try:
        for slug in ("acme", "globex"):
            tid: UUID = slug_to_tid[slug]
            async with tenant_session(tid) as session:
                users = (await session.execute(select(User))).scalars().all()
                tts = (await session.execute(select(TaskType))).scalars().all()
                wfs = (await session.execute(select(Workflow))).scalars().all()

                # No duplicates after running twice
                assert len(users) == 3
                assert len(tts) == 2
                assert len(wfs) == 2

                seen_node_types: set[str] = set()
                for wf in wfs:
                    assert wf.current_published_version_id is not None
                    ver = (
                        await session.execute(
                            select(WorkflowVersion).where(
                                WorkflowVersion.id == wf.current_published_version_id
                            )
                        )
                    ).scalar_one()
                    assert ver.state == "published"
                    errs = await validate_graph(
                        ver.graph, SessionTenantLookup(session), strict=True
                    )
                    assert errs == []
                    for n in ver.graph["nodes"]:
                        seen_node_types.add(n["type"])

                assert {"trigger", "condition", "webhook", "task"}.issubset(
                    seen_node_types
                )
    finally:
        async with AsyncSessionLocal() as db:
            async with db.begin():
                for slug in ("acme", "globex"):
                    await db.execute(
                        text("SELECT platform_delete_tenant(:tid)"),
                        {"tid": str(slug_to_tid[slug])},
                    )
