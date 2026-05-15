import logging
import os
from typing import Any

from openai import OpenAI
from pydantic import ValidationError

from .schemas import ResumeData
from .json_utils import request_validated_json

logger = logging.getLogger(__name__)

def _coerce_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        return "; ".join(str(item) for item in value if item is not None).strip() or None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value.strip() or None
    return str(value)


def _coerce_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    return [str(value).strip()]


def _coerce_list_of_dicts(value: Any) -> list[dict]:
    if value is None:
        return []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _coerce_resume_data(data: dict[str, Any]) -> dict[str, Any]:
    data = dict(data)
    data["hard_skills"] = _coerce_list(data.get("hard_skills"))
    data["soft_skills"] = _coerce_list(data.get("soft_skills"))
    data["work_experience"] = _coerce_list_of_dicts(data.get("work_experience"))
    data["education"] = _coerce_list_of_dicts(data.get("education"))
    data["certifications"] = _coerce_list_of_dicts(data.get("certifications"))
    data["projects"] = _coerce_list_of_dicts(data.get("projects"))
    data["keywords"] = _coerce_list(data.get("keywords"))
    data["summary"] = _coerce_str(data.get("summary"))
    return data


def extract_resume_data(resume_text: str, source_file: str) -> ResumeData:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY is missing. Returning empty extraction for %s.", source_file)
        return ResumeData(source_file=source_file)

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    )

    model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.4-mini")

    prompt = f"""
Extract structured information from this resume.

Rules:
- Do not guess missing information.
- If something is not listed, return null or an empty list.
- Only use information explicitly supported by the resume text.
- Normalize skill names when possible.

Return valid JSON with these fields:
hard_skills
soft_skills
work_experience (list of objects with role, company, start_date, end_date, duration, responsibilities, achievements)
education (list of objects with degree, institution, dates, coursework)
certifications (list of objects with name, issuer, date)
projects (list of objects with name, description, technologies, outcomes)
keywords
summary

Resume text:
{resume_text[:15000]}
"""

    try:
        return request_validated_json(
            client=client,
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You extract structured resume data accurately and never hallucinate missing values.",
                },
                {"role": "user", "content": prompt},
            ],
            response_model=ResumeData,
            extra_headers={
                "HTTP-Referer": "https://openrouter.ai",
                "X-Title": "assignment-02-phase2",
            },
            temperature=0,
            max_retries=2,
            extra_fields={"source_file": source_file},
            preprocess_fn=_coerce_resume_data,
        )
    except (ValidationError, RuntimeError, ValueError) as exc:
        logger.warning("Resume extraction failed for %s: %s", source_file, exc)
        return ResumeData(source_file=source_file)
