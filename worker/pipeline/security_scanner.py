"""Multi-layer Malware & File Security Guard for uploaded documents.

Protects the host/VM from:
  1. Spoofed file extensions (magic-byte signature mismatch)
  2. PDF active exploits (/JavaScript, /Launch, /OpenAction, /AA, /EmbeddedFile)
  3. Excel (.xlsx) Macros (vbaProject.bin), XXE (<!DOCTYPE / <!ENTITY), and Zip-Bombs
  4. Legacy Excel (.xls) embedded VBA macros
  5. Image decompression bombs (MAX_IMAGE_PIXELS) and polyglot payloads
  6. CSV formula injection (=CMD|, etc.)
  7. Optional Windows Defender scan hook (when ENABLE_DEFENDER_SCAN=true)
"""

from __future__ import annotations

import re
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from worker.config import (
    ENABLE_DEFENDER_SCAN,
    MAX_FILE_SIZE_BYTES,
    MAX_IMAGE_PIXELS,
    MAX_XLSX_UNCOMPRESSED_BYTES,
)

# Enforce Pillow decompression-bomb limit globally
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class SecurityScanError(Exception):
    """Raised when an uploaded file fails a security or malware check."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class CorruptedFileError(Exception):
    """Raised when a file is structurally broken, truncated, or unreadable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class SecurityReport:
    safe: bool
    file_type: str
    checks_passed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    threat_code: str | None = None
    threat_detail: str | None = None


# Dangerous PDF dictionary tokens commonly used in PDF malware/exploits
_PDF_MALWARE_PATTERNS: list[tuple[bytes, str]] = [
    (rb"/JavaScript\b", "Embedded PDF /JavaScript action"),
    (rb"/JS\b", "Embedded PDF /JS script"),
    (rb"/Launch\b", "PDF /Launch external command trigger"),
    (rb"/OpenAction\b", "PDF /OpenAction auto-execution trigger"),
    (rb"/AA\b", "PDF /AA additional automatic action"),
    (rb"/EmbeddedFile\b", "PDF /EmbeddedFile attachment"),
    (rb"/RichMedia\b", "PDF /RichMedia active content"),
    (rb"/XFA\b", "PDF /XFA dynamic form script"),
]

# Signatures for polyglot / embedded executable payloads inside images
_POLYGLOT_PATTERNS: list[tuple[bytes, str]] = [
    (rb"<script\b", "Embedded <script> tag in binary payload"),
    (rb"<\?php", "Embedded PHP script payload"),
    (rb"powershell\s+-", "Embedded PowerShell command"),
]

# Dangerous CSV formula prefixes (excluding normal negative numbers like -15.00)
_CSV_DANGEROUS_FORMULA_RE = re.compile(r"^\s*(=|@|\+(?!\d)|-(?!\d)|cmd\s*\||=cmd)", re.IGNORECASE)


def detect_magic_type(header: bytes, declared_ext: str) -> str | None:
    """Inspect leading magic bytes and return canonical type if valid."""
    ext = declared_ext.lower().lstrip(".")

    if header.startswith(b"%PDF-"):
        return "pdf"
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if header.startswith(b"PK\x03\x04"):
        return "xlsx"
    if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls"

    # CSV has no binary magic header: verify it is valid text without null bytes or PE/ELF headers
    if ext == "csv":
        if header.startswith((b"MZ", b"\x7fELF", b"%PDF-", b"PK\x03\x04")):
            return None
        if b"\x00" in header[:2048]:
            return None
        try:
            header[:2048].decode("utf-8-sig")
            return "csv"
        except UnicodeDecodeError:
            try:
                header[:2048].decode("latin-1")
                return "csv"
            except UnicodeDecodeError:
                return None

    return None


def _normalize_ext(ext: str) -> str:
    ext = ext.lower().lstrip(".")
    if ext == "jpeg":
        return "jpg"
    if ext == "tif":
        return "tiff"
    return ext


