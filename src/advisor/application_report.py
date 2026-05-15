import json
import logging
import os
from openai import OpenAI

from shared.logging_utils import log_openrouter_usage

logger = logging.getLogger(__name__)


def _format_list(items: list[str], limit: int = 8) -> str:
    if not items:
        return "None noted"
    trimmed = items[:limit]
    suffix = " ..." if len(items) > limit else ""
    return ", ".join(trimmed) + suffix


def _recommendation_line(score: int) -> str:
    if score >= 80:
        return "Strong fit - you should definitely apply and lead with your strongest matches."
    if score >= 50:
        return "Good fit - you meet core requirements; apply and highlight your strengths."
    if score >= 30:
        return "Stretch - still worth applying if the role excites you; position transferable strengths."
    return "Significant gaps - consider this a growth target and apply only if it strongly motivates you."


def _top_factors(scoring_breakdown: dict) -> list[str]:
    factors: list[str] = []
    required = scoring_breakdown.get("required_skills", {})
    responsibilities = scoring_breakdown.get("responsibilities", {})
    seniority = scoring_breakdown.get("seniority", {})
    education = scoring_breakdown.get("education", {})
    domain = scoring_breakdown.get("domain", {})
    guardrails = scoring_breakdown.get("guardrails", {})

    required_total = required.get("total", 0) or 0
    required_ratio = required.get("ratio", 0.0) or 0.0
    if required_total:
        factors.append(
            f"Required skills coverage: {required.get('matched', 0)}/{required_total} matched "
            f"(+{required.get('partial', 0)} partial)"
        )

    resp_total = responsibilities.get("total", 0) or 0
    resp_ratio = responsibilities.get("ratio", 0.0) or 0.0
    if resp_total:
        factors.append(f"Responsibilities alignment: {int(resp_ratio * 100)}% evidence match")

    exp_gap = seniority.get("gap_years")
    seniority_gap = seniority.get("gap")
    if seniority_gap and seniority_gap > 0:
        factors.append("Seniority level appears above current experience")
    if exp_gap and exp_gap > 0:
        factors.append(f"Experience gap vs minimum: ~{exp_gap} year(s)")
    missing_signals = seniority.get("missing_signals") or []
    if missing_signals:
        factors.append("Missing ownership/leadership signals in resume")

    edu_assessment = education.get("assessment")
    if edu_assessment:
        factors.append(f"Education: {edu_assessment}")

    domain_mismatch = domain.get("mismatch")
    if domain_mismatch:
        factors.append("Domain alignment: role appears outside current background")
    else:
        alignment = domain.get("alignment_factor")
        if alignment is not None:
            factors.append(f"Domain alignment factor: {alignment}")

    caps = guardrails.get("caps_applied") or []
    for cap in caps:
        if cap.get("type") == "seniority_cap":
            factors.append("Score capped due to seniority/experience gap")
        if cap.get("type") == "non_tech_cap":
            factors.append("Score capped due to domain mismatch")

    return factors[:3] if factors else []


def _build_fit_assessment_section(scoring_breakdown: dict) -> str:
    score = int(scoring_breakdown.get("overall_score", 0))
    required = scoring_breakdown.get("required_skills", {})
    responsibilities = scoring_breakdown.get("responsibilities", {})
    seniority = scoring_breakdown.get("seniority", {})
    education = scoring_breakdown.get("education", {})
    preferred = scoring_breakdown.get("preferred_skills", {})
    top_factors = _top_factors(scoring_breakdown)

    explanation_bits: list[str] = []
    if required.get("total"):
        explanation_bits.append(
            f"Required skills coverage is {int((required.get('ratio', 0.0) or 0.0) * 100)}% "
            f"({required.get('matched', 0)} matched, {required.get('partial', 0)} partial)."
        )
    if responsibilities.get("total"):
        explanation_bits.append(
            f"Responsibilities alignment is {int((responsibilities.get('ratio', 0.0) or 0.0) * 100)}%."
        )
    if seniority.get("gap") or seniority.get("gap_years"):
        gap_years = seniority.get("gap_years")
        if gap_years:
            explanation_bits.append(f"Experience gap vs minimum is about {gap_years} year(s).")
    if education.get("assessment"):
        explanation_bits.append(education.get("assessment"))

    explanation = " ".join(explanation_bits) or "Score is based on available evidence in the resume and posting."

    lines = [
        "## Fit Assessment",
        f"- Fit score: {score}/100",
        f"- Recommendation: {_recommendation_line(score)}",
        f"- Matched required skills: {_format_list(required.get('matched_items') or [])}",
        f"- Partial required skills (transferable evidence): {_format_list(required.get('partial_items') or [])}",
        f"- Missing required skills: {_format_list(required.get('missing_items') or [])}",
        f"- Matched responsibilities/evidence: {_format_list(responsibilities.get('matched_items') or [])}",
        f"- Partial responsibilities/evidence: {_format_list(responsibilities.get('partial_items') or [])}",
        f"- Missing seniority/ownership signals: {_format_list(seniority.get('missing_signals') or [])}",
        f"- Education assessment: {education.get('assessment') or 'No explicit education requirement found.'}",
        f"- Preferred skills matched: {_format_list(preferred.get('matched_items') or [])}",
        f"- Preferred skills partially matched: {_format_list(preferred.get('partial_items') or [])}",
    ]
    if top_factors:
        lines.append(f"- Top factors: {_format_list(top_factors, limit=3)}")
    lines.append(f"- {explanation}")
    return "\n".join(lines)


