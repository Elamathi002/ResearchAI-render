import io
import logging
from pathlib import Path
import re
import shutil
from typing import Any

import pymupdf

from backend.core.config import get_settings

logger = logging.getLogger(__name__)


class PDFProcessingError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


SECTION_PATTERNS = [
    ("abstract", re.compile(r"^\s*(?:abstract|summary)\s*$", re.IGNORECASE)),
    ("keywords", re.compile(r"^\s*(?:keywords|index terms)\s*:?\s*$", re.IGNORECASE)),
    ("introduction", re.compile(r"^\s*(?:\d+\.?\s*)?introduction\s*$", re.IGNORECASE)),
    (
        "literature_review",
        re.compile(r"^\s*(?:\d+\.?\s*)?(?:related work|literature review|background)\s*$", re.IGNORECASE),
    ),
    (
        "methodology",
        re.compile(r"^\s*(?:\d+\.?\s*)?(?:methodology|methods|materials and methods|approach|proposed method)\s*$", re.IGNORECASE),
    ),
    (
        "results",
        re.compile(r"^\s*(?:\d+\.?\s*)?(?:results|experimental results|experiments|evaluation)\s*$", re.IGNORECASE),
    ),
    ("discussion", re.compile(r"^\s*(?:\d+\.?\s*)?discussion\s*$", re.IGNORECASE)),
    (
        "conclusion",
        re.compile(r"^\s*(?:\d+\.?\s*)?(?:conclusion|conclusions|future work|summary and conclusions)\s*$", re.IGNORECASE),
    ),
    ("references", re.compile(r"^\s*(?:references|bibliography)\s*$", re.IGNORECASE)),
]


def is_ocr_available() -> bool:
    """Return True if both the Tesseract binary and Python bindings are available."""
    if not shutil.which("tesseract"):
        return False
    try:
        import pytesseract  # type: ignore[import-not-found]  # noqa: F401
        from PIL import Image  # type: ignore[import-not-found]  # noqa: F401
        return True
    except ImportError:
        return False


def _ocr_page(page: Any, *, dpi: int = 200, lang: str = "eng") -> str:
    import pytesseract  # type: ignore[import-not-found]
    from PIL import Image  # type: ignore[import-not-found]

    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    try:
        return (pytesseract.image_to_string(img, lang=lang) or "").strip()
    finally:
        img.close()


def validate_pdf_bytes(data: bytes) -> None:
    if not data or len(data) < 16:
        raise PDFProcessingError("Uploaded file is empty or too small to be a valid PDF.")
    if not data[:1024].lstrip().startswith(b"%PDF-"):
        raise PDFProcessingError("Invalid file signature. Only genuine PDF documents are allowed.")


def _extract_sections(full_text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current_section = "preamble"
    sections[current_section] = []

    for line in full_text.splitlines():
        stripped = line.strip()
        matched_section = None
        if 2 <= len(stripped) <= 72:
            for sec_name, pattern in SECTION_PATTERNS:
                if pattern.match(stripped):
                    matched_section = sec_name
                    break
        if matched_section:
            current_section = matched_section
            sections.setdefault(current_section, [])
        else:
            sections.setdefault(current_section, []).append(line)

    return {
        key: "\n".join(lines).strip()
        for key, lines in sections.items()
        if "\n".join(lines).strip()
    }


def extract_pdf_content(pdf_path: Path) -> dict[str, Any]:
    settings = get_settings()
    try:
        doc = pymupdf.open(pdf_path)
    except Exception as exc:
        raise PDFProcessingError("Unable to open PDF. The file may be corrupted or encrypted.") from exc

    try:
        if doc.is_encrypted:
            raise PDFProcessingError("Encrypted PDFs are not supported. Upload an unlocked PDF.")
        page_count = doc.page_count
        if page_count == 0:
            raise PDFProcessingError("The uploaded PDF contains zero pages.")

        meta = doc.metadata or {}
        pages: list[dict[str, Any]] = []
        full_text_parts: list[str] = []
        total_chars = 0

        for idx in range(page_count):
            page = doc.load_page(idx)
            text = (page.get_text("text") or "").strip()
            total_chars += len(text)
            pages.append({"page": idx + 1, "text": text})
            if text:
                full_text_parts.append(f"[Page {idx + 1}]\n{text}")

        ocr_applied = False
        if total_chars < 60 and settings.ocr_enabled and is_ocr_available():
            ocr_pages: list[dict[str, Any]] = []
            ocr_parts: list[str] = []
            ocr_chars = 0
            for idx in range(page_count):
                try:
                    page_text = _ocr_page(
                        doc.load_page(idx),
                        dpi=settings.ocr_dpi,
                        lang=settings.ocr_language,
                    )
                except Exception as exc:
                    logger.warning("OCR failed on page %d of %s: %s", idx + 1, pdf_path.name, exc)
                    page_text = pages[idx]["text"]
                ocr_chars += len(page_text)
                ocr_pages.append({"page": idx + 1, "text": page_text})
                if page_text:
                    ocr_parts.append(f"[Page {idx + 1}]\n{page_text}")
            if ocr_chars > total_chars:
                pages = ocr_pages
                full_text_parts = ocr_parts
                total_chars = ocr_chars
                ocr_applied = True

        full_text = "\n\n".join(full_text_parts).strip()
        is_scanned = total_chars < 60
        sections = _extract_sections(full_text) if full_text else {}

        # Derive fallback title from first non-empty line if PDF metadata title is missing
        raw_title = (meta.get("title") or "").strip()
        if not raw_title and pages and pages[0]["text"]:
            first_lines = [ln.strip() for ln in pages[0]["text"].splitlines() if ln.strip()]
            if first_lines:
                raw_title = first_lines[0][:250]

        authors_raw = (meta.get("author") or "").strip()
        authors = [a.strip() for a in re.split(r"[,;]+", authors_raw) if a.strip()] if authors_raw else []
        keywords_raw = (meta.get("keywords") or "").strip()
        keywords = [k.strip() for k in re.split(r"[,;]+", keywords_raw) if k.strip()] if keywords_raw else []

        doi_match = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", full_text[:6000])
        year_match = re.search(r"\b(19\d{2}|20[0-3]\d)\b", (meta.get("creationDate") or "") + " " + full_text[:2500])

        return {
            "page_count": page_count,
            "is_scanned": is_scanned,
            "ocr_applied": ocr_applied,
            "title": raw_title or pdf_path.stem,
            "authors": authors,
            "abstract": sections.get("abstract"),
            "keywords": keywords,
            "sections": sections,
            "pages": pages,
            "extracted_text": full_text,
            "doi": doi_match.group(0) if doi_match else None,
            "year": int(year_match.group(0)) if year_match else None,
        }
    finally:
        doc.close()


def chunk_pages(
    pages: list[dict[str, Any]],
    *,
    chunk_size: int = 1000,
    overlap: int = 180,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    chunk_index = 0
    for page_obj in pages:
        page_num = page_obj["page"]
        text = (page_obj.get("text") or "").strip()
        if not text:
            continue
        start = 0
        text_len = len(text)
        while start < text_len:
            end = min(text_len, start + chunk_size)
            piece = text[start:end].strip()
            if piece:
                chunks.append(
                    {
                        "chunk_index": chunk_index,
                        "page": page_num,
                        "text": piece,
                    }
                )
                chunk_index += 1
            if end >= text_len:
                break
            start = max(start + 1, end - overlap)
    return chunks
