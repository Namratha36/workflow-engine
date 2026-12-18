from typing import Any

from app.engine.template import resolve_template
from app.schemas.graph import ConditionConfig


class ConditionError(Exception):
    """Raised when a condition expression cannot be evaluated safely."""


def _to_number(val: Any) -> float:
    if isinstance(val, bool) or val is None:
        raise ConditionError(f"Cannot coerce {val!r} to a number")
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        stripped = val.strip()
        if not stripped:
            raise ConditionError("Cannot coerce empty string to a number")
        try:
            return float(stripped)
        except ValueError as exc:
            raise ConditionError(f"Non-numeric value: {val!r}") from exc
    raise ConditionError(f"Cannot coerce {type(val).__name__} to a number")


def _eval_single(operator: str, left: Any, right: Any) -> bool:
    if operator == "is_empty":
        return left in (None, "", [], {})
    if operator == "==":
        return left == right
    if operator == "!=":
        return left != right
    if operator in (">", ">=", "<", "<="):
        l_num = _to_number(left)
        r_num = _to_number(right)
        if operator == ">":
            return l_num > r_num
        if operator == ">=":
            return l_num >= r_num
        if operator == "<":
            return l_num < r_num
        return l_num <= r_num
    if operator == "contains":
        if isinstance(left, str):
            return str(right) in left
        if isinstance(left, (list, tuple, set)):
            return right in left
        raise ConditionError(f"'contains' unsupported for {type(left).__name__}")
    if operator == "starts_with":
        if isinstance(left, str):
            return left.startswith(str(right))
        raise ConditionError(f"'starts_with' unsupported for {type(left).__name__}")
    raise ConditionError(f"Unsupported operator: {operator}")


def evaluate(config: ConditionConfig | dict[str, Any], context: dict[str, Any]) -> bool:
    """Purely evaluate a ConditionConfig against an execution context."""
    parsed = (
        config
        if isinstance(config, ConditionConfig)
        else ConditionConfig.model_validate(config)
    )
    if not parsed.expressions:
        raise ConditionError("Condition node has no expressions")

    results: list[bool] = []
    for expr in parsed.expressions:
        left_val = resolve_template(expr.left, context)
        right_val = (
            resolve_template(expr.right, context)
            if expr.operator != "is_empty"
            else None
        )
        results.append(_eval_single(expr.operator, left_val, right_val))

    return all(results) if parsed.logic == "AND" else any(results)
