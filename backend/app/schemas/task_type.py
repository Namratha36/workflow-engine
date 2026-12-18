from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

FieldType = Literal[
    "text",
    "number",
    "date",
    "single_select",
    "multi_select",
    "file_upload",
    "user_picker",
]


def _validate_default_for_type(
    field_type: FieldType, default: Any, options: list[str] | None
) -> None:
    if default is None:
        return
    if field_type in ("text", "file_upload"):
        if not isinstance(default, str):
            raise ValueError(f"Default for {field_type} must be a string")
    elif field_type == "number":
        if isinstance(default, bool) or not isinstance(default, (int, float)):
            raise ValueError("Default for number must be numeric")
    elif field_type == "date":
        if not isinstance(default, str):
            raise ValueError("Default for date must be an ISO date string")
        date.fromisoformat(default)
    elif field_type == "single_select":
        if not isinstance(default, str) or not options or default not in options:
            raise ValueError("Default for single_select must be one of options")
    elif field_type == "multi_select":
        if not isinstance(default, list) or not options or any(
            not isinstance(v, str) or v not in options for v in default
        ):
            raise ValueError("Default for multi_select must be a subset of options")
    elif field_type == "user_picker":
        if not isinstance(default, str):
            raise ValueError("Default for user_picker must be a UUID string")
        UUID(default)


class TaskFieldSchema(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1, max_length=200)
    type: FieldType
    required: bool = False
    default: Any = None
    options: list[str] | None = None

    @model_validator(mode="after")
    def check_options_and_default(self) -> "TaskFieldSchema":
        if self.type in ("single_select", "multi_select"):
            if not self.options or len(self.options) == 0:
                raise ValueError(f"options is required for {self.type}")
            if any(not isinstance(o, str) or not o.strip() for o in self.options):
                raise ValueError("options must contain non-empty strings")
        _validate_default_for_type(self.type, self.default, self.options)
        return self


def _check_unique_field_names(fields: list[TaskFieldSchema]) -> None:
    seen: set[str] = set()
    for f in fields:
        if f.name in seen:
            raise ValueError(f"Duplicate field name '{f.name}'")
        seen.add(f.name)


class TaskTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    field_schema: list[TaskFieldSchema] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_unique_names(self) -> "TaskTypeCreate":
        _check_unique_field_names(self.field_schema)
        return self


class TaskTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    field_schema: list[TaskFieldSchema] | None = None

    @model_validator(mode="after")
    def check_unique_names(self) -> "TaskTypeUpdate":
        if self.field_schema is not None:
            _check_unique_field_names(self.field_schema)
        return self


class TaskTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    field_schema: list[dict[str, Any]]
    created_at: datetime
