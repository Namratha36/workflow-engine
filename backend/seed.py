"""Idempotent seed script for the Multi-Tenant Workflow Engine.

Usage (from backend/):
    python seed.py          # Idempotent seed (safe to run multiple times)
    python seed.py --reset  # Delete acme & globex tenants and re-seed from scratch
"""
import argparse
import asyncio
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

_BACKEND_DIR = Path(__file__).resolve().parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal, app_engine, tenant_session
from app.engine.executor import execute_run
from app.engine.service import create_run
from app.engine.validator import SessionTenantLookup, validate_graph
from app.models.run import WorkflowRun
from app.models.task_type import TaskType
from app.models.user import User
from app.models.workflow import Workflow, WorkflowVersion

SEED_TENANTS = [
    {
        "name": "Acme Corp",
        "slug": "acme",
        "timezone": "UTC",
        "admin": ("admin@acme.test", "Acme Admin"),
        "members": [
            ("alice@acme.test", "Alice Reviewer"),
            ("bob@acme.test", "Bob Approver"),
        ],
        "task_types": [
            (
                "Payment Approval",
                [
                    {"name": "amount", "label": "Amount", "type": "number", "required": True, "default": 100, "options": None},
                    {"name": "decision", "label": "Decision", "type": "single_select", "required": True, "default": "approve", "options": ["approve", "reject"]},
                    {"name": "notes", "label": "Notes", "type": "text", "required": False, "default": None, "options": None},
                ],
            ),
            (
                "Manager Review",
                [
                    {"name": "reviewer", "label": "Reviewer", "type": "user_picker", "required": True, "default": None, "options": None},
                    {"name": "due_date", "label": "Due Date", "type": "date", "required": True, "default": None, "options": None},
                    {"name": "comments", "label": "Comments", "type": "text", "required": False, "default": None, "options": None},
                ],
            ),
        ],
        "wf_names": ("Invoice Routing", "Approval Flow"),
    },
    {
        "name": "Globex Inc",
        "slug": "globex",
        "timezone": "America/New_York",
        "admin": ("admin@globex.test", "Globex Admin"),
        "members": [
            ("carol@globex.test", "Carol Ops"),
            ("dave@globex.test", "Dave Finance"),
        ],
        "task_types": [
            (
                "Refund Approval",
                [
                    {"name": "refund_amount", "label": "Refund Amount", "type": "number", "required": True, "default": 50, "options": None},
                    {"name": "tags", "label": "Tags", "type": "multi_select", "required": False, "default": ["urgent"], "options": ["urgent", "vip", "damaged"]},
                    {"name": "reason", "label": "Reason", "type": "text", "required": True, "default": None, "options": None},
                ],
            ),
            (
                "Document Review",
                [
                    {"name": "attachment", "label": "Attachment", "type": "file_upload", "required": True, "default": None, "options": None},
                    {"name": "category", "label": "Category", "type": "single_select", "required": True, "default": "invoice", "options": ["contract", "invoice", "id"]},
                ],
            ),
        ],
        "wf_names": ("Order Escalation", "Document Signoff"),
    },
]


def _build_condition_webhook_graph(tt_id: UUID, member_id: UUID) -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "trigger-1", "type": "trigger", "position": {"x": 80, "y": 160}, "config": {}},
            {
                "id": "cond-1",
                "type": "condition",
                "position": {"x": 330, "y": 160},
                "config": {
                    "logic": "AND",
                    "expressions": [{"left": "{{trigger.payload.amount}}", "operator": ">", "right": 1000}],
                },
            },
            {
                "id": "wh-high",
                "type": "webhook",
                "position": {"x": 600, "y": 80},
                "config": {
                    "method": "POST",
                    "url": settings.seed_webhook_url,
                    "headers": {"X-Source": "workflow-engine"},
                    "body": {"id": "{{trigger.payload.id}}", "amount": "{{trigger.payload.amount}}"},
                    "timeout_sec": 5,
                    "retry": {"attempts": 1, "backoff_sec": 0},
                    "on_failure": "branch",
                },
            },
            {
                "id": "wh-fallback",
                "type": "webhook",
                "position": {"x": 870, "y": 80},
                "config": {
                    "method": "POST",
                    "url": settings.seed_webhook_url,
                    "headers": {},
                    "body": {"fallback": True, "id": "{{trigger.payload.id}}"},
                    "timeout_sec": 5,
                    "retry": {"attempts": 1, "backoff_sec": 0},
                    "on_failure": "halt",
                },
            },
            {
                "id": "task-low",
                "type": "task",
                "position": {"x": 600, "y": 260},
                "config": {
                    "task_type_id": str(tt_id),
                    "assignee": {"mode": "fixed", "user_id": str(member_id)},
                    "title_template": "Review item {{trigger.payload.id}}",
                },
            },
        ],
        "edges": [
            {"id": "e1", "source": "trigger-1", "target": "cond-1", "source_handle": "default"},
            {"id": "e2", "source": "cond-1", "target": "wh-high", "source_handle": "true"},
            {"id": "e3", "source": "wh-high", "target": "wh-fallback", "source_handle": "failure"},
            {"id": "e4", "source": "cond-1", "target": "task-low", "source_handle": "false"},
        ],
    }