def _build_application_report_prompt(
    job_data: dict,
    resume_data: dict,
    market_report_md: str,
    gap_report_md: str | None,
) -> str:
    return f"""
You are an application advisor. Write a Markdown report with these exact headings:

## Resume Adaptation
- Specific, concrete resume edits tailored to this posting.

## Cover Letter Guidance
- Key points to emphasize, how to address gaps, and company-specific angles from research.

## Cover Letter Drafts
- Provide at least 2 complete cover letter variants (not bullet points).
- Use different tone or emphasis for each version so the user can choose.
- Each version should be a real letter (salutation, 2-3 short paragraphs, closing).
- Ground the letter in the fit assessment, resume strengths, and company research provided.
- Address specific requirements from the posting and connect them to the applicant's experience.
- Do not invent skills or experience not explicitly present in the resume structured data.
- Label each variant with a subheading, e.g. "### Version 1" and "### Version 2".

## Interview Prep
- Likely questions, skills to brush up on, company research to do, and talking points.

Rules:
- Base every claim on the provided data. Do not infer or imply skills/tools that are not explicitly present.
- If a skill is not in the resume structured data, treat it as missing.
- Incorporate market-report context where relevant.
- Be specific and actionable.
- If data is missing, say so and provide best-effort guidance without guessing.

Job posting structured data (JSON):
{json.dumps(job_data, indent=2)}

Resume structured data (JSON):
{json.dumps(resume_data, indent=2)}

Market analysis report (Markdown):
{market_report_md}

Resume gap analysis report (Markdown):
{gap_report_md or "Not available."}
"""


def generate_application_report(
    job_data: dict,
    resume_data: dict,
    market_report_md: str,
    gap_report_md: str | None,
    scoring_breakdown: dict,
) -> str:
    logger.debug(
        "Generating application report (job_keys=%s, resume_keys=%s, market_report_chars=%s, gap_report_chars=%s).",
        list(job_data.keys()),
        list(resume_data.keys()),
        len(market_report_md or ""),
        len(gap_report_md or "") if gap_report_md else 0,
    )
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY is missing; cannot generate application report.")
        return (
            "# Application Report\n\n"
            "OpenRouter API key missing. Add it to `.env` and re-run Phase 3.\n"
        )

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    )

    model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.4-mini")

    fit_assessment = _build_fit_assessment_section(scoring_breakdown)
    prompt = _build_application_report_prompt(
        job_data=job_data,
        resume_data=resume_data,
        market_report_md=market_report_md,
        gap_report_md=gap_report_md,
    )

    try:
        response = client.chat.completions.create(
            model=model,
            extra_headers={
                "HTTP-Referer": "https://openrouter.ai",
                "X-Title": "assignment-02-phase3",
            },
            messages=[
                {"role": "system", "content": "You are a precise, encouraging job application advisor."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
    except Exception as exc:
        logger.warning("OpenRouter call failed for application report: %s", exc)
        return (
            "# Application Report\n\n"
            "OpenRouter call failed. "
            "Re-run Phase 3 when connectivity and API keys are available.\n"
        )

    content = response.choices[0].message.content or ""
    logger.debug("OpenRouter application report generated (model=%s, chars=%s).", model, len(content))
    log_openrouter_usage(logger, response, context="application-report")
    sections = content.strip()
    if not sections:
        return f"{fit_assessment}\n\n## Resume Adaptation\n\nNo content generated.\n"
    return f"{fit_assessment}\n\n{sections}"
