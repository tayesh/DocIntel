"""Generate corrupted and spoofed files to test failure handling & security checks.

Produces:
  1. 13_corrupted.pdf               - Valid PDF header followed by truncated garbage bytes
  2. 14_corrupted_image.jpg         - Truncated/broken JPEG stream
  3. 15_corrupted_spreadsheet.xlsx  - Broken ZIP/XLSX container
  4. 16_fake_text_as_pdf.pdf        - Plain text file renamed to .pdf (magic-byte check test)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def generate_all_corrupted(output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Truncated/corrupted PDF
    (output_dir / "13_corrupted.pdf").write_bytes(
        b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\n"
        b"endobj\nCORRUPTED_BINARY_STREAM_\x00\xff\xfe\xfd_EOF_MISSING"
    )

    # 2. Corrupted JPEG (starts with JPEG SOI marker FF D8 FF E0 then breaks)
    (output_dir / "14_corrupted_image.jpg").write_bytes(
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xdb\x00C\x00CORRUPTED_TRUNCATED_IMAGE_PAYLOAD"
    )

    # 3. Corrupted XLSX (starts with PK zip signature then garbage)
    (output_dir / "15_corrupted_spreadsheet.xlsx").write_bytes(
        b"PK\x03\x04\x14\x00\x00\x00\x08\x00BROKEN_ZIP_DIRECTORY_NOT_A_VALID_XLSX"
    )

    # 4. Spoofed file extension (plain text pretending to be PDF)
    (output_dir / "16_fake_text_as_pdf.pdf").write_text(
        "Hello! This is actually a plain text file renamed to .pdf.\n"
        "Your backend magic-byte validation should reject or fail it gracefully.\n",
        encoding="utf-8",
    )

    return {
        "corrupted/13_corrupted.pdf": {
            "category": "corrupted_pdf",
            "purpose": "Corrupted/truncated PDF stream — worker must fail cleanly without crashing",
            "expected_status": "failed",
            "expected_error_type": "CORRUPTED_FILE",
        },
        "corrupted/14_corrupted_image.jpg": {
            "category": "corrupted_image",
            "purpose": "Truncated JPEG image — OCR pipeline must catch and log failure cleanly",
            "expected_status": "failed",
            "expected_error_type": "CORRUPTED_FILE",
        },
        "corrupted/15_corrupted_spreadsheet.xlsx": {
            "category": "corrupted_xlsx",
            "purpose": "Broken XLSX/ZIP file — openpyxl parser must fail gracefully",
            "expected_status": "failed",
            "expected_error_type": "CORRUPTED_FILE",
        },
        "corrupted/16_fake_text_as_pdf.pdf": {
            "category": "spoofed_extension",
            "purpose": "Plain text disguised with .pdf extension — tests magic-byte security validation",
            "expected_status": "failed",
            "expected_error_type": "INVALID_FILE_SIGNATURE",
        },
    }


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "data" / "corrupted"
    generate_all_corrupted(out)
    print(f"Generated corrupted test files in {out}")