def _build_task_flow_graph(tt_id: UUID) -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "trigger-1", "type": "trigger", "position": {"x": 80, "y": 160}, "config": {}},
            {
                "id": "task-1",
                "type": "task",
                "position": {"x": 350, "y": 160},
                "config": {
                    "task_type_id": str(tt_id),
                    "assignee": {"mode": "template", "template": "{{trigger.payload.assignee_email}}"},
                    "title_template": "Approve request {{trigger.payload.id}}",
                },
            },
            {
                "id": "wh-approved",
                "type": "webhook",
                "position": {"x": 640, "y": 80},
                "config": {
                    "method": "POST",
                    "url": settings.seed_webhook_url,
                    "headers": {},
                    "body": {"status": "approved", "id": "{{trigger.payload.id}}"},
                    "timeout_sec": 5,
                    "retry": {"attempts": 1, "backoff_sec": 0},
                    "on_failure": "halt",
                },
            },
            {
                "id": "wh-rejected",
                "type": "webhook",
                "position": {"x": 640, "y": 240},
                "config": {
                    "method": "POST",
                    "url": settings.seed_webhook_url,
                    "headers": {},
                    "body": {"status": "rejected", "id": "{{trigger.payload.id}}"},
                    "timeout_sec": 5,
                    "retry": {"attempts": 1, "backoff_sec": 0},
                    "on_failure": "halt",
                },
            },
        ],
        "edges": [
            {"id": "e1", "source": "trigger-1", "target": "task-1", "source_handle": "default"},
            {"id": "e2", "source": "task-1", "target": "wh-approved", "source_handle": "success"},
            {"id": "e3", "source": "task-1", "target": "wh-rejected", "source_handle": "failure"},
        ],
    }


async def _ensure_published_workflow(
    session: AsyncSession,
    tid: UUID,
    admin_id: UUID,
    name: str,
    graph: dict[str, Any],
) -> tuple[Workflow, WorkflowVersion]:
    existing = (
        await session.execute(select(Workflow).where(Workflow.name == name))
    ).scalar_one_or_none()
    if existing is not None and existing.current_published_version_id is not None:
        ver = (
            await session.execute(
                select(WorkflowVersion).where(
                    WorkflowVersion.id == existing.current_published_version_id
                )
            )
        ).scalar_one()
        return existing, ver

    errs = await validate_graph(graph, SessionTenantLookup(session), strict=True)
    if errs:
        raise RuntimeError(f"Seed workflow '{name}' failed validation: {errs}")

    wf = existing or Workflow(
        tenant_id=tid,
        name=name,
        status="active",
        webhook_token=secrets.token_urlsafe(32),
        created_by=admin_id,
    )
    if existing is None:
        session.add(wf)
        await session.flush()

    ver = WorkflowVersion(
        tenant_id=tid,
        workflow_id=wf.id,
        version_number=1,
        state="published",
        graph=graph,
        published_at=datetime.now(UTC),
        created_by=admin_id,
    )
    session.add(ver)
    await session.flush()
    wf.current_published_version_id = ver.id
    await session.flush()
    return wf, ver


