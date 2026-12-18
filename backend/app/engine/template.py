import re
from typing import Any

_SINGLE_EXPR_RE = re.compile(r"^\{\{([^{}]+)\}\}$")
_EXPR_RE = re.compile(r"\{\{([^{}]+)\}\}")


class TemplateError(Exception):
    """Raised when a template expression is malformed or references a missing path."""


def _lookup_path(raw_path: str, context: dict[str, Any]) -> Any:
    path = raw_path.strip()
    if not path:
        raise TemplateError("Empty template variable path")

    cur: Any = context
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                raise TemplateError(f"Missing template variable: {path}")
            cur = cur[part]
        elif isinstance(cur, (list, tuple)):
            if not part.isdigit():
                raise TemplateError(f"Missing template variable: {path}")
            idx = int(part)
            if idx < 0 or idx >= len(cur):
                raise TemplateError(f"Missing template variable: {path}")
            cur = cur[idx]
        else:
            raise TemplateError(f"Missing template variable: {path}")
    return cur


def resolve_template(value: Any, context: dict[str, Any]) -> Any:
    """Recursively resolve `{{...}}` placeholders in strings, dicts, and lists."""
    if isinstance(value, dict):
        return {k: resolve_template(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_template(item, context) for item in value]
    if not isinstance(value, str):
        return value

    single = _SINGLE_EXPR_RE.match(value)
    if single:
        return _lookup_path(single.group(1), context)

    def _replace(match: re.Match[str]) -> str:
        resolved = _lookup_path(match.group(1), context)
        return "" if resolved is None else str(resolved)

    rendered = _EXPR_RE.sub(_replace, value)
    if "{{" in rendered or "}}" in rendered:
        raise TemplateError(f"Malformed template syntax in: {value}")
    return rendered
