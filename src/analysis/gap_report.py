import json
import logging
import os
from openai import OpenAI

from shared.logging_utils import log_openrouter_usage

logger = logging.getLogger(__name__)


def generate_gap_report(resume_data: dict, market_report_md: str) -> str:
    logger.debug(
        "Generating gap report (resume keys=%s, market_report_chars=%s).",
        list(resume_data.keys()),
        len(market_report_md or ""),
    )
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY is missing; cannot generate gap report.")
        return (
            "# Resume Gap Analysis\n\n"
            "OpenRouter API key missing. Add it to `.env` and re-run Phase 2.\n"
        )

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    )

    model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.4-mini")

    prompt = f"""
You are comparing a resume against a job market analysis report.

Produce a Markdown gap analysis report with:
- Strengths (skills and qualifications the resume has that are commonly requested)
- Gaps (skills/qualifications frequently requested but missing or underrepresented)
- Unique value (differentiators not commonly listed)
- Gap triage table with columns: Level, Gap, Specific Action

Triage levels:
- Quick win: wording or framing changes; add missing keywords already present in experience
- Short-term: days to weeks (tutorials, small projects, free certifications)
- Medium-term: weeks to months (new framework, portfolio project, OSS contributions)
- Long-term: significant time or structural change (degree, years of experience)

Be specific and actionable. Base every claim only on the provided data.

Market analysis report:
{market_report_md}

Structured resume data (JSON):
{json.dumps(resume_data, indent=2)}
"""

    try:
        response = client.chat.completions.create(
            model=model,
            extra_headers={
                "HTTP-Referer": "https://openrouter.ai",
                "X-Title": "assignment-02-phase2",
            },
            messages=[
                {"role": "system", "content": "You write accurate, actionable resume gap analysis reports."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
    except Exception as exc:
        logger.warning("OpenRouter call failed for resume gap report: %s", exc)
        return (
            "# Resume Gap Analysis\n\n"
            "OpenRouter call failed. "
            "Re-run Phase 2 when connectivity and API keys are available.\n"
        )

    content = response.choices[0].message.content or ""
    logger.debug("OpenRouter gap report generated (model=%s, chars=%s).", model, len(content))
    log_openrouter_usage(logger, response, context="gap-report")
    return content.strip()