def _scan_pdf_security(file_path: Path, report: SecurityReport) -> None:
    raw = file_path.read_bytes()
    for pattern, desc in _PDF_MALWARE_PATTERNS:
        if re.search(pattern, raw):
            raise SecurityScanError(
                "MALICIOUS_PDF_PAYLOAD",
                f"Blocked potentially malicious PDF content: {desc}",
            )
    report.checks_passed.append("pdf_active_content_scan")


def _scan_xlsx_security(file_path: Path, report: SecurityReport) -> None:
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            total_uncompressed = 0
            for info in zf.infolist():
                name_lower = info.filename.lower()
                # Path traversal inside zip
                if ".." in info.filename or info.filename.startswith(("/", "\\")):
                    raise SecurityScanError(
                        "ZIP_SLIP_DETECTED",
                        f"Unsafe archive path detected inside XLSX: {info.filename}",
                    )
                # Macro detection
                if "vbaproject.bin" in name_lower or name_lower.endswith(".vba"):
                    raise SecurityScanError(
                        "EXCEL_MACRO_DETECTED",
                        f"Blocked macro-enabled payload inside spreadsheet: {info.filename}",
                    )
                # Zip-bomb uncompressed size check BEFORE extraction
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
                    raise SecurityScanError(
                        "ZIP_BOMB_DETECTED",
                        (
                            f"Spreadsheet uncompressed size ({total_uncompressed // (1024 * 1024)} MB) "
                            f"exceeds safety cap ({MAX_XLSX_UNCOMPRESSED_BYTES // (1024 * 1024)} MB)."
                        ),
                    )

                # XXE check on XML members
                if name_lower.endswith((".xml", ".rels")):
                    sample = zf.read(info.filename)[:65536]
                    if re.search(rb"<!(DOCTYPE|ENTITY)\b", sample, re.IGNORECASE):
                        raise SecurityScanError(
                            "XXE_PAYLOAD_DETECTED",
                            f"Blocked XXE/DOCTYPE declaration inside {info.filename}",
                        )
    except zipfile.BadZipFile as exc:
        raise CorruptedFileError(
            "CORRUPTED_FILE",
            f"Invalid or corrupted XLSX archive: {exc}",
        ) from exc

    report.checks_passed.extend(["xlsx_zip_bomb_guard", "xlsx_macro_guard", "xlsx_xxe_guard"])


def _scan_xls_security(file_path: Path, report: SecurityReport) -> None:
    raw = file_path.read_bytes()
    # Legacy BIFF .xls files embed VBA macros under _VBA_PROJECT / Macros OLE streams
    if b"_VBA_PROJECT" in raw or b"_\x00V\x00B\x00A\x00_\x00P\x00R\x00O\x00J\x00E\x00C\x00T" in raw:
        raise SecurityScanError(
            "EXCEL_MACRO_DETECTED",
            "Blocked legacy .xls file containing embedded VBA macros.",
        )
    report.checks_passed.append("xls_macro_guard")


def _scan_image_security(file_path: Path, report: SecurityReport) -> None:
    raw = file_path.read_bytes()
    # Polyglot payload check (tail/metadata scripts or embedded PE executable)
    for pattern, desc in _POLYGLOT_PATTERNS:
        if re.search(pattern, raw, re.IGNORECASE):
            raise SecurityScanError("POLYGLOT_PAYLOAD_DETECTED", desc)

    # Decompression bomb check via Pillow header inspection (does not decode full pixels yet)
    try:
        with Image.open(file_path) as img:
            w, h = img.size
            if w * h > MAX_IMAGE_PIXELS:
                raise SecurityScanError(
                    "IMAGE_BOMB_DETECTED",
                    f"Image dimensions ({w}x{h} = {w * h:,} px) exceed safety cap ({MAX_IMAGE_PIXELS:,} px).",
                )
            img.verify()
    except Image.DecompressionBombError as exc:
        raise SecurityScanError("IMAGE_BOMB_DETECTED", f"Decompression bomb detected: {exc}") from exc
    except SecurityScanError:
        raise
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Corrupted or unreadable image file: {exc}") from exc

    report.checks_passed.extend(["image_polyglot_guard", "image_decompression_bomb_guard"])