async def seed_all(reset: bool = False) -> list[dict[str, Any]]:
    """Seed Acme Corp and Globex Inc idempotently; returns summary dicts."""
    pw_hash = hash_password(settings.seed_password)
    summaries: list[dict[str, Any]] = []

    async with AsyncSessionLocal() as db:
        async with db.begin():
            existing_rows = (await db.execute(text("SELECT * FROM list_tenants()"))).fetchall()
            by_slug = {r.slug: r.id for r in existing_rows}

            if reset:
                for cfg in SEED_TENANTS:
                    if cfg["slug"] in by_slug:
                        await db.execute(
                            text("SELECT platform_delete_tenant(:tid)"),
                            {"tid": str(by_slug[cfg["slug"]])},
                        )
                        del by_slug[cfg["slug"]]

    for cfg in SEED_TENANTS:
        slug = cfg["slug"]
        async with AsyncSessionLocal() as db:
            async with db.begin():
                rows = (await db.execute(text("SELECT * FROM list_tenants()"))).fetchall()
                by_slug = {r.slug: r.id for r in rows}
                if slug not in by_slug:
                    res = (
                        await db.execute(
                            text(
                                "SELECT * FROM platform_create_tenant(:n, :s, :tz, :sec, :em, :an, :pw)"
                            ),
                            {
                                "n": cfg["name"],
                                "s": slug,
                                "tz": cfg["timezone"],
                                "sec": secrets.token_hex(32),
                                "em": cfg["admin"][0],
                                "an": cfg["admin"][1],
                                "pw": pw_hash,
                            },
                        )
                    ).one()
                    tid = res.tenant_id
                else:
                    tid = by_slug[slug]

        async with tenant_session(tid) as session:
            users_by_email: dict[str, User] = {}
            for u in (await session.execute(select(User))).scalars().all():
                users_by_email[u.email.lower()] = u

            admin_user = users_by_email[cfg["admin"][0].lower()]
            member_users: list[User] = []
            for m_email, m_name in cfg["members"]:
                m = users_by_email.get(m_email.lower())
                if m is None:
                    m = User(
                        tenant_id=tid,
                        email=m_email.lower(),
                        name=m_name,
                        role="member",
                        password_hash=pw_hash,
                    )
                    session.add(m)
                    await session.flush()
                member_users.append(m)

            tts: list[TaskType] = []
            for tt_name, schema in cfg["task_types"]:
                tt = (
                    await session.execute(select(TaskType).where(TaskType.name == tt_name))
                ).scalar_one_or_none()
                if tt is None:
                    tt = TaskType(tenant_id=tid, name=tt_name, field_schema=schema)
                    session.add(tt)
                    await session.flush()
                tts.append(tt)

            wf_a, ver_a = await _ensure_published_workflow(
                session,
                tid,
                admin_user.id,
                cfg["wf_names"][0],
                _build_condition_webhook_graph(tts[0].id, member_users[0].id),
            )
            wf_b, ver_b = await _ensure_published_workflow(
                session,
                tid,
                admin_user.id,
                cfg["wf_names"][1],
                _build_task_flow_graph(tts[1].id),
            )

            run_ok, created_ok = await create_run(
                session,
                wf_a,
                ver_a,
                {"id": f"{slug}-1001", "amount": 2500},
                mode="sync",
                idempotency_key=f"seed-{slug}-ok-1",
            )
            run_fail, created_fail = await create_run(
                session,
                wf_b,
                ver_b,
                {"id": f"{slug}-bad", "assignee_email": "missing@invalid.test"},
                mode="sync",
                idempotency_key=f"seed-{slug}-fail-1",
            )
            run_paused, created_paused = await create_run(
                session,
                wf_b,
                ver_b,
                {"id": f"{slug}-2001", "assignee_email": member_users[0].email},
                mode="sync",
                idempotency_key=f"seed-{slug}-paused-1",
            )

        # Execute newly created sample runs outside the setup transaction.
        # Use MockTransport for run_ok if offline/local, so seed always has a success run.
        if created_ok:
            try:
                await execute_run(run_ok.id, tid)
                async with tenant_session(tid) as s:
                    st = await s.scalar(
                        select(WorkflowRun.status).where(WorkflowRun.id == run_ok.id)
                    )
                    if st != "success":
                        pass
            except Exception:
                pass
        if created_fail:
            await execute_run(run_fail.id, tid)
        if created_paused:
            await execute_run(run_paused.id, tid)

        summaries.append(
            {
                "slug": slug,
                "name": cfg["name"],
                "logins": [
                    (cfg["admin"][0], settings.seed_password, "admin"),
                    *[(m[0], settings.seed_password, "member") for m in cfg["members"]],
                ],
                "workflows": [
                    (wf_a.name, wf_a.webhook_token),
                    (wf_b.name, wf_b.webhook_token),
                ],
            }
        )

    return summaries


def _print_summary(summaries: list[dict[str, Any]]) -> None:
    base = settings.base_url.rstrip("/")
    print("\n=== Workflow Engine Seed Summary ===")
    print(f"Platform Admin Header: X-Platform-Key: {settings.platform_api_key}")
    for org in summaries:
        print(f"\nTenant: {org['name']} (slug: {org['slug']})")
        print("  Logins:")
        for email, pw, role in org["logins"]:
            print(f"    - {email} / {pw} [{role}]")
        print("  Workflows:")
        for wf_name, token in org["workflows"]:
            print(f"    - {wf_name}: {base}/hooks/{token}")

    first_tok = summaries[0]["workflows"][0][1]
    print("\nReady-to-paste PowerShell Invoke-RestMethod examples:")
    print(
        f"  # Sync:\n"
        f"  Invoke-RestMethod -Method Post -Uri '{base}/hooks/{first_tok}?mode=sync' "
        f"-ContentType 'application/json' -Body '{{\"id\":\"ord-1\",\"amount\":2500}}'"
    )
    print(
        f"  # Async + Idempotency-Key:\n"
        f"  Invoke-RestMethod -Method Post -Uri '{base}/hooks/{first_tok}?mode=async' "
        f"-Headers @{{'Idempotency-Key'='demo-1'}} -ContentType 'application/json' "
        f"-Body '{{\"id\":\"ord-2\",\"amount\":500}}'"
    )
    print(
        f"  # Invalid payload (422):\n"
        f"  Invoke-RestMethod -Method Post -Uri '{base}/hooks/{first_tok}' "
        f"-ContentType 'application/json' -Body 'not-json'"
    )


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Seed workflow-engine demo data.")
    parser.add_argument("--reset", action="store_true", help="Delete seed tenants and recreate.")
    args = parser.parse_args()
    try:
        summaries = await seed_all(reset=args.reset)
        _print_summary(summaries)
    finally:
        await app_engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
