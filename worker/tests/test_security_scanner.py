"""Automated security & malware guard tests (inert fixtures, zero real malware)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from worker.pipeline.security_scanner import CorruptedFileError, SecurityScanError, scan_file

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def test_clean_pdf_passes_security_scan():
    clean_pdf = DATA_DIR / "pdfs" / "01_clean_invoice.pdf"
    report = scan_file(clean_pdf, "pdf")
    assert report.safe is True
    assert "pdf_active_content_scan" in report.checks_passed


def test_fake_text_as_pdf_blocked_by_magic_bytes():
    fake_pdf = DATA_DIR / "corrupted" / "16_fake_text_as_pdf.pdf"
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(fake_pdf, "pdf")
    assert exc_info.value.code == "INVALID_FILE_SIGNATURE"


def test_spoofed_executable_header_blocked(tmp_path: Path):
    f = tmp_path / "spoof.pdf"
    f.write_bytes(b"MZ\x90\x00HARMLESS_INERT_HEADER")
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "pdf")
    assert exc_info.value.code == "EXECUTABLE_BLOCKED"


@pytest.mark.parametrize(
    "payload",
    [
        b"%PDF-1.4\n1 0 obj << /OpenAction 2 0 R /JavaScript (alert) >> endobj\n",
        b"%PDF-1.4\n1 0 obj << /S /Launch /EmbeddedFile (x.txt) >> endobj\n",
    ],
)
def test_pdf_active_payloads_blocked(tmp_path: Path, payload: bytes):
    f = tmp_path / "active.pdf"
    f.write_bytes(payload)
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "pdf")
    assert exc_info.value.code == "MALICIOUS_PDF_PAYLOAD"


def _make_minimal_xlsx(path: Path, extra_entries: dict[str, bytes] | None = None, sheet_xml: str | None = None):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("_rels/.rels", "<Relationships/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml or "<worksheet><sheetData/></worksheet>")
        for k, v in (extra_entries or {}).items():
            zf.writestr(k, v)


def test_xlsx_macro_blocked(tmp_path: Path):
    f = tmp_path / "macro.xlsx"
    _make_minimal_xlsx(f, extra_entries={"xl/vbaProject.bin": b"DUMMY_VBA"})
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "xlsx")
    assert exc_info.value.code == "EXCEL_MACRO_DETECTED"


def test_xlsx_xxe_blocked(tmp_path: Path):
    f = tmp_path / "xxe.xlsx"
    _make_minimal_xlsx(f, sheet_xml='<!DOCTYPE foo [ <!ENTITY x "y"> ]><worksheet/>')
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "xlsx")
    assert exc_info.value.code == "XXE_PAYLOAD_DETECTED"


def test_xlsx_zip_slip_blocked(tmp_path: Path):
    f = tmp_path / "slip.xlsx"
    _make_minimal_xlsx(f, extra_entries={"../../escape.txt": b"test"})
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "xlsx")
    assert exc_info.value.code == "ZIP_SLIP_DETECTED"


def test_xlsx_zip_bomb_blocked(tmp_path: Path):
    f = tmp_path / "bomb.xlsx"
    _make_minimal_xlsx(f, extra_entries={"xl/pad.bin": b"\x00" * (160 * 1024 * 1024)})
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "xlsx")
    assert exc_info.value.code == "ZIP_BOMB_DETECTED"


def test_legacy_xls_macro_blocked(tmp_path: Path):
    f = tmp_path / "legacy_macro.xls"
    f.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 16 + b"_VBA_PROJECT")
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "xls")
    assert exc_info.value.code == "EXCEL_MACRO_DETECTED"


def test_image_pixel_bomb_blocked(tmp_path: Path):
    f = tmp_path / "pixel_bomb.png"
    Image.new("RGB", (8000, 6000), color=(255, 255, 255)).save(f, format="PNG")
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "png")
    assert exc_info.value.code == "IMAGE_BOMB_DETECTED"


def test_image_polyglot_blocked(tmp_path: Path):
    f = tmp_path / "polyglot.jpg"
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(200, 200, 200)).save(buf, format="JPEG")
    f.write_bytes(buf.getvalue() + b"\n<script>/* inert */</script>")
    with pytest.raises(SecurityScanError) as exc_info:
        scan_file(f, "jpg")
    assert exc_info.value.code == "POLYGLOT_PAYLOAD_DETECTED"


def test_empty_file_rejected(tmp_path: Path):
    f = tmp_path / "empty.pdf"
    f.write_bytes(b"")
    with pytest.raises(CorruptedFileError) as exc_info:
        scan_file(f, "pdf")
    assert exc_info.value.code == "EMPTY_FILE"