def _scan_csv_security(file_path: Path, report: SecurityReport) -> None:
    raw = file_path.read_bytes()
    if b"\x00" in raw:
        raise CorruptedFileError("CORRUPTED_FILE", "CSV contains invalid binary null bytes.")
    report.checks_passed.append("csv_text_integrity_check")


def _optional_defender_scan(file_path: Path, report: SecurityReport) -> None:
    if not ENABLE_DEFENDER_SCAN:
        return
    mp_cmd = Path(r"C:\Program Files\Windows Defender\MpCmdRun.exe")
    if not mp_cmd.exists():
        report.warnings.append("Windows Defender CLI not found; skipped AV hook.")
        return
    proc = subprocess.run(
        [str(mp_cmd), "-Scan", "-ScanType", "3", "-File", str(file_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode == 2:
        raise SecurityScanError(
            "AV_MALWARE_DETECTED",
            "Windows Defender flagged this file as containing malware.",
        )
    report.checks_passed.append("windows_defender_av_scan")


def is_csv_formula_injection(value: str) -> bool:
    """Return True if a CSV cell starts with a dangerous Excel formula trigger."""
    return bool(_CSV_DANGEROUS_FORMULA_RE.match(value))


def sanitize_csv_cell(value: str) -> str:
    """Neutralize dangerous formula prefixes when displaying/exporting CSV values."""
    if is_csv_formula_injection(value):
        return f"'{value}"
    return value


def scan_file(file_path: Path, declared_file_type: str) -> SecurityReport:
    """Run all security & malware guards on a stored file before parsing."""
    expected_type = _normalize_ext(declared_file_type)
    report = SecurityReport(safe=False, file_type=expected_type)

    if not file_path.exists():
        raise CorruptedFileError("FILE_NOT_FOUND", f"Uploaded file missing at {file_path}")

    size = file_path.stat().st_size
    if size == 0:
        raise CorruptedFileError("EMPTY_FILE", "Uploaded file is empty (0 bytes).")
    if size > MAX_FILE_SIZE_BYTES:
        raise SecurityScanError(
            "FILE_TOO_LARGE",
            f"File size ({size // (1024 * 1024)} MB) exceeds max allowed ({MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB).",
        )
    report.checks_passed.append("file_size_check")

    with file_path.open("rb") as f:
        header = f.read(4096)

    # Check for Windows/Linux executable binaries immediately
    if header.startswith((b"MZ", b"\x7fELF", b"#!")):
        raise SecurityScanError(
            "EXECUTABLE_BLOCKED",
            "Blocked executable/script binary disguised as a document.",
        )

    detected_type = detect_magic_type(header, expected_type)
    if detected_type is None or detected_type != expected_type:
        raise SecurityScanError(
            "INVALID_FILE_SIGNATURE",
            (
                f"Magic-byte mismatch: file declared as '.{expected_type}', "
                f"but actual signature detected as '{detected_type or 'unknown/invalid'}'."
            ),
        )
    report.checks_passed.append("magic_byte_signature_check")

    # Format-specific deep security checks
    if expected_type == "pdf":
        _scan_pdf_security(file_path, report)
    elif expected_type == "xlsx":
        _scan_xlsx_security(file_path, report)
    elif expected_type == "xls":
        _scan_xls_security(file_path, report)
    elif expected_type in ("jpg", "png", "tiff"):
        _scan_image_security(file_path, report)
    elif expected_type == "csv":
        _scan_csv_security(file_path, report)
    else:
        raise SecurityScanError("UNSUPPORTED_FILE_TYPE", f"Unsupported file type: {expected_type}")

    _optional_defender_scan(file_path, report)
    report.safe = True
    return report
