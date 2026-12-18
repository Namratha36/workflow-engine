import asyncio
import hashlib
import hmac
import json
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from app.core.config import settings
from app.core.rate_limit import rate_limiter
from app.db.session import AsyncSessionLocal, tenant_session
from app.engine.service import create_run, start_async
from app.models.audit_log import AuditLog
from app.models.run import WorkflowRun
from app.models.workflow import Workflow, WorkflowVersion

router = APIRouter(prefix="/hooks", tags=["hooks"])

_MAX_BODY_BYTES = 1_048_576  # 1 MB


def _verify_hmac(secret: str, raw_body: bytes, sig_header: str) -> bool:
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, sig_header)


@router.post("/{webhook_token}")
async def trigger_webhook(
    webhook_token: str,
    request: Request,
    mode: Literal["sync", "async"] = Query(default="async"),
    x_signature: str | None = Header(default=None, alias="X-Signature"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Public webhook trigger endpoint (no JWT)."""
    # 1. Resolve token and immediately release connection back to pool
    async with AsyncSessionLocal() as db:
        lookup = (
            await db.execute(
                text("SELECT * FROM trigger_lookup(:token)"), {"token": webhook_token}
            )
        ).first()
    if lookup is None:
        return JSONResponse(status_code=404, content={"error": "not_found"})

    # 2. Tenant status check
    if lookup.tenant_status != "active":
        return JSONResponse(status_code=403, content={"error": "tenant_suspended"})

    # 3. Per-tenant rate limit
    allowed, retry_after = await rate_limiter.check(
        lookup.tenant_id, lookup.rate_limit_per_min
    )
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"error": "rate_limited"},
            headers={"Retry-After": str(retry_after)},
        )

    # 4. Read raw body (max 1 MB) & verify HMAC signature if required or provided
    raw_body = await request.body()
    if len(raw_body) > _MAX_BODY_BYTES:
        return JSONResponse(status_code=413, content={"error": "payload_too_large"})

    if lookup.require_signature and not x_signature:
        return JSONResponse(status_code=401, content={"error": "signature_required"})
    if x_signature is not None:
        if not _verify_hmac(lookup.webhook_signing_secret, raw_body, x_signature):
            return JSONResponse(status_code=401, content={"error": "invalid_signature"})

    # 5. Parse JSON payload (empty body = {}, must be JSON object)
    if not raw_body.strip():
        payload: dict[str, Any] = {}
    else:
        try:
            parsed = json.loads(raw_body)
        except (ValueError, UnicodeDecodeError):
            return JSONResponse(status_code=422, content={"error": "invalid_payload"})
        if not isinstance(parsed, dict):
            return JSONResponse(status_code=422, content={"error": "invalid_payload"})
        payload = parsed

    # 6. Check workflow is active and published
    if lookup.workflow_status != "active" or lookup.published_version_id is None:
        return JSONResponse(
            status_code=409, content={"error": "workflow_not_published"}
        )

    if idempotency_key is not None and len(idempotency_key) > 255:
        return JSONResponse(status_code=422, content={"error": "invalid_idempotency_key"})

    # 7. Open tenant session, create run idempotently, and audit
    async with tenant_session(lookup.tenant_id) as session:
        wf = (
            await session.execute(
                select(Workflow).where(Workflow.id == lookup.workflow_id)
            )
        ).scalar_one()
        ver = (
            await session.execute(
                select(WorkflowVersion).where(
                    WorkflowVersion.id == lookup.published_version_id
                )
            )
        ).scalar_one()
        run, created = await create_run(
            session=session,
            workflow=wf,
            version=ver,
            payload=payload,
            mode=mode,
            idempotency_key=idempotency_key,
        )
        if not created:
            return JSONResponse(
                status_code=200,
                content={
                    "run_id": str(run.id),
                    "status": run.status,
                    "deduplicated": True,
                    "output": run.output,
                    "error": run.error,
                },
            )

        session.add(
            AuditLog(
                tenant_id=lookup.tenant_id,
                user_id=None,
                action="run.triggered",
                resource_type="workflow_run",
                resource_id=str(run.id),
                details={"workflow_id": str(wf.id), "mode": mode},
            )
        )
        await session.flush()
        run_id = run.id

    status_url = f"/hooks/runs/{run_id}?token={webhook_token}"

    # 8. Execute async or sync with timeout
    task = start_async(run_id, lookup.tenant_id)
    if mode == "async":
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "run_id": str(run_id),
                "status": "pending",
                "status_url": status_url,
            },
        )

    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=settings.sync_timeout_sec)
    except asyncio.TimeoutError:
        pass

    async with tenant_session(lookup.tenant_id) as read_session:
        finished = (
            await read_session.execute(
                select(WorkflowRun).where(WorkflowRun.id == run_id)
            )
        ).scalar_one()
        if finished.status in ("success", "failed"):
            return JSONResponse(
                status_code=200,
                content={
                    "run_id": str(finished.id),
                    "status": finished.status,
                    "output": finished.output,
                    "error": finished.error,
                },
            )
        return JSONResponse(
            status_code=202,
            content={
                "run_id": str(finished.id),
                "status": finished.status,
                "status_url": status_url,
            },
        )


@router.get("/runs/{run_id}")
async def get_public_run_status(
    run_id: UUID,
    token: str = Query(..., min_length=1),
) -> JSONResponse:
    """Public status polling endpoint scoped to the workflow owning `token`."""
    async with AsyncSessionLocal() as db:
        lookup = (
            await db.execute(text("SELECT * FROM trigger_lookup(:token)"), {"token": token})
        ).first()
    if lookup is None:
        return JSONResponse(status_code=404, content={"error": "not_found"})

    async with tenant_session(lookup.tenant_id) as session:
        run = (
            await session.execute(
                select(WorkflowRun).where(
                    WorkflowRun.id == run_id,
                    WorkflowRun.workflow_id == lookup.workflow_id,
                )
            )
        ).scalar_one_or_none()
        if run is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})

        return JSONResponse(
            status_code=200,
            content={
                "run_id": str(run.id),
                "status": run.status,
                "input_payload": run.input_payload,
                "output": run.output,
                "error": run.error,
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            },
        )
