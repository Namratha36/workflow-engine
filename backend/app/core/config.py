from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_ENV),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Workflow Engine"
    app_env: str = "development"
    log_level: str = "INFO"

    database_url: str = (
        "postgresql+asyncpg://wf_app:wf_app_pw@localhost:5432/workflow_engine"
    )
    migration_database_url: str = (
        "postgresql+asyncpg://wf_owner:wf_owner_pw@localhost:5432/workflow_engine"
    )

    jwt_secret: str = "dev-jwt-secret-change-in-prod-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    platform_api_key: str = "dev-platform-api-key"

    allow_private_webhooks: bool = False
    max_steps: int = 100
    sync_timeout_sec: int = 25
    base_url: str = "http://localhost:8000"


settings = Settings()
