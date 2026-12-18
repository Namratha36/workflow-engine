from fastapi import FastAPI

from app.api.audit_logs import router as audit_logs_router
from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.platform import router as platform_router
from app.api.tenant import router as tenant_router
from app.api.users import router as users_router
from app.core.config import settings

app = FastAPI(title=settings.app_name)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(platform_router)
app.include_router(tenant_router)
app.include_router(users_router)
app.include_router(audit_logs_router)
