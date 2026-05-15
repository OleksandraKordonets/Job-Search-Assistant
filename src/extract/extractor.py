import logging
import os
import re
from typing import Any

from openai import OpenAI
from pydantic import ValidationError

from .schemas import JobPostingData, SalaryRange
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


def _parse_salary_range(value: Any) -> SalaryRange | None:
    if value is None:
        return None
    if isinstance(value, SalaryRange):
        return value
    if isinstance(value, dict):
        try:
            return SalaryRange.model_validate(value)
        except ValidationError:
            return None

    if not isinstance(value, str):
        return None

    text = value.strip()
    if not text:
        return None

    currency = None
    upper = text.upper()
    if "CA$" in upper or "CAD" in upper:
        currency = "CAD"
    elif "US$" in upper or "USD" in upper or "$" in text:
        currency = "USD"

    period = None
    if "PER YEAR" in upper or "ANNUAL" in upper or "YEARLY" in upper:
        period = "yearly"
    elif "PER HOUR" in upper or "HOURLY" in upper:
        period = "hourly"
    elif "PER MONTH" in upper or "MONTHLY" in upper:
        period = "monthly"

    match = re.search(
        r"(?P<min>\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*[-–]\s*(?P<max>\d{1,3}(?:,\d{3})*(?:\.\d+)?)",
        text,
    )
    if not match:
        return None

    min_raw = match.group("min").replace(",", "")
    max_raw = match.group("max").replace(",", "")
    try:
        min_salary = float(min_raw)
        max_salary = float(max_raw)
    except ValueError:
        return None

    return SalaryRange(
        min_salary=min_salary,
        max_salary=max_salary,
        currency=currency,
        period=period,
    )


def _coerce_job_data(data: dict[str, Any]) -> dict[str, Any]:
    data = dict(data)
    data["job_title"] = _coerce_str(data.get("job_title"))
    data["company_name"] = _coerce_str(data.get("company_name"))
    data["location"] = _coerce_str(data.get("location"))
    data["remote_status"] = _coerce_str(data.get("remote_status"))
    data["experience_years"] = _coerce_str(data.get("experience_years"))
    data["seniority"] = _coerce_str(data.get("seniority"))
    data["education_requirements"] = _coerce_str(data.get("education_requirements"))

    data["required_skills"] = _coerce_list(data.get("required_skills"))
    data["preferred_skills"] = _coerce_list(data.get("preferred_skills"))
    data["responsibilities"] = _coerce_list(data.get("responsibilities"))

    salary_range = data.get("salary_range")
    if salary_range is not None:
        data["salary_range"] = _parse_salary_range(salary_range)
    else:
        data["salary_range"] = None

    return data


def extract_job_data(pdf_text: str, source_file: str) -> JobPostingData:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY is missing. Returning empty extraction for %s.", source_file)
        return JobPostingData(source_file=source_file)

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    )

    model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.4-mini")

    prompt = f"""
Extract structured information from this job posting.

Rules:
- Do not guess missing information.
- If something is not listed, return null or an empty list.
- Only use information explicitly supported by the posting text.
- Normalize skill names when possible.

Return valid JSON with these fields:
job_title
company_name
location
remote_status
required_skills
preferred_skills
experience_years
seniority
education_requirements
salary_range
responsibilities

Job posting text:
{pdf_text[:15000]}
"""

    try:
        return request_validated_json(
            client=client,
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You extract structured job-posting data accurately and never hallucinate missing values.",
                },
                {"role": "user", "content": prompt},
            ],
            response_model=JobPostingData,
            extra_headers={
                "HTTP-Referer": "https://openrouter.ai",
                "X-Title": "assignment-02-phase1",
            },
            temperature=0,
            max_retries=2,
            extra_fields={"source_file": source_file},
            preprocess_fn=_coerce_job_data,
        )
    except (ValidationError, RuntimeError, ValueError) as exc:
        logger.warning("Job extraction failed for %s: %s", source_file, exc)
        return JobPostingData(source_file=source_file)
