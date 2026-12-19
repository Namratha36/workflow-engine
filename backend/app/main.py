from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.ai import router as ai_router
from app.api.audit_logs import router as audit_logs_router
from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.hooks import router as hooks_router
from app.api.notifications import router as notifications_router
from app.api.platform import router as platform_router
from app.api.runs import router as runs_router
from app.api.task_types import router as task_types_router
from app.api.tasks import router as tasks_router
from app.api.tenant import router as tenant_router
from app.api.users import router as users_router
from app.api.workflow_versions import router as workflow_versions_router
from app.api.workflows import router as workflows_router
from app.core.config import settings
from app.engine.recovery import recover_incomplete_runs


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await recover_incomplete_runs()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(health_router)
app.include_router(hooks_router)
app.include_router(auth_router)
app.include_router(platform_router)
app.include_router(tenant_router)
app.include_router(users_router)
app.include_router(audit_logs_router)
app.include_router(ai_router)
app.include_router(task_types_router)
app.include_router(tasks_router)
app.include_router(notifications_router)
app.include_router(workflows_router)
app.include_router(workflow_versions_router)
app.include_router(runs_router)
