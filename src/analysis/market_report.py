import json
import logging
import os
from openai import OpenAI

from shared.logging_utils import log_openrouter_usage

logger = logging.getLogger(__name__)


def generate_market_report(all_jobs: list[dict]) -> str:
    logger.debug("Generating market report from %s job record(s).", len(all_jobs))
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY is missing; cannot generate market report.")
        return (
            "# Market Analysis\n\n"
            "OpenRouter API key missing. Add it to `.env` and re-run Phase 1.\n"
        )

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    )

    model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.4-mini")

    prompt = f"""
You are analyzing a set of job postings in the same domain.

Using the structured JSON data below, write a Markdown market analysis report.

Include:
- Overview
- Most common required skills and technologies
- Most common preferred skills
- Typical experience levels and seniority
- Education expectations
- Salary observations
- Common responsibilities
- Company-related patterns
- Notable trends and recommendations for a job seeker

Base every claim only on the provided data.

Structured job data:
{json.dumps(all_jobs, indent=2)}
"""

    try:
        response = client.chat.completions.create(
            model=model,
            extra_headers={
                "HTTP-Referer": "https://openrouter.ai",
                "X-Title": "assignment-02-phase1",
            },
            messages=[
                {"role": "system", "content": "You write accurate markdown reports from structured job market data."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
    except Exception as exc:
        logger.warning("OpenRouter call failed for market report: %s", exc)
        return (
            "# Market Analysis\n\n"
            "OpenRouter call failed. "
            "Re-run Phase 1 when connectivity and API keys are available.\n"
        )

    content = response.choices[0].message.content or ""
    logger.debug("OpenRouter market report generated (model=%s, chars=%s).", model, len(content))
    log_openrouter_usage(logger, response, context="market-report")
    return content.strip()
