import argparse
import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from dotenv import load_dotenv

from extract.pdf_reader import read_pdf_text
from extract.extractor import extract_job_data
from extract.company_research import research_company
from advisor.application_report import generate_application_report
from shared.fit_scoring import compute_fit_score
from shared.logging_utils import setup_logging
load_dotenv(BASE_DIR / ".env")

INPUT_DIR = BASE_DIR / "input"
ADVISOR_DATA_DIR = BASE_DIR / "data" / "advisor"
REPORTS_DIR = BASE_DIR / "reports"
MARKET_REPORT_PATH = REPORTS_DIR / "market_analysis.md"
GAP_REPORT_PATH = REPORTS_DIR / "resume_gap_analysis.md"
RESUME_DATA_DIR = BASE_DIR / "data" / "resume"


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-") or "job-posting"


def _read_posting_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return read_pdf_text(path)
    return path.read_text(encoding="utf-8")


def _pick_latest_resume_json() -> Path | None:
    if not RESUME_DATA_DIR.exists():
        return None
    files = sorted(RESUME_DATA_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Phase 3: Application advisor.")
    parser.add_argument("posting", help="Job posting file (PDF/TXT/MD)")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging to stderr.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    logger = setup_logging(args.verbose, name="phase3")

    posting_path = Path(args.posting).resolve()
    if not posting_path.exists():
        print(f"File not found: {posting_path}")
        logger.warning("Posting not found: %s", posting_path)
        return

    if not MARKET_REPORT_PATH.exists():
        print(f"Market report not found: {MARKET_REPORT_PATH}")
        print("Run Phase 1 first to generate reports/market_analysis.md")
        logger.warning("Market report missing: %s", MARKET_REPORT_PATH)
        return

    resume_path = _pick_latest_resume_json()
    if not resume_path:
        print(f"No resume JSON found in: {RESUME_DATA_DIR}")
        print("Run Phase 2 first to generate data/resume/*.json and reports/resume_gap_analysis.md")
        logger.warning("Resume JSON missing in %s.", RESUME_DATA_DIR)
        return

    logger.debug("Using resume JSON: %s", resume_path)
    posting_text = _read_posting_text(posting_path)
    if not posting_text.strip():
        print(f"No text extracted from: {posting_path.name}")
        logger.warning("No text extracted from posting: %s", posting_path.name)
        return

    logger.debug("Extracting job data from %s", posting_path.name)
    extracted = extract_job_data(posting_text, posting_path.name)
    try:
        context_bits = [
            " ".join(extracted.required_skills or []),
            " ".join(extracted.preferred_skills or []),
            " ".join(extracted.responsibilities or []),
        ]
        logger.debug("Running company research for %s.", extracted.company_name or "unknown-company")
        extracted.company_research = research_company(
            extracted.company_name or "",
            job_title=extracted.job_title,
            location=extracted.location,
            posting_context=" ".join([bit for bit in context_bits if bit]).strip() or None,
        )
        if extracted.company_research:
            logger.debug(
                "Company research summary: industry=%s size=%s notes=%s",
                extracted.company_research.industry,
                extracted.company_research.company_size,
                len(extracted.company_research.notes or []),
            )
    except Exception as exc:
        print(f"Company research failed: {exc}")
        logger.warning("Company research failed: %s", exc)

    job_title = extracted.job_title or posting_path.stem
    company_name = extracted.company_name or "unknown-company"
    slug = f"{slugify(job_title)}-{slugify(company_name)}"

    ADVISOR_DATA_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    job_json_path = ADVISOR_DATA_DIR / f"{slug}.json"
    job_json_path.write_text(json.dumps(extracted.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")

    resume_data = json.loads(resume_path.read_text(encoding="utf-8"))
    market_report_md = MARKET_REPORT_PATH.read_text(encoding="utf-8")
    gap_report_md = GAP_REPORT_PATH.read_text(encoding="utf-8") if GAP_REPORT_PATH.exists() else None
    if not GAP_REPORT_PATH.exists():
        logger.warning("Resume gap report missing; proceeding without it.")

    scoring_breakdown = compute_fit_score(extracted.model_dump(), resume_data)
    logger.debug(
        "Fit breakdown: required=%s+%s/%s missing_required=%s responsibilities=%s+%s/%s seniority_score=%s (gap=%s, exp_gap=%s, missing_signals=%s) education_score=%s (gap=%s, preferred=%s, assessment=%s) preferred=%s+%s/%s domain_score=%s (factor=%s mismatch=%s) weights=%s raw_score=%s final_score=%s guardrails=%s band=%s",
        scoring_breakdown["required_skills"]["matched"],
        scoring_breakdown["required_skills"]["partial"],
        scoring_breakdown["required_skills"]["total"],
        len(scoring_breakdown["required_skills"]["missing_items"]),
        scoring_breakdown["responsibilities"]["matched"],
        scoring_breakdown["responsibilities"]["partial"],
        scoring_breakdown["responsibilities"]["total"],
        scoring_breakdown["seniority"]["score"],
        scoring_breakdown["seniority"]["gap"],
        scoring_breakdown["seniority"]["gap_years"],
        len(scoring_breakdown["seniority"]["missing_signals"]),
        scoring_breakdown["education"]["score"],
        scoring_breakdown["education"]["gap"],
        scoring_breakdown["education"]["requirement_is_preferred"],
        scoring_breakdown["education"]["assessment"],
        scoring_breakdown["preferred_skills"]["matched"],
        scoring_breakdown["preferred_skills"]["partial"],
        scoring_breakdown["preferred_skills"]["total"],
        scoring_breakdown["domain"]["score"],
        scoring_breakdown["domain"]["alignment_factor"],
        scoring_breakdown["domain"]["mismatch"],
        scoring_breakdown["weights"],
        scoring_breakdown["raw_score"],
        scoring_breakdown["overall_score"],
        scoring_breakdown["guardrails"],
        scoring_breakdown["recommendation"]["band"],
    )
    logger.debug(
        "Required skills exact=%s partial=%s missing=%s",
        scoring_breakdown["required_skills"]["matched_items"],
        scoring_breakdown["required_skills"]["partial_items"],
        scoring_breakdown["required_skills"]["missing_items"],
    )
    logger.debug(
        "Responsibilities exact=%s partial=%s missing=%s",
        scoring_breakdown["responsibilities"]["matched_items"],
        scoring_breakdown["responsibilities"]["partial_items"],
        scoring_breakdown["responsibilities"]["missing_items"],
    )
    logger.debug(
        "Preferred skills exact=%s partial=%s missing=%s",
        scoring_breakdown["preferred_skills"]["matched_items"],
        scoring_breakdown["preferred_skills"]["partial_items"],
        scoring_breakdown["preferred_skills"]["missing_items"],
    )

    report_md = generate_application_report(
        job_data=extracted.model_dump(),
        resume_data=resume_data,
        market_report_md=market_report_md,
        gap_report_md=gap_report_md,
        scoring_breakdown=scoring_breakdown,
    )

    report_path = REPORTS_DIR / f"application_report_{slug}.md"
    report_path.write_text(report_md, encoding="utf-8")

    print(f"Saved job data: {job_json_path}")
    print(f"Saved report: {report_path}")
    logger.debug("Application report saved: %s", report_path)


if __name__ == "__main__":
    main()
