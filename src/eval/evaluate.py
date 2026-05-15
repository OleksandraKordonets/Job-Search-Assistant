import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SRC_DIR = BASE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.logging_utils import setup_logging


DATA_JOBS_DIR = BASE_DIR / "data" / "jobs"
DATA_ADVISOR_DIR = BASE_DIR / "data" / "advisor"
REPORTS_DIR = BASE_DIR / "reports"
EVAL_DIR = BASE_DIR / "eval"
EVAL_REPORT_PATH = EVAL_DIR / "evaluation.md"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _pick_recent(paths: list[Path], count: int) -> list[Path]:
    return sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:count]


def _truncate_list(values: list, limit: int = 8) -> str:
    if not values:
        return "[]"
    trimmed = values[:limit]
    suffix = " ..." if len(values) > limit else ""
    return f"{trimmed}{suffix}"


def _find_fit_score(text: str) -> int | None:
    lines = text.splitlines()
    for line in lines:
        lowered = line.lower()
        if "fit" in lowered and "score" in lowered:
            match = re.search(r"\b(\d{1,3})\b", line)
            if match:
                return int(match.group(1))
    for line in lines[:20]:
        match = re.search(r"\b(\d{1,3})\b", line)
        if match:
            return int(match.group(1))
    return None


def _find_recommendation_line(text: str) -> str | None:
    for line in text.splitlines():
        lowered = line.lower().strip()
        if not lowered:
            continue
        if any(keyword in lowered for keyword in ["strong fit", "good fit", "stretch", "significant gaps"]):
            return line.strip()
        if "fit" in lowered and "apply" in lowered:
            return line.strip()
    return None


def _classify_fit(score: int | None) -> str | None:
    if score is None:
        return None
    if score >= 80:
        return "strong"
    if score >= 50:
        return "moderate"
    return "weak"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate evaluation artifact.")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging to stderr.",
    )
    return parser.parse_args()


