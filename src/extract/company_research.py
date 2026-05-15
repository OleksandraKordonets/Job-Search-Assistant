import logging
import os
import re
from typing import Any
from urllib.parse import urlparse

from openai import OpenAI
from pydantic import BaseModel, Field

from .json_utils import request_validated_json
from .schemas import CompanyResearch

logger = logging.getLogger(__name__)


class CompanyQueryPlan(BaseModel):
    queries: list[str] = Field(default_factory=list)
    disambiguation: str | None = None


INDUSTRY_KEYWORDS: dict[str, list[str]] = {
    "Software/SaaS": ["saas", "software", "cloud", "platform", "devops", "ai", "ml"],
    "Fintech": ["fintech", "payments", "bank", "banking", "credit", "lending", "card"],
    "Healthcare": ["healthcare", "medical", "hospital", "pharma", "life sciences"],
    "Retail/Ecommerce": ["retail", "ecommerce", "e-commerce", "marketplace", "consumer"],
    "Consulting/IT Services": ["consulting", "it services", "systems integrator", "outsourcing"],
    "Telecom": ["telecom", "telecommunications", "5g", "carrier"],
    "Manufacturing": ["manufacturing", "industrial", "factory", "automotive"],
    "Education": ["education", "edtech", "university", "college"],
    "Government": ["government", "public sector", "municipal", "federal", "provincial"],
    "Media/Entertainment": ["media", "entertainment", "broadcast", "gaming", "streaming"],
    "Transportation/Logistics": ["logistics", "transportation", "shipping", "freight"],
    "Energy/Utilities": ["energy", "utilities", "oil", "gas", "renewable", "power"],
}

COMPANY_SIZE_BUCKETS = [
    (1, 50, "1-50"),
    (51, 200, "51-200"),
    (201, 500, "201-500"),
    (501, 1000, "501-1000"),
    (1001, 5000, "1001-5000"),
    (5001, 10000, "5001-10000"),
    (10001, 10_000_000, "10000+"),
]

AMBIGUOUS_NAME_HINTS = {
    "cgi": ["computer generated imagery", "computer-generated imagery"],
    "fdm": ["fused deposition modeling", "3d printing"],
}

PREFERRED_PROFILE_HOSTS = {
    "linkedin.com",
    "crunchbase.com",
    "pitchbook.com",
    "owler.com",
}

LOW_VALUE_HOSTS = {
    "indeed.com",
    "ziprecruiter.com",
    "monster.com",
    "dice.com",
    "glassdoor.com",
    "builtin.com",
    "workdayjobs.com",
    "myworkdayjobs.com",
    "lever.co",
    "greenhouse.io",
    "workable.com",
    "smartrecruiters.com",
    "jooble.org",
}

MAX_COMPANY_QUERIES = 6
MAX_RESULTS_PER_QUERY = 3


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _tokenize(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", _normalize_text(text)) if len(t) > 2]


def _is_ambiguous_name(company_name: str) -> bool:
    tokens = _tokenize(company_name)
    if len(tokens) == 1 and len(tokens[0]) <= 3:
        return True
    if company_name.strip().isupper() and len(company_name.strip()) <= 4:
        return True
    return False


def _parse_host(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _source_quality_score(result: dict[str, Any], company_name: str) -> int:
    url = result.get("url", "")
    title = _normalize_text(result.get("title", ""))
    path = _normalize_text(urlparse(url).path)
    host = _parse_host(url)
    score = 0

    tokens = _tokenize(company_name)
    if host and any(token in host for token in tokens):
        if host not in LOW_VALUE_HOSTS and host not in PREFERRED_PROFILE_HOSTS:
            score += 4
    if host in PREFERRED_PROFILE_HOSTS:
        score += 3
        if host == "linkedin.com" and "/company/" in path:
            score += 1
    if any(keyword in title for keyword in ["about", "careers", "news", "press", "team", "company"]):
        score += 1
    if host in LOW_VALUE_HOSTS:
        score -= 2
    return score


def _build_query_plan(
    *,
    company_name: str,
    job_title: str | None,
    location: str | None,
    posting_context: str | None,
) -> CompanyQueryPlan | None:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return None

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    )

    model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.4-mini")
    context = " | ".join(
        [part for part in [job_title, location, posting_context] if part]
    )

    prompt = f"""
You are generating search queries for company research. Use the job context to disambiguate similar company names.

Company name: {company_name}
Job context: {context or "Not provided"}

Return JSON:
{{
  "queries": ["..."],
  "disambiguation": "short phrase to distinguish the right company"
}}

Rules:
- Provide 4-6 queries.
- Each query must include the company name.
- Add role/location keywords if they help disambiguate.
- Keep queries concise and search-engine friendly.
"""

    try:
        return request_validated_json(
            client=client,
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You return only valid JSON and you are careful about disambiguating companies.",
                },
                {"role": "user", "content": prompt},
            ],
            response_model=CompanyQueryPlan,
            extra_headers={
                "HTTP-Referer": "https://openrouter.ai",
                "X-Title": "assignment-02-company-research",
            },
            temperature=0.1,
            max_retries=1,
        )
    except Exception as exc:
        logger.debug("Query plan generation failed for %s: %s", company_name, exc)
        return None


