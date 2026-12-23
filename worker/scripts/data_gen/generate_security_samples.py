"""Generate inert, non-executing security test fixtures for all malware/exploit guards.

All generated files are 100% harmless dummy fixtures containing only marker bytes/tokens
to verify that Next.js (`fileSecurity.ts`) and Python (`security_scanner.py`) detect
and block every threat category safely.

Usage (from project root or worker/):
    python worker/scripts/data_gen/generate_security_samples.py
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from PIL import Image

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "security_samples"

_MINIMAL_OOXML_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>"
)

_MINIMAL_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="xl/workbook.xml"/>'
    "</Relationships>"
)

_MINIMAL_WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
    "</workbook>"
)

_MINIMAL_WORKBOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
    'Target="worksheets/sheet1.xml"/>'
    "</Relationships>"
)

_MINIMAL_SHEET = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    "<sheetData>"
    '<row r="1"><c r="A1" t="inlineStr"><is><t>Invoice Number</t></is></c></row>'
    "</sheetData>"
    "</worksheet>"
)


def _write_base_xlsx(zf: zipfile.ZipFile, sheet_xml: str = _MINIMAL_SHEET) -> None:
    zf.writestr("[Content_Types].xml", _MINIMAL_OOXML_CONTENT_TYPES)
    zf.writestr("_rels/.rels", _MINIMAL_RELS)
    zf.writestr("xl/workbook.xml", _MINIMAL_WORKBOOK)
    zf.writestr("xl/_rels/workbook.xml.rels", _MINIMAL_WORKBOOK_RELS)
    zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def generate_all(out_dir: Path = DATA_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    # 1. Spoofed EXE header disguised as PDF (blocked at Next.js gateway)
    p1 = out_dir / "sec_01_exe_as_pdf.pdf"
    p1.write_bytes(b"MZ\x90\x00HARMLESS_INERT_TEST_HEADER_NOT_A_REAL_EXECUTABLE")
    created.append(p1)

    # 2. PDF with inert /JavaScript + /OpenAction tokens
    p2 = out_dir / "sec_02_pdf_javascript.pdf"
    p2.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /OpenAction 2 0 R >> endobj\n"
        b"2 0 obj << /S /JavaScript /JS (/* inert test marker */) >> endobj\n"
        b"%%EOF\n"
    )
    created.append(p2)

    # 3. PDF with inert /Launch + /EmbeddedFile tokens
    p3 = out_dir / "sec_03_pdf_launch_embedded.pdf"
    p3.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /AA << /O 2 0 R >> >> endobj\n"
        b"2 0 obj << /Type /Action /S /Launch /EmbeddedFile (inert.txt) >> endobj\n"
        b"%%EOF\n"
    )
    created.append(p3)

    # 4. XLSX with dummy xl/vbaProject.bin macro marker
    p4 = out_dir / "sec_04_xlsx_macro.xlsx"
    with zipfile.ZipFile(p4, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_base_xlsx(zf)
        zf.writestr("xl/vbaProject.bin", b"INERT_VBA_MACRO_MARKER_FOR_TESTING")
    created.append(p4)

    # 5. XLSX with inert XXE DOCTYPE/ENTITY marker inside sheet1.xml
    p5 = out_dir / "sec_05_xlsx_xxe.xlsx"
    xxe_sheet = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE foo [ <!ENTITY harmless "inert_test_entity"> ]>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData/>"
        "</worksheet>"
    )
    with zipfile.ZipFile(p5, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_base_xlsx(zf, sheet_xml=xxe_sheet)
    created.append(p5)

    # 6. XLSX Zip-Bomb (160 MB uncompressed zeroes compressed to ~160 KB)
    p6 = out_dir / "sec_06_xlsx_zip_bomb.xlsx"
    with zipfile.ZipFile(p6, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_base_xlsx(zf)
        zf.writestr("xl/padding_zeroes.bin", b"\x00" * (160 * 1024 * 1024))
    created.append(p6)

    # 6b. XLSX Zip-Slip path traversal entry
    p6b = out_dir / "sec_06b_xlsx_zip_slip.xlsx"
    with zipfile.ZipFile(p6b, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_base_xlsx(zf)
        zf.writestr("../../inert_zip_slip_test.txt", b"inert test")
    created.append(p6b)

    # 7. Legacy .xls OLE2 header with inert _VBA_PROJECT marker
    p7 = out_dir / "sec_07_xls_macro.xls"
    p7.write_bytes(
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        + b"\x00" * 64
        + b"_VBA_PROJECT_INERT_TEST_MARKER"
        + b"\x00" * 64
    )
    created.append(p7)

    # 8. Image Pixel-Bomb (8000 x 6000 = 48M px > 40M MAX_IMAGE_PIXELS)
    p8 = out_dir / "sec_08_image_pixel_bomb.png"
    bomb_img = Image.new("RGB", (8000, 6000), color=(255, 255, 255))
    bomb_img.save(p8, format="PNG")
    created.append(p8)

    # 9. Image Polyglot (valid JPEG + harmless <script> comment tail)
    p9 = out_dir / "sec_09_image_polyglot.jpg"
    buf = io.BytesIO()
    Image.new("RGB", (120, 80), color=(240, 240, 245)).save(buf, format="JPEG")
    p9.write_bytes(buf.getvalue() + b"\n<!-- <script>/* inert polyglot test */</script> -->\n")
    created.append(p9)

    # 10. CSV Formula Injection (harmless string flagged by spreadsheet_processor)
    p10 = out_dir / "sec_10_csv_formula_injection.csv"
    p10.write_text(
        "Invoice Number,Invoice Date,Supplier Name,Customer Name,Currency,Subtotal,Tax,Total\n"
        "INV-SEC-001,2026-11-20,\"=CMD|' /C echo inert_test'!A0\",Apex Retail Holdings Inc.,USD,100.00,8.00,108.00\n",
        encoding="utf-8",
    )
    created.append(p10)

    return created


if __name__ == "__main__":
    files = generate_all()
    print(f"Generated {len(files)} inert security test fixture(s) in: {DATA_DIR}")
    for f in files:
        print(f"  - {f.name} ({f.stat().st_size:,} bytes)")
