import logging
from pathlib import Path
from pypdf import PdfReader

logger = logging.getLogger(__name__)


def read_pdf_text(pdf_path: Path) -> str:
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        logger.warning("Failed to read PDF %s: %s", pdf_path.name, exc)
        return ""
    parts = []

    for idx, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            logger.warning("Failed to extract text from %s page %s: %s", pdf_path.name, idx + 1, exc)
            continue
        if text.strip():
            parts.append(text)

    return "\n\n".join(parts).strip()