def _score_result(
    result: dict[str, Any],
    company_name: str,
    context_tokens: set[str],
    ambiguous: bool,
    quality_score: int,
) -> int:
    text = " ".join(
        [
            result.get("title", ""),
            result.get("url", ""),
            result.get("content", ""),
        ]
    )
    lowered = _normalize_text(text)
    score = quality_score

    if company_name.lower() in lowered:
        score += 3

    for token in _tokenize(company_name):
        if token in lowered:
            score += 2

    for token in context_tokens:
        if token in lowered:
            score += 1

    if ambiguous:
        if not any(token in lowered for token in _tokenize(company_name)):
            score -= 4
        if context_tokens and not any(token in lowered for token in context_tokens):
            score -= 3
        for token in _tokenize(company_name):
            bad_phrases = AMBIGUOUS_NAME_HINTS.get(token, [])
            if any(phrase in lowered for phrase in bad_phrases):
                score -= 5

    if "disambiguation" in lowered or ("wikipedia" in lowered and "disambiguation" in lowered):
        score -= 3

    return score


def _normalize_industry(text: str) -> str | None:
    lowered = _normalize_text(text)
    for industry, keywords in INDUSTRY_KEYWORDS.items():
        if any(keyword in lowered for keyword in keywords):
            return industry
    return None


def _normalize_company_size(text: str) -> str | None:
    lowered = _normalize_text(text)
    match = re.search(r"(\d{1,3}(?:,\d{3})?)\s*(?:employees|employee|staff|people)", lowered)
    if match:
        count = int(match.group(1).replace(",", ""))
        for lower, upper, label in COMPANY_SIZE_BUCKETS:
            if lower <= count <= upper:
                return label

    range_match = re.search(
        r"(\d{1,3}(?:,\d{3})?)\s*[-–]\s*(\d{1,3}(?:,\d{3})?)\s*(?:employees|employee|staff|people)",
        lowered,
    )
    if range_match:
        upper = int(range_match.group(2).replace(",", ""))
        for lower, max_upper, label in COMPANY_SIZE_BUCKETS:
            if lower <= upper <= max_upper:
                return label

    return None


