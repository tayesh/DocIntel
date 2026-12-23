# Evaluation Report — DocIntel AI

Generated: `2026-12-20T09:48:29.684944+00:00`

## Summary Metrics

- **Field-Level Extraction Accuracy:** `72/72` (**100.0%**)
- **Valid Document Success Rate:** `13/13` (**100.0%**)
- **Corrupted / Malicious Rejection Rate:** `4/4` (**100.0%**)
- **Average Processing Time:** **2046 ms** per document

## Per-Document Results

| File | Category | Expected | Actual | Error Code | Records | Field Match | Time (ms) |
|------|----------|----------|--------|------------|---------|-------------|-----------|
| `pdfs/01_clean_invoice.pdf` | digital_pdf | completed | completed | `—` | 1 | 8/8 | 2820 |
| `pdfs/02_math_error_invoice.pdf` | digital_pdf | completed | completed | `—` | 1 | 8/8 | 1225 |
| `pdfs/03_missing_fields_invoice.pdf` | digital_pdf | completed | completed | `—` | 1 | 8/8 | 3465 |
| `pdfs/04_duplicate_invoice_a.pdf` | digital_pdf | completed | completed | `—` | 1 | 8/8 | 18300 |
| `pdfs/04_duplicate_invoice_b.pdf` | digital_pdf | completed | completed | `—` | 1 | 8/8 | 1322 |
| `pdfs/05_multipage_bundle.pdf` | multipage_digital_pdf | completed | completed | `—` | 15 | N/A | 10 |
| `pdfs/06_scanned_invoice.pdf` | scanned_pdf | completed | completed | `—` | 1 | 8/8 | 7489 |
| `images/07_receipt_clean.png` | image_png | completed | completed | `—` | 1 | 8/8 | 11 |
| `images/08_receipt_noisy_skewed.jpg` | image_jpg_noisy | completed | completed | `—` | 1 | 8/8 | 4 |
| `images/09_multipage_scan.tiff` | image_tiff_multipage | completed | completed | `—` | 1 | 8/8 | 33 |
| `spreadsheets/10_invoices_ledger.xlsx` | xlsx_multisheet | completed | completed | `—` | 1002 | N/A | 30 |
| `spreadsheets/11_legacy_vendor_bills.xls` | xls_legacy_multisheet | completed | completed | `—` | 1000 | N/A | 57 |
| `spreadsheets/12_expenses_export.csv` | csv | completed | completed | `—` | 1000 | N/A | 20 |
| `corrupted/13_corrupted.pdf` | corrupted_pdf | failed | failed | `API_OR_PROC_ERROR (CorruptedFileError)` | 0 | N/A | 2 |
| `corrupted/14_corrupted_image.jpg` | corrupted_image | failed | failed | `CORRUPTED_FILE` | 0 | N/A | 0 |
| `corrupted/15_corrupted_spreadsheet.xlsx` | corrupted_xlsx | failed | failed | `CORRUPTED_FILE` | 0 | N/A | 0 |
| `corrupted/16_fake_text_as_pdf.pdf` | spoofed_extension | failed | failed | `INVALID_FILE_SIGNATURE` | 0 | N/A | 0 |
