from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Tenant(Base):
    """Tenant organization owning isolated workflows, users, and audit logs."""

    __tablename__ = "tenants"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default="active")
    timezone: Mapped[str] = mapped_column(String, nullable=False, server_default="UTC")
    webhook_signing_secret: Mapped[str] = mapped_column(String, nullable=False)
    rate_limit_per_min: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("60")
    )
    require_signature: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
