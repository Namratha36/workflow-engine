class InvalidTransition(Exception):
    """Raised on an illegal workflow run state transition."""


ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"running"},
    "running": {"paused", "success", "failed"},
    "paused": {"running", "failed"},
    "success": set(),
    "failed": set(),
}


def transition_run_status(current: str, target: str) -> str:
    """Validate and return target status, or raise InvalidTransition."""
    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidTransition(f"Illegal run transition: {current} -> {target}")
    return target
