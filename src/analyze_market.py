import argparse
import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from extract.pdf_reader import read_pdf_text
from extract.extractor import extract_job_data
from extract.company_research import research_company
from analysis.market_report import generate_market_report
from shared.logging_utils import setup_logging

from dotenv import load_dotenv
load_dotenv(BASE_DIR / ".env")
INPUT_DIR = BASE_DIR / "input" / "jobs"
OUTPUT_DIR = BASE_DIR / "data" / "jobs"
REPORT_PATH = BASE_DIR / "reports" / "market_analysis.md"
DEFAULT_DOMAIN_KEYWORDS = {
    "qa": ["qa", "quality assurance", "testing", "test", "sdet", "automation", "quality engineer"],
    "testing": ["qa", "quality assurance", "testing", "test", "sdet", "automation", "quality engineer"],
}


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_all_job_json() -> list[dict]:
    jobs = []
    for file in OUTPUT_DIR.glob("*.json"):
        jobs.append(json.loads(file.read_text(encoding="utf-8")))
    return jobs


def load_processed_sources() -> set[str]:
    sources = set()
    for job in load_all_job_json():
        source = job.get("source_file")
        if source:
            sources.add(source)
    return sources


def _collect_domain_keywords(domain_filters: list[str]) -> list[str]:
    keywords: list[str] = []
    for domain in domain_filters:
        key = domain.strip().lower()
        if not key:
            continue
        if key in DEFAULT_DOMAIN_KEYWORDS:
            keywords.extend(DEFAULT_DOMAIN_KEYWORDS[key])
        else:
            keywords.extend([part.strip() for part in key.split(",") if part.strip()])
    return list(dict.fromkeys(keywords))


def _job_matches_domain(job: dict, keywords: list[str]) -> bool:
    if not keywords:
        return True
    haystack = " ".join(
        [
            job.get("job_title") or "",
            job.get("company_name") or "",
            job.get("location") or "",
            " ".join(job.get("required_skills") or []),
            " ".join(job.get("preferred_skills") or []),
            " ".join(job.get("responsibilities") or []),
        ]
    ).lower()
    return any(keyword.lower() in haystack for keyword in keywords)


def _filter_jobs_for_report(
    all_jobs: list[dict],
    include_files: set[str],
    exclude_files: set[str],
    domain_keywords: list[str],
) -> list[dict]:
    selected: list[dict] = []
    for job in all_jobs:
        source = job.get("source_file") or ""
        if include_files and source not in include_files:
            continue
        if exclude_files and source in exclude_files:
            continue
        if not _job_matches_domain(job, domain_keywords):
            continue
        selected.append(job)
    return selected


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Phase 1: Analyze job postings.")
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        help="Only include these source filenames in the market report (repeatable).",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Exclude these source filenames from the market report (repeatable).",
    )
    parser.add_argument(
        "--domain",
        action="append",
        default=[],
        help="Filter the market report to a target domain (e.g., qa, testing) or custom keywords.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging to stderr.",
    )
    parser.add_argument(
        "--refresh-research",
        action="store_true",
        help="Re-run company research for existing job JSON files without re-extracting.",
    )
    return parser.parse_args()


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    args = _parse_args()
    logger = setup_logging(args.verbose, name="phase1")
    pdf_files = list(INPUT_DIR.glob("*.pdf"))
    processed_sources = load_processed_sources()
    logger.debug("Found %s PDF(s) in %s.", len(pdf_files), INPUT_DIR)

    if not pdf_files:
        print(f"No PDFs found in: {INPUT_DIR}")
        return

    for pdf_path in pdf_files:
        if pdf_path.name in processed_sources:
            if not args.refresh_research:
                print(f"Skipping {pdf_path.name}: already processed.")
                logger.debug("Skipped already processed source: %s", pdf_path.name)
                continue

        print(f"Processing {pdf_path.name}...")
        logger.debug("Reading PDF: %s", pdf_path.name)

        pdf_text = read_pdf_text(pdf_path)
        if not pdf_text.strip():
            print(f"Skipping {pdf_path.name}: no text extracted.")
            logger.warning("No text extracted from %s.", pdf_path.name)
            continue

        extracted = extract_job_data(pdf_text, pdf_path.name)
        logger.debug(
            "Extraction completed for %s (required_skills=%s, preferred_skills=%s, responsibilities=%s).",
            pdf_path.name,
            len(extracted.required_skills or []),
            len(extracted.preferred_skills or []),
            len(extracted.responsibilities or []),
        )

        job_title = extracted.job_title or pdf_path.stem
        company_name = extracted.company_name or "unknown-company"

        output_name = f"{slugify(job_title)}-{slugify(company_name)}.json"
        output_path = OUTPUT_DIR / output_name

        if output_path.exists() and not args.refresh_research:
            print(f"Skipping {pdf_path.name}: output already exists.")
            logger.debug("Output already exists, skipping write: %s", output_path)
            continue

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
            print(f"Company research failed for {pdf_path.name}: {exc}")
            logger.warning("Company research failed for %s: %s", pdf_path.name, exc)

        save_json(output_path, extracted.model_dump())
        print(f"Saved: {output_path.name}")
        logger.debug("Saved job JSON: %s", output_path)

    all_jobs = load_all_job_json()

    if not all_jobs:
        print("No job JSON files available for report generation.")
        logger.warning("No job JSON files available for report generation.")
        return

    include_files = {name.strip() for name in args.include if name.strip()}
    exclude_files = {name.strip() for name in args.exclude if name.strip()}
    domain_keywords = _collect_domain_keywords(args.domain)

    selected_jobs = _filter_jobs_for_report(
        all_jobs,
        include_files=include_files,
        exclude_files=exclude_files,
        domain_keywords=domain_keywords,
    )
    logger.debug("Selected %s job(s) for market report.", len(selected_jobs))

    if not selected_jobs:
        print("No jobs matched the report filters. Adjust --include/--exclude/--domain options.")
        logger.warning("No jobs matched filters. include=%s exclude=%s domain=%s", include_files, exclude_files, args.domain)
        return

    report_md = generate_market_report(selected_jobs)
    REPORT_PATH.write_text(report_md, encoding="utf-8")
    print(f"Saved report: {REPORT_PATH}")
    logger.debug("Market report saved: %s", REPORT_PATH)


if __name__ == "__main__":
    main()
