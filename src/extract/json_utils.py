import json
import logging
import os
import re
from typing import Any, Callable, TypeVar

from pydantic import BaseModel, ValidationError

from shared.logging_utils import log_openrouter_usage

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger(__name__)
MAX_JSON_RETRIES = int(os.getenv("MAX_JSON_RETRIES", "2"))


def extract_json_from_text(content: str) -> dict[str, Any]:
    cleaned = (content or "").strip()

    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        return json.loads(match.group(0))

    raise ValueError("LLM response did not include valid JSON.")


def _shorten(text: str, limit: int = 800) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


def request_validated_json(
    *,
    client,
    model: str,
    messages: list[dict[str, str]],
    response_model: type[T],
    extra_headers: dict[str, str] | None = None,
    temperature: float = 0.0,
    max_retries: int = 2,
    extra_fields: dict[str, Any] | None = None,
    preprocess_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> T:
    last_error: str | None = None
    base_messages = list(messages)
    retry_limit = max(0, min(max_retries, MAX_JSON_RETRIES))

    for attempt in range(retry_limit + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                extra_headers=extra_headers or {},
                messages=base_messages,
                temperature=temperature,
            )
        except Exception as exc:
            last_error = f"LLM request failed: {exc}"
            logger.warning("LLM request failed on attempt %s/%s: %s", attempt + 1, retry_limit + 1, exc)
            continue

        content = response.choices[0].message.content or ""
        logger.debug("LLM response received (model=%s, chars=%s).", model, len(content))
        log_openrouter_usage(logger, response, context="structured-json")

        try:
            data = extract_json_from_text(content)
        except Exception as exc:
            last_error = f"JSON parse error: {exc}"
            logger.debug("JSON parse error on attempt %s/%s: %s", attempt + 1, retry_limit + 1, exc)
            base_messages = base_messages + [
                {
                    "role": "user",
                    "content": "Your previous response was not valid JSON. Return ONLY valid JSON with the required fields.",
                }
            ]
            continue

        if extra_fields:
            data.update(extra_fields)
        if preprocess_fn:
            data = preprocess_fn(data)

        try:
            return response_model.model_validate(data)
        except ValidationError as exc:
            last_error = f"Schema validation error: {exc}"
            logger.debug("Schema validation error on attempt %s/%s: %s", attempt + 1, retry_limit + 1, exc)
            base_messages = base_messages + [
                {
                    "role": "user",
                    "content": (
                        "Your previous JSON did not match the required schema. "
                        "Fix the JSON and return ONLY valid JSON. "
                        f"Validation error (truncated): {_shorten(str(exc))}"
                    ),
                }
            ]

    raise RuntimeError(
        "LLM output could not be validated after "
        f"{retry_limit + 1} attempts. Last error: {last_error}"
    )
