from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


async def validate_form_data(
    field_schema: list[dict[str, Any]],
    form_data: dict[str, Any],
    session: AsyncSession,
) -> dict[str, str]:
    """Validate task completion form_data against field_schema; returns per-field errors."""
    errors: dict[str, str] = {}

    for field in field_schema:
        name = field["name"]
        ftype = field["type"]
        required = bool(field.get("required", False))
        options = field.get("options") or []
        val = form_data.get(name)

        if val is None or val == "" or val == []:
            if required:
                errors[name] = "This field is required."
            continue

        if ftype in ("text", "file_upload"):
            if not isinstance(val, str) or (ftype == "file_upload" and not val.strip()):
                errors[name] = f"Expected a valid string for {ftype}."
        elif ftype == "number":
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                errors[name] = "Expected a numeric value."
        elif ftype == "date":
            if not isinstance(val, str):
                errors[name] = "Expected an ISO date string (YYYY-MM-DD)."
            else:
                try:
                    date.fromisoformat(val)
                except ValueError:
                    errors[name] = "Invalid ISO date format (expected YYYY-MM-DD)."
        elif ftype == "single_select":
            if not isinstance(val, str) or val not in options:
                errors[name] = f"Value must be one of: {', '.join(options)}."
        elif ftype == "multi_select":
            if not isinstance(val, list) or any(
                not isinstance(item, str) or item not in options for item in val
            ):
                errors[name] = f"Values must be a subset of: {', '.join(options)}."
        elif ftype == "user_picker":
            try:
                uid = UUID(str(val))
            except ValueError:
                errors[name] = "Expected a valid user UUID."
                continue
            active_uid = await session.scalar(
                select(User.id).where(User.id == uid, User.is_active.is_(True))
            )
            if active_uid is None:
                errors[name] = "Selected user does not exist or is inactive in this tenant."

    return errors