def _dedupe_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    deduped = []
    for item in entries:
        key = (item.get("url", "").lower().strip(), item.get("title", "").lower().strip())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def research_company(
    company_name: str,
    job_title: str | None = None,
    location: str | None = None,
    posting_context: str | None = None,
) -> CompanyResearch:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key or not company_name:
        if not company_name:
            logger.debug("Company research skipped: missing company name.")
        else:
            logger.debug("Company research skipped: TAVILY_API_KEY not configured.")
        return CompanyResearch(
            notes=["Tavily not configured or company name missing."]
        )

    try:
        from tavily import TavilyClient
    except Exception:
        logger.warning("Tavily client not installed; company research disabled.")
        return CompanyResearch(
            notes=["Tavily client not installed. Install tavily-python to enable company research."]
        )

    client = TavilyClient(api_key=api_key)

    query_plan = _build_query_plan(
        company_name=company_name,
        job_title=job_title,
        location=location,
        posting_context=posting_context,
    )

    if query_plan and query_plan.queries:
        queries = query_plan.queries[:MAX_COMPANY_QUERIES]
        disambiguation = query_plan.disambiguation or ""
    else:
        queries = [
            f"{company_name} company size industry",
            f"{company_name} recent news",
            f"{company_name} company culture employee reviews engineering",
        ]
        disambiguation = ""
        queries = queries[:MAX_COMPANY_QUERIES]

    if disambiguation:
        queries = [
            q if disambiguation.lower() in q.lower() else f"{q} {disambiguation}"
            for q in queries
        ]

    all_results: list[dict[str, Any]] = []

    for q in queries:
        try:
            logger.debug("Tavily search query: %s", q)
            response = client.search(
                query=q,
                max_results=MAX_RESULTS_PER_QUERY,
                search_depth="advanced",
                include_answer=False,
                include_raw_content=False,
            )
            results = response.get("results", [])
            logger.debug("Tavily returned %s results for query.", len(results))
            for item in results:
                all_results.append({
                    "title": item.get("title", ""),
                    "url": item.get("url", ""),
                    "content": item.get("content", "")[:400],
                })
        except Exception as e:
            logger.warning("Tavily search failed for query '%s': %s", q, e)
            all_results.append({"title": "search_error", "url": "", "content": str(e)})

    if not all_results:
        logger.warning("No Tavily results returned for %s.", company_name)
        return CompanyResearch(
            notes=["No Tavily results returned for company research."]
        )

    all_results = [item for item in all_results if item.get("url")]
    if not all_results:
        logger.warning("No usable Tavily results returned for %s.", company_name)
        return CompanyResearch(
            notes=["No usable Tavily results returned for company research."]
        )
    context_tokens = set(
        _tokenize(" ".join([job_title or "", location or "", posting_context or ""]))
    )
    ambiguous = _is_ambiguous_name(company_name)

    scored: list[tuple[int, dict[str, Any]]] = []
    for item in all_results:
        quality = _source_quality_score(item, company_name)
        item["quality_score"] = quality
        score = _score_result(item, company_name, context_tokens, ambiguous, quality)
        scored.append((score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    filtered = [item for score, item in scored if score >= 3]
    if not filtered:
        filtered = [item for _, item in scored[:6]]

    filtered = _dedupe_entries(filtered)

    industry_candidates: dict[str, int] = {}
    size_candidates: dict[str, int] = {}

    recent_news: list[str] = []
    culture_signals: list[str] = []
    notes: list[str] = []

    for item in filtered:
        quality = item.get("quality_score", 0)
        text = _normalize_text(f"{item['title']} {item['content']}")
        host = _parse_host(item.get("url", ""))

        if quality >= 2:
            industry = _normalize_industry(text)
            if industry:
                industry_candidates[industry] = industry_candidates.get(industry, 0) + (2 if quality >= 4 else 1)

        if quality >= 2:
            size_label = _normalize_company_size(text)
            if size_label:
                size_candidates[size_label] = size_candidates.get(size_label, 0) + (2 if quality >= 4 else 1)

        is_news = any(keyword in text for keyword in ["news", "press", "announcement", "acquisition", "funding", "launch"])
        is_culture = any(
            keyword in text
            for keyword in ["culture", "values", "mission", "reviews", "benefits", "employee", "team", "careers", "working at"]
        )
        is_official_news = any(part in item.get("url", "").lower() for part in ["/news", "/press", "/blog"])

        if len(recent_news) < 3 and (is_news and (quality >= 2 or is_official_news)):
            recent_news.append(f"{item['title']} - {item['url']}")

        if len(culture_signals) < 3 and (is_culture and (quality >= 1 or host in {"glassdoor.com", "comparably.com"})):
            culture_signals.append(f"{item['title']} - {item['url']}")

        if len(notes) < 6:
            notes.append(f"{item['title']} - {item['url']}")

    industry = None
    if industry_candidates:
        best = max(industry_candidates.items(), key=lambda x: x[1])
        if best[1] >= 2:
            industry = best[0]

    company_size = None
    if size_candidates:
        best = max(size_candidates.items(), key=lambda x: x[1])
        if best[1] >= 2:
            company_size = best[0]

    return CompanyResearch(
        industry=industry,
        company_size=company_size,
        recent_news=recent_news[:3],
        culture_signals=culture_signals[:3],
        notes=notes[:5],
    )
