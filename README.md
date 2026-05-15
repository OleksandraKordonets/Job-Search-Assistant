# Job Search Assistant (Phases 1-3)

This project is a 3-phase job search assistant:
1) Phase 1 ingests job postings, extracts structured data, runs company research, and produces a Markdown market analysis.
2) Phase 2 parses a resume into structured data and generates a triaged gap analysis report.
3) Phase 3 acts as an application advisor using Phase 1 + 2 context.

All LLM calls use OpenRouter.

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and set keys (see below).
4. Place local inputs (PDFs, resume) in the folders below. Do not commit raw PDFs/resume files.

## Required Environment Variables

- `OPENROUTER_API_KEY` (required)
- `OPENROUTER_BASE_URL` (optional, default: `https://openrouter.ai/api/v1`)
- `OPENROUTER_MODEL` (optional, default: `openai/gpt-5.4-mini`)
- `TAVILY_API_KEY` (required for company research)

## Local Input Folders (not committed)

- Job postings (PDF): `input/jobs/`
- Resume (PDF or TXT/MD): `input/resume/`

Raw PDFs and resume files are local inputs and should not be committed.

## Run Phase 1 (Market Analysis)

```bash
python src/analyze_market.py
```

Optional filters for the market report:
- Include or exclude specific source files (by filename):
  ```bash
  python src/analyze_market.py --include "QA Analyst.pdf" --exclude "Associate Data Scientist.pdf"
  ```
- Focus on a dominant domain (e.g., QA/testing) or custom keywords:
  ```bash
  python src/analyze_market.py --domain qa
  python src/analyze_market.py --domain "qa,testing,automation"
  ```
- Refresh company research for already-processed postings:
  ```bash
  python src/analyze_market.py --refresh-research
  ```

Outputs:
- Extracted job JSON: `data/jobs/*.json`
- Market analysis report: `reports/market_analysis.md`

## Run Phase 2 (Resume Gap Analysis)

```bash
python src/analyze_resume.py
```

Outputs:
- Extracted resume JSON: `data/resume/*.json`
- Resume gap analysis report: `reports/resume_gap_analysis.md`

## Run Phase 3 (Application Advisor)

```bash
python src/advise.py input/new_posting.pdf
```

Outputs:
- Extracted posting JSON: `data/advisor/*.json`
- Application report: `reports/application_report_<slug>.md`

Phase 3 fit scoring now uses an evidence-first rubric with explicit weights for required skills, responsibilities, seniority/years, education, preferred skills, and domain alignment. Required skills dominate the numeric score, and recommendation language is kept separate so weak matches are not inflated.

## Verbose / Debug Logging

Enable diagnostic logs to stderr (normal stdout output stays clean):
- CLI flag: `--verbose`
- Env var: `LOG_LEVEL=debug`

Examples:
```bash
python src/analyze_market.py --verbose
LOG_LEVEL=debug python src/analyze_resume.py
python src/advise.py input/new_posting.pdf --verbose
python src/eval/evaluate.py --verbose
```

Verbose logs include extraction decisions, validation retries, LLM call summaries, Tavily queries, scoring breakdowns, and fallback behavior.
When OpenRouter returns usage metadata, verbose logs also include prompt/completion/total token counts and any reported cost.

## Run Evaluation

```bash
python src/eval/evaluate.py
```

Output:
- Evaluation artifact: `eval/evaluation.md`

Evaluation notes:
- Auto-fills timestamp, artifact counts, filenames used, extracted fields for three postings, and detected fit scores/recommendation lines where possible.
- Leaves manual TODO sections for judgment-based checks, failure analysis, and overall observations.

## Reflection

- Reflection scaffold: `docs/reflection.md` (fill TODOs with honest notes, including coding agent usage).

## Extras Implemented

- Company research via Tavily with query disambiguation and cleaner signals.
- Rerun-safe processing (already processed files are skipped).
- Optional market report filters to focus on a dominant domain.
- Optional --refresh-research to rebuild company research for existing job JSON.
- Graceful fallbacks when OpenRouter/Tavily/PDF extraction fail; reports still generate with available data.
- Phase 3 generates cover letter guidance tailored to the posting in the application report.
