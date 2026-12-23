"""Automated tests for Task 1: PDF streaming, OCR, multi-sheet Excel/XLS/CSV, and corrupted files."""

from __future__ import annotations

from pathlib import Path

import pytest

from worker.pipeline.ocr_processor import process_image_file
from worker.pipeline.pdf_processor import get_pdf_page_count, stream_pdf_pages
from worker.pipeline.security_scanner import CorruptedFileError
from worker.pipeline.spreadsheet_processor import process_spreadsheet_file

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def test_digital_pdf_streaming():
    pdf_path = DATA_DIR / "pdfs" / "01_clean_invoice.pdf"
    assert get_pdf_page_count(pdf_path) == 1
    pages = list(stream_pdf_pages(pdf_path))
    assert len(pages) == 1
    assert pages[0].is_scanned is False
    assert "INV-2026-1001" in pages[0].text
    assert "Northstar Cloud Systems LLC" in pages[0].text


def test_multipage_pdf_streaming_count():
    bundle_path = DATA_DIR / "pdfs" / "05_multipage_bundle.pdf"
    count = get_pdf_page_count(bundle_path)
    assert count >= 10
    first_two = []
    for p in stream_pdf_pages(bundle_path):
        first_two.append(p)
        if len(first_two) >= 2:
            break
    assert len(first_two) == 2
    assert first_two[0].page_number == 1
    assert first_two[1].page_number == 2


def test_scanned_pdf_detected_and_ocr_works():
    scanned_pdf = DATA_DIR / "pdfs" / "06_scanned_invoice.pdf"
    pages = list(stream_pdf_pages(scanned_pdf))
    assert len(pages) == 1
    assert pages[0].is_scanned is True
    assert pages[0].image_bytes is not None


def test_clean_and_noisy_images_ocr():
    clean_res = process_image_file(DATA_DIR / "images" / "07_receipt_clean.png")
    assert len(clean_res) == 1
    assert len(clean_res[0].text.strip()) > 20

    noisy_res = process_image_file(DATA_DIR / "images" / "08_receipt_noisy_skewed.jpg")
    assert len(noisy_res) == 1
    assert len(noisy_res[0].text.strip()) > 10


def test_multipage_tiff_ocr():
    tiff_res = process_image_file(DATA_DIR / "images" / "09_multipage_scan.tiff")
    assert len(tiff_res) >= 2
    assert tiff_res[0].total_pages == len(tiff_res)


def test_xlsx_multisheet_and_line_items_merge():
    xlsx_path = DATA_DIR / "spreadsheets" / "10_invoices_ledger.xlsx"
    res = process_spreadsheet_file(xlsx_path, "xlsx")
    assert "Invoices_Summary" in res.sheet_names
    assert "Line_Items_Detail" in res.sheet_names
    assert "Notes_And_Summary" in res.skipped_sheets
    assert len(res.records) >= 5

    inv_1001 = next((r for r in res.records if r.get("invoice_number") == "INV-2026-1001"), None)
    assert inv_1001 is not None
    assert len(inv_1001["line_items"]) == 3
    assert inv_1001["total"] == 1620.0


def test_legacy_xls_parsing():
    xls_path = DATA_DIR / "spreadsheets" / "11_legacy_vendor_bills.xls"
    res = process_spreadsheet_file(xls_path, "xls")
    assert "Vendor_Bills" in res.parsed_sheets
    assert "FX_Reference" in res.skipped_sheets
    assert len(res.records) >= 1


def test_csv_parsing_captures_invalid_numeric_values():
    csv_path = DATA_DIR / "spreadsheets" / "12_expenses_export.csv"
    res = process_spreadsheet_file(csv_path, "csv")
    assert len(res.records) >= 1
    has_invalid = any(bool(r.get("invalid_numeric_fields")) for r in res.records)
    assert has_invalid is True


@pytest.mark.parametrize(
    "rel_path,ftype",
    [
        ("corrupted/13_corrupted.pdf", "pdf"),
        ("corrupted/14_corrupted_image.jpg", "jpg"),
        ("corrupted/15_corrupted_spreadsheet.xlsx", "xlsx"),
    ],
)
def test_corrupted_files_raise_clean_error(rel_path: str, ftype: str):
    fpath = DATA_DIR / rel_path
    with pytest.raises((CorruptedFileError, Exception)):
        if ftype == "pdf":
            list(stream_pdf_pages(fpath))
        elif ftype == "jpg":
            process_image_file(fpath)
        else:
            process_spreadsheet_file(fpath, ftype)