def main() -> None:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    args = _parse_args()
    logger = setup_logging(args.verbose, name="eval")

    job_jsons = _pick_recent(list(DATA_JOBS_DIR.glob("*.json")), 3)
    all_reports = list(REPORTS_DIR.glob("application_report_*.md"))
    market_report = REPORTS_DIR / "market_analysis.md"
    gap_report = REPORTS_DIR / "resume_gap_analysis.md"

    categorized: dict[str, dict] = {"strong": {}, "moderate": {}, "weak": {}}
    unclassified: list[Path] = []
    for path in all_reports:
        report_text = path.read_text(encoding="utf-8")
        score = _find_fit_score(report_text)
        category = _classify_fit(score)
        if not category:
            unclassified.append(path)
            continue
        if not categorized[category]:
            categorized[category] = {
                "path": path,
                "score": score,
                "recommendation_line": _find_recommendation_line(report_text),
            }

    missing_categories = [key for key, value in categorized.items() if not value]
    reports_used = [entry["path"] for entry in categorized.values() if entry]

    lines: list[str] = []
    lines.append("# Evaluation\n")
    lines.append(f"_Generated: {datetime.now().isoformat(timespec='seconds')}_\n\n")
    lines.append("## Artifacts Detected (auto)\n")
    lines.append(f"- Market report: {market_report if market_report.exists() else 'Not found'}\n")
    lines.append(f"- Resume gap report: {gap_report if gap_report.exists() else 'Not found'}\n")
    lines.append(f"- Job JSON files found: {len(list(DATA_JOBS_DIR.glob('*.json')))}\n")
    lines.append(f"- Advisor job JSON files found: {len(list(DATA_ADVISOR_DIR.glob('*.json')))}\n")
    lines.append(f"- Advisor application reports found: {len(list(REPORTS_DIR.glob('application_report_*.md')))}\n")
    lines.append("- Reports used for scoring check:\n")
    if reports_used:
        for path in reports_used:
            lines.append(f"  - `{path}`\n")
    else:
        lines.append("  - None\n")
    lines.append("\n## Manual Notes (TODO)\n")
    lines.append("- TODO: Briefly describe the evaluation scope you chose (which postings, why).\n")
    lines.append("- TODO: Note any constraints (missing PDFs, partial outputs).\n")
    lines.append("\n")
    lines.append("## Extraction Spot-Check (3 postings)\n")
    lines.append("For each posting, manually read the PDF and fill in the expected values below, then compare with extracted results.\n")

    if not job_jsons:
        lines.append("No job JSON files found in `data/jobs/`. Run Phase 1 first.\n")
    else:
        for idx, path in enumerate(job_jsons, start=1):
            data = _load_json(path)
            lines.append(f"### Posting {idx}\n")
            lines.append(f"- Source JSON: `{path}`\n")
            lines.append("- Expected (manual):\n")
            lines.append("  - job_title: \n")
            lines.append("  - company_name: \n")
            lines.append("  - location / remote_status: \n")
            lines.append("  - required_skills: \n")
            lines.append("  - preferred_skills: \n")
            lines.append("  - experience_years / seniority: \n")
            lines.append("  - education_requirements: \n")
            lines.append("  - salary_range: \n")
            lines.append("  - responsibilities: \n")
            lines.append("- Extracted (system):\n")
            lines.append(f"  - job_title: {data.get('job_title')}\n")
            lines.append(f"  - company_name: {data.get('company_name')}\n")
            lines.append(f"  - location: {data.get('location')}\n")
            lines.append(f"  - remote_status: {data.get('remote_status')}\n")
            lines.append(f"  - required_skills: {_truncate_list(data.get('required_skills') or [])}\n")
            lines.append(f"  - preferred_skills: {_truncate_list(data.get('preferred_skills') or [])}\n")
            lines.append(f"  - experience_years: {data.get('experience_years')}\n")
            lines.append(f"  - seniority: {data.get('seniority')}\n")
            lines.append(f"  - education_requirements: {data.get('education_requirements')}\n")
            lines.append(f"  - salary_range: {data.get('salary_range')}\n")
            lines.append(f"  - responsibilities: {_truncate_list(data.get('responsibilities') or [], 6)}\n")
            lines.append("- Notes (what it got right / missed):\n")
            lines.append("  - \n")

    lines.append("\n## Scoring Check (3 postings)\n")
    lines.append("Run Phase 3 on three postings representing strong, moderate, and weak fits. Fill in agreement notes.\n")

    lines.append("| Expected Fit | Report File | Detected Score | Detected Recommendation Line | Expected (manual) | Do you agree? |\n")
    lines.append("| --- | --- | --- | --- | --- | --- |\n")
    for level in ["strong", "moderate", "weak"]:
        entry = categorized[level]
        if not entry:
            lines.append(f"| {level} | Missing | N/A | N/A | TODO | TODO |\n")
            continue
        path = entry["path"]
        score = entry["score"]
        recommendation_line = entry["recommendation_line"] or "Not detected"
        lines.append(
            f"| {level} | `{path}` | {score if score is not None else 'Not detected'} | {recommendation_line} | TODO | TODO |\n"
        )

    if missing_categories:
        lines.append("\n**Missing categories:** ")
        lines.append(", ".join(missing_categories))
        lines.append("\n")

    if unclassified:
        lines.append("\n**Reports without detectable scores (unable to classify):**\n")
        for path in unclassified:
            lines.append(f"- `{path}`\n")

    lines.append("\n## Failure Analysis (at least 3 issues)\n")
    lines.append("Describe what happened, why it happened, and how you'd fix it.\n")
    lines.append("\n| Failure | What Happened | Likely Cause | Proposed Fix |\n| --- | --- | --- | --- |\n| 1 |  |  |  |\n| 2 |  |  |  |\n| 3 |  |  |  |\n")

    lines.append("\n## Overall Observations\n")
    lines.append("- What the system does well:\n")
    lines.append("  - \n")
    lines.append("- Where it falls short:\n")
    lines.append("  - \n")

    EVAL_REPORT_PATH.write_text("".join(lines), encoding="utf-8")
    print(f"Saved evaluation template: {EVAL_REPORT_PATH}")
    logger.debug("Evaluation report saved: %s", EVAL_REPORT_PATH)


if __name__ == "__main__":
    main()
