import logging
import os
import sys

_LOG_CONFIGURED = False


def _resolve_level(verbose: bool) -> int:
    if verbose:
        return logging.DEBUG
    env_level = (os.getenv("LOG_LEVEL") or "").strip().lower()
    if env_level in {"debug", "info", "warning", "error", "critical"}:
        return getattr(logging, env_level.upper())
    return logging.WARNING


def setup_logging(verbose: bool = False, name: str | None = None) -> logging.Logger:
    global _LOG_CONFIGURED
    level = _resolve_level(verbose)
    if not _LOG_CONFIGURED:
        logging.basicConfig(
            level=level,
            stream=sys.stderr,
            format="%(levelname)s:%(name)s:%(message)s",
        )
        _LOG_CONFIGURED = True
    else:
        logging.getLogger().setLevel(level)
    return logging.getLogger(name if name else __name__)


def _get_usage_field(usage: object, name: str):
    if usage is None:
        return None
    if isinstance(usage, dict):
        return usage.get(name)
    return getattr(usage, name, None)


def log_openrouter_usage(logger: logging.Logger, response: object, context: str = "") -> None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return
    prompt_tokens = _get_usage_field(usage, "prompt_tokens")
    completion_tokens = _get_usage_field(usage, "completion_tokens")
    total_tokens = _get_usage_field(usage, "total_tokens")
    cost = (
        _get_usage_field(usage, "total_cost")
        or _get_usage_field(usage, "cost")
        or _get_usage_field(usage, "total_cost_usd")
    )
    suffix = f" ({context})" if context else ""
    logger.debug(
        "OpenRouter usage%s: prompt=%s completion=%s total=%s cost=%s",
        suffix,
        prompt_tokens if prompt_tokens is not None else "n/a",
        completion_tokens if completion_tokens is not None else "n/a",
        total_tokens if total_tokens is not None else "n/a",
        cost if cost is not None else "n/a",
    )
