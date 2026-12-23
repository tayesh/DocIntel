"""Streaming multi-page PDF processor powered by PyMuPDF (fitz).

Key design for 1,000-page PDFs:
  - Streams ONE page at a time via a Python generator so RAM stays flat even
    on 1,000+ page bundles.
  - Detects digital text vs. scanned image per page automatically:
      * Digital page (selectable text >= threshold) -> returns text immediately (ms)
      * Scanned page (image-only / sparse text)     -> renders page to PNG bytes for OCR
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import fitz  # PyMuPDF

from worker.pipeline.security_scanner import CorruptedFileError

# If a PDF page has fewer than this many non-whitespace characters, treat it as scanned
DIGITAL_TEXT_MIN_CHARS = 35
SCAN_RENDER_DPI = 220


@dataclass
class PdfPageData:
    page_number: int       # 1-indexed
    total_pages: int
    text: str
    is_scanned: bool
    image_bytes: bytes | None = None


def get_pdf_page_count(file_path: Path) -> int:
    """Open PDF cleanly and return total page count (raises CorruptedFileError if broken)."""
    try:
        with fitz.open(str(file_path)) as doc:
            if doc.is_encrypted:
                raise CorruptedFileError("ENCRYPTED_PDF", "PDF is password-protected / encrypted.")
            count = len(doc)
            if count == 0:
                raise CorruptedFileError("CORRUPTED_FILE", "PDF contains 0 readable pages.")
            return count
    except CorruptedFileError:
        raise
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Failed to open PDF (corrupted or truncated): {exc}") from exc


def stream_pdf_pages(file_path: Path) -> Iterator[PdfPageData]:
    """Yield PdfPageData one page at a time to keep memory usage O(1) for 1,000-page PDFs."""
    try:
        doc = fitz.open(str(file_path))
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Failed to open PDF: {exc}") from exc

    try:
        if doc.is_encrypted:
            raise CorruptedFileError("ENCRYPTED_PDF", "PDF is password-protected / encrypted.")
        total_pages = len(doc)
        if total_pages == 0:
            raise CorruptedFileError("CORRUPTED_FILE", "PDF contains 0 pages.")

        zoom = SCAN_RENDER_DPI / 72.0
        matrix = fitz.Matrix(zoom, zoom)

        for idx in range(total_pages):
            page = doc.load_page(idx)
            raw_text = (page.get_text("text") or "").strip()
            compact_len = len("".join(raw_text.split()))

            if compact_len >= DIGITAL_TEXT_MIN_CHARS:
                yield PdfPageData(
                    page_number=idx + 1,
                    total_pages=total_pages,
                    text=raw_text,
                    is_scanned=False,
                    image_bytes=None,
                )
            else:
                # Scanned / image-only PDF page -> render crisp PNG for OpenCV + OCR
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                yield PdfPageData(
                    page_number=idx + 1,
                    total_pages=total_pages,
                    text=raw_text,
                    is_scanned=True,
                    image_bytes=pix.tobytes("png"),
                )
    except CorruptedFileError:
        raise
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Corrupted stream inside PDF: {exc}") from exc
    finally:
        doc.close()
