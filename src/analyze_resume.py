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

from analysis.gap_report import generate_gap_report
from extract.pdf_reader import read_pdf_text
from extract.resume_extractor import extract_resume_data
from shared.logging_utils import setup_logging
load_dotenv(BASE_DIR / ".env")

INPUT_DIR = BASE_DIR / "input" / "resume"
OUTPUT_DIR = BASE_DIR / "data" / "resume"
MARKET_REPORT_PATH = BASE_DIR / "reports" / "market_analysis.md"
REPORT_PATH = BASE_DIR / "reports" / "resume_gap_analysis.md"


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _pick_resume_file() -> Path | None:
    if not INPUT_DIR.exists():
        return None
    files = sorted(INPUT_DIR.glob("*"))
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    texts = [p for p in files if p.suffix.lower() in {".txt", ".md"}]
    candidates = pdfs + texts
    return candidates[0] if candidates else None


def _read_resume_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return read_pdf_text(path)
    return path.read_text(encoding="utf-8")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Phase 2: Analyze resume and generate gap report.")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging to stderr.",
    )
    return parser.parse_args()


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    args = _parse_args()
    logger = setup_logging(args.verbose, name="phase2")

    resume_path = _pick_resume_file()
    if not resume_path:
        print(f"No resume found in: {INPUT_DIR}")
        logger.warning("No resume file found in %s.", INPUT_DIR)
        return

    if not MARKET_REPORT_PATH.exists():
        print(f"Market report not found: {MARKET_REPORT_PATH}")
        print("Run Phase 1 first to generate reports/market_analysis.md")
        logger.warning("Market report missing: %s", MARKET_REPORT_PATH)
        return

    output_name = f"{slugify(resume_path.stem)}.json"
    output_path = OUTPUT_DIR / output_name

    if output_path.exists():
        resume_data = load_json(output_path)
        print(f"Using existing resume data: {output_path.name}")
        logger.debug("Reusing resume JSON: %s", output_path)
    else:
        print(f"Processing {resume_path.name}...")
        logger.debug("Reading resume file: %s", resume_path)
        resume_text = _read_resume_text(resume_path)
        if not resume_text.strip():
            print(f"Skipping {resume_path.name}: no text extracted.")
            logger.warning("No text extracted from resume: %s", resume_path.name)
            return
        extracted = extract_resume_data(resume_text, resume_path.name)
        save_json(output_path, extracted.model_dump())
        resume_data = extracted.model_dump()
        print(f"Saved: {output_path.name}")
        logger.debug("Saved resume JSON: %s", output_path)

    market_report_md = MARKET_REPORT_PATH.read_text(encoding="utf-8")
    report_md = generate_gap_report(resume_data, market_report_md)
    REPORT_PATH.write_text(report_md, encoding="utf-8")
    print(f"Saved report: {REPORT_PATH}")
    logger.debug("Resume gap report saved: %s", REPORT_PATH)


if __name__ == "__main__":
    main()
