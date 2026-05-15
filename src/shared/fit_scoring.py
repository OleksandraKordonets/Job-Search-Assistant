import re
from datetime import date
from typing import Any


def _normalize(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokenize(text: str) -> list[str]:
    normalized = _normalize(text)
    if not normalized:
        return []
    return [token for token in normalized.split(" ") if token]


def _flatten_resume_text(resume_data: dict) -> str:
    parts: list[str] = []
    for key in ("hard_skills", "soft_skills", "keywords"):
        parts.extend(resume_data.get(key) or [])
    for work in resume_data.get("work_experience") or []:
        parts.extend([work.get("role") or "", work.get("company") or "", work.get("duration") or ""])
        parts.extend(work.get("responsibilities") or [])
        parts.extend(work.get("achievements") or [])
    for edu in resume_data.get("education") or []:
        parts.extend([edu.get("degree") or "", edu.get("institution") or ""])
        parts.extend(edu.get("coursework") or [])
    for cert in resume_data.get("certifications") or []:
        parts.extend([cert.get("name") or "", cert.get("issuer") or ""])
    for proj in resume_data.get("projects") or []:
        parts.extend([proj.get("name") or "", proj.get("description") or ""])
        parts.extend(proj.get("technologies") or [])
        parts.extend(proj.get("outcomes") or [])
    if resume_data.get("summary"):
        parts.append(resume_data["summary"])
    return " ".join(part for part in parts if part).lower()


def _build_resume_terms(resume_data: dict) -> set[str]:
    terms: set[str] = set()
    for key in ("hard_skills", "soft_skills", "keywords"):
        for item in resume_data.get(key) or []:
            normalized = _normalize(str(item))
            if normalized:
                terms.add(normalized)
    for proj in resume_data.get("projects") or []:
        for tech in proj.get("technologies") or []:
            normalized = _normalize(str(tech))
            if normalized:
                terms.add(normalized)
    return terms


def _classify_match(item: str, resume_terms: set[str], resume_text: str) -> str:
    normalized = _normalize(item)
    if not normalized:
        return "missing"
    if normalized in resume_terms or normalized in resume_text:
        return "matched"
    tokens = [t for t in normalized.split(" ") if len(t) > 1]
    if not tokens:
        return "missing"
    overlap = sum(1 for token in tokens if token in resume_text)
    if overlap / len(tokens) >= 0.5:
        return "partial"
    return "missing"


def _score_items(items: list[str], resume_terms: set[str], resume_text: str) -> dict:
    matched: list[str] = []
    partial: list[str] = []
    missing: list[str] = []
    for raw in items:
        item = str(raw).strip()
        if not item:
            continue
        label = _classify_match(item, resume_terms, resume_text)
        if label == "matched":
            matched.append(item)
        elif label == "partial":
            partial.append(item)
        else:
            missing.append(item)
    total = len(matched) + len(partial) + len(missing)
    ratio = 0.0
    if total:
        ratio = (len(matched) + 0.75 * len(partial)) / total
    return {
        "matched": len(matched),
        "partial": len(partial),
        "missing": len(missing),
        "total": total,
        "ratio": ratio,
        "matched_items": matched,
        "partial_items": partial,
        "missing_items": missing,
    }


def _parse_years(text: str | None) -> float | None:
    if not text:
        return None
    lowered = text.lower()
    range_match = re.search(r"(\\d+)\\s*-\\s*(\\d+)", lowered)
    if range_match:
        return float(range_match.group(1))
    plus_match = re.search(r"(\\d+)\\s*\\+?\\s*(?:years|yrs|year|yr)", lowered)
    if plus_match:
        return float(plus_match.group(1))
    number_match = re.search(r"\\b(\\d+)\\b", lowered)
    if number_match:
        return float(number_match.group(1))
    return None


def _estimate_resume_years(resume_data: dict) -> float | None:
    total_years = 0.0
    found = False
    today_year = date.today().year
    for work in resume_data.get("work_experience") or []:
        duration = str(work.get("duration") or "").lower()
        if duration:
            years_match = re.search(r"(\\d+(?:\\.\\d+)?)\\s*(?:years|yrs|year|yr)", duration)
            months_match = re.search(r"(\\d+(?:\\.\\d+)?)\\s*(?:months|mos|month|mo)", duration)
            if years_match:
                total_years += float(years_match.group(1))
                found = True
                continue
            if months_match:
                total_years += float(months_match.group(1)) / 12.0
                found = True
                continue
        start_year = _parse_years(str(work.get("start_date") or ""))
        end_year = _parse_years(str(work.get("end_date") or "")) if work.get("end_date") else None
        if start_year:
            end_year = end_year or float(today_year)
            if end_year >= start_year:
                total_years += max(0.0, end_year - start_year)
                found = True
    if not found:
        return None
    return round(total_years, 1)


def _seniority_min_years(seniority: str | None) -> float | None:
    if not seniority:
        return None
    normalized = _normalize(seniority)
    if any(term in normalized for term in ["intern", "student", "entry", "junior"]):
        return 0.0
    if any(term in normalized for term in ["associate", "mid", "intermediate"]):
        return 2.0
    if "senior" in normalized:
        return 5.0
    if any(term in normalized for term in ["lead", "staff", "principal", "manager", "director", "head"]):
        return 7.0
    return None


def _missing_seniority_signals(job_seniority: str | None, resume_text: str) -> list[str]:
    if not job_seniority:
        return []
    normalized = _normalize(job_seniority)
    if not any(term in normalized for term in ["senior", "lead", "manager", "principal", "staff", "director"]):
        return []
    leadership_signals = [
        "lead",
        "led",
        "mentor",
        "managed",
        "management",
        "ownership",
        "stakeholder",
        "strategy",
        "roadmap",
        "cross functional",
        "architect",
        "architecture",
    ]
    missing: list[str] = []
    for signal in leadership_signals:
        if signal not in resume_text:
            missing.append(signal)
    return missing[:5]


def _education_assessment(requirement: str | None, resume_data: dict) -> dict[str, Any]:
    if not requirement:
        return {
            "score": 0.7,
            "gap": False,
            "requirement_is_preferred": False,
            "assessment": "No explicit education requirement listed.",
        }
    normalized = requirement.lower()
    is_preferred = any(term in normalized for term in ["preferred", "nice to have", "plus", "bonus"])
    required_level = None
    if "phd" in normalized or "doctor" in normalized:
        required_level = "phd"
    elif "master" in normalized:
        required_level = "master"
    elif "bachelor" in normalized or "b.sc" in normalized or "ba/" in normalized:
        required_level = "bachelor"

    education_entries = resume_data.get("education") or []
    degrees = " ".join(
        [
            " ".join(
                [
                    str(entry.get("degree") or ""),
                    str(entry.get("institution") or ""),
                    " ".join(entry.get("coursework") or []),
                ]
            )
            for entry in education_entries
        ]
    ).lower()

    has_degree = bool(degrees.strip())
    meets = False
    if required_level == "phd":
        meets = "phd" in degrees or "doctor" in degrees
    elif required_level == "master":
        meets = "master" in degrees or "msc" in degrees or "m.sc" in degrees
    elif required_level == "bachelor":
        meets = "bachelor" in degrees or "b.sc" in degrees or "ba" in degrees or "bs" in degrees
    else:
        meets = has_degree

    if meets:
        return {
            "score": 1.0,
            "gap": False,
            "requirement_is_preferred": is_preferred,
            "assessment": "Education requirement appears met.",
        }
    if not has_degree:
        return {
            "score": 0.5 if is_preferred else 0.2,
            "gap": not is_preferred,
            "requirement_is_preferred": is_preferred,
            "assessment": "Education requirement not evidenced in resume.",
        }
    return {
        "score": 0.7 if is_preferred else 0.5,
        "gap": not is_preferred,
        "requirement_is_preferred": is_preferred,
        "assessment": "Education level may be below stated requirement.",
    }


def _domain_alignment(job_data: dict, resume_text: str) -> dict[str, Any]:
    domain_keywords = [
        "healthcare",
        "health care",
        "finance",
        "fintech",
        "banking",
        "insurance",
        "education",
        "edtech",
        "retail",
        "ecommerce",
        "e commerce",
        "manufacturing",
        "logistics",
        "supply chain",
        "government",
        "public sector",
        "telecom",
        "media",
        "entertainment",
        "energy",
        "oil",
        "gas",
        "automotive",
        "aerospace",
        "biotech",
        "pharma",
    ]
    job_text_parts = [
        job_data.get("job_title") or "",
        job_data.get("company_name") or "",
        " ".join(job_data.get("required_skills") or []),
        " ".join(job_data.get("preferred_skills") or []),
        " ".join(job_data.get("responsibilities") or []),
        job_data.get("education_requirements") or "",
    ]
    research = job_data.get("company_research") or {}
    job_text_parts.append(research.get("industry") or "")
    job_text = " ".join(job_text_parts).lower()

    job_domains = {kw for kw in domain_keywords if kw in job_text}
    resume_domains = {kw for kw in domain_keywords if kw in resume_text}
    overlap = job_domains & resume_domains

    if overlap:
        return {"score": 1.0, "alignment_factor": 1.0, "mismatch": False}
    if not job_domains:
        return {"score": 0.8, "alignment_factor": 0.8, "mismatch": False}
    return {"score": 0.6, "alignment_factor": 0.6, "mismatch": True}


def compute_fit_score(job_data: dict, resume_data: dict) -> dict:
    resume_text = _flatten_resume_text(resume_data)
    resume_terms = _build_resume_terms(resume_data)

    required = _score_items(job_data.get("required_skills") or [], resume_terms, resume_text)
    responsibilities = _score_items(job_data.get("responsibilities") or [], resume_terms, resume_text)
    preferred = _score_items(job_data.get("preferred_skills") or [], resume_terms, resume_text)

    required_score = required["ratio"] if required["total"] else 0.8
    responsibilities_score = responsibilities["ratio"] if responsibilities["total"] else 0.8
    preferred_score = preferred["ratio"] if preferred["total"] else 0.8

    experience_required = _parse_years(job_data.get("experience_years"))
    seniority_required = _seniority_min_years(job_data.get("seniority"))
    min_required = None
    if experience_required is not None and seniority_required is not None:
        min_required = max(experience_required, seniority_required)
    else:
        min_required = experience_required if experience_required is not None else seniority_required

    resume_years = _estimate_resume_years(resume_data)
    gap_years = None
    seniority_gap = 0.0
    if min_required is not None and resume_years is not None:
        gap_years = max(0.0, round(min_required - resume_years, 1))
        seniority_gap = gap_years
    missing_signals = _missing_seniority_signals(job_data.get("seniority"), resume_text)

    if min_required is None or resume_years is None:
        seniority_score = 0.75
    elif seniority_gap <= 0:
        seniority_score = 1.0
    elif seniority_gap <= 1:
        seniority_score = 0.8
    elif seniority_gap <= 2:
        seniority_score = 0.65
    elif seniority_gap <= 4:
        seniority_score = 0.45
    else:
        seniority_score = 0.3

    education = _education_assessment(job_data.get("education_requirements"), resume_data)
    domain = _domain_alignment(job_data, resume_text)

    weights = {
        "required_skills": 0.4,
        "responsibilities": 0.2,
        "seniority": 0.15,
        "education": 0.1,
        "preferred_skills": 0.1,
        "domain": 0.05,
    }

    raw_score = (
        required_score * weights["required_skills"]
        + responsibilities_score * weights["responsibilities"]
        + seniority_score * weights["seniority"]
        + education["score"] * weights["education"]
        + preferred_score * weights["preferred_skills"]
        + domain["score"] * weights["domain"]
    )
    raw_score = round(raw_score * 100)

    match_bonus = 0
    if required_score >= 0.6:
        match_bonus += 8
    elif required_score >= 0.45:
        match_bonus += 5
    if responsibilities_score >= 0.55:
        match_bonus += 4
    if gap_years is not None and gap_years <= 0:
        match_bonus += 6
    elif gap_years is not None and gap_years <= 1:
        match_bonus += 4
    raw_score += match_bonus

    experience_penalty = 0
    if gap_years is not None and gap_years > 0:
        experience_penalty = min(25, int(round(gap_years * 4)))
        raw_score = max(0, raw_score - experience_penalty)

    caps_applied: list[dict[str, Any]] = []
    cap_limit: int | None = None
    if gap_years is not None and gap_years >= 5:
        cap_limit = 65
        caps_applied.append({"type": "seniority_cap", "limit": cap_limit, "reason": "gap_years>=5"})
    if domain.get("mismatch"):
        cap_limit = min(cap_limit or 100, 75)
        caps_applied.append({"type": "non_tech_cap", "limit": cap_limit, "reason": "domain_mismatch"})

    overall_score = min(raw_score, cap_limit) if cap_limit else raw_score

    if overall_score >= 80:
        band = "strong_fit"
    elif overall_score >= 50:
        band = "good_fit"
    elif overall_score >= 30:
        band = "stretch"
    else:
        band = "significant_gaps"

    return {
        "required_skills": required,
        "responsibilities": responsibilities,
        "preferred_skills": preferred,
        "seniority": {
            "score": seniority_score,
            "gap": seniority_gap,
            "gap_years": gap_years,
            "missing_signals": missing_signals,
            "resume_years": resume_years,
            "min_required_years": min_required,
        },
        "education": education,
        "domain": domain,
        "experience_penalty": {
            "gap_years": gap_years,
            "points": experience_penalty,
        },
        "match_bonus": {
            "required_score": round(required_score, 2),
            "responsibilities_score": round(responsibilities_score, 2),
            "gap_years": gap_years,
            "points": match_bonus,
        },
        "weights": weights,
        "raw_score": raw_score,
        "overall_score": overall_score,
        "guardrails": {"caps_applied": caps_applied},
        "recommendation": {"band": band},
    }
