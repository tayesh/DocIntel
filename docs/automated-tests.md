# Automated Tests & Verification Guide — DocIntel AI

This document catalogs the automated test suites, test fixtures, npm/Python scripts, skip conditions, and known coverage gaps verified directly from the codebase.


---

## 1. Python `pytest` Test Suites (`worker/tests/`)

Test path setup is handled by [conftest.py](../worker/tests/conftest.py), which inserts `PROJECT_ROOT` onto `sys.path` when `pytest` is invoked from `worker/`.  
`pytest>=8.0.0` is configured in [requirements.txt](../worker/requirements.txt).

### 1.1 [test_security_scanner.py](../worker/tests/test_security_scanner.py) (12 test cases)
Tests `scan_file()`, `SecurityScanError`, and `CorruptedFileError` from [security_scanner.py](../worker/pipeline/security_scanner.py):
- `test_clean_pdf_passes_security_scan`: Verifies `pdfs/01_clean_invoice.pdf` passes with `report.safe is True` and `"pdf_active_content_scan"` in `report.checks_passed`.
- `test_fake_text_as_pdf_blocked_by_magic_bytes`: Verifies `corrupted/16_fake_text_as_pdf.pdf` raises `SecurityScanError` (`INVALID_FILE_SIGNATURE`).
- `test_spoofed_executable_header_blocked`: Verifies an `MZ\x90\x00` payload with `.pdf` extension raises `SecurityScanError` (`EXECUTABLE_BLOCKED`).
- `test_pdf_active_payloads_blocked` (2 parametrized cases): Verifies PDFs containing `/OpenAction`/`/JavaScript` and `/Launch`/`/EmbeddedFile` raise `SecurityScanError` (`MALICIOUS_PDF_PAYLOAD`).
- `test_xlsx_macro_blocked`: Verifies `.xlsx` containing `xl/vbaProject.bin` raises `SecurityScanError` (`EXCEL_MACRO_DETECTED`).
- `test_xlsx_xxe_blocked`: Verifies `.xlsx` with `<!DOCTYPE` / `<!ENTITY` in `xl/worksheets/sheet1.xml` raises `SecurityScanError` (`XXE_PAYLOAD_DETECTED`).
- `test_xlsx_zip_slip_blocked`: Verifies `.xlsx` with `../../escape.txt` archive path raises `SecurityScanError` (`ZIP_SLIP_DETECTED`).
- `test_xlsx_zip_bomb_blocked`: Verifies `.xlsx` with `160 MB` uncompressed entry raises `SecurityScanError` (`ZIP_BOMB_DETECTED`).
- `test_legacy_xls_macro_blocked`: Verifies OLE2 `.xls` containing `_VBA_PROJECT` raises `SecurityScanError` (`EXCEL_MACRO_DETECTED`).
- `test_image_pixel_bomb_blocked`: Verifies `8000x6000` (`48,000,000` px > `40,000,000` px `MAX_IMAGE_PIXELS`) PNG raises `SecurityScanError` (`IMAGE_BOMB_DETECTED`).
- `test_image_polyglot_blocked`: Verifies JPEG with appended `<script>/* inert */</script>` raises `SecurityScanError` (`POLYGLOT_PAYLOAD_DETECTED`).
- `test_empty_file_rejected`: Verifies `0`-byte `.pdf` raises `CorruptedFileError` (`EMPTY_FILE`).

### 1.2 [test_document_processors.py](../worker/tests/test_document_processors.py) (11 test cases)
Tests streaming PDF parsing, OpenCV + RapidOCR, multi-sheet spreadsheets, and corrupted files:
- `test_digital_pdf_streaming`: Verifies `get_pdf_page_count()` and `stream_pdf_pages()` on `pdfs/01_clean_invoice.pdf` (`is_scanned is False`, expected invoice/supplier text).
- `test_multipage_pdf_streaming_count`: Verifies `pdfs/05_multipage_bundle.pdf` has `>= 10` pages and streams pages sequentially (`page_number` 1, 2).
- `test_scanned_pdf_detected_and_ocr_works`: Verifies `pdfs/06_scanned_invoice.pdf` is detected as `is_scanned is True` with `image_bytes`.
- `test_clean_and_noisy_images_ocr`: Verifies `process_image_file()` extracts text from `images/07_receipt_clean.png` and `images/08_receipt_noisy_skewed.jpg`.
- `test_multipage_tiff_ocr`: Verifies `process_image_file()` extracts `>= 2` pages from `images/09_multipage_scan.tiff` with matching `total_pages`.
- `test_xlsx_multisheet_and_line_items_merge`: Verifies `process_spreadsheet_file()` on `spreadsheets/10_invoices_ledger.xlsx` parses `Invoices_Summary`, merges `Line_Items_Detail` (3 items on `INV-2026-1001`, total `1620.0`), and skips `Notes_And_Summary`.
- `test_legacy_xls_parsing`: Verifies `spreadsheets/11_legacy_vendor_bills.xls` parses `Vendor_Bills` and skips `FX_Reference`.
- `test_csv_parsing_captures_invalid_numeric_values`: Verifies `spreadsheets/12_expenses_export.csv` captures non-numeric cells in `invalid_numeric_fields`.
- `test_corrupted_files_raise_clean_error` (3 parametrized cases): Verifies `corrupted/13_corrupted.pdf`, `corrupted/14_corrupted_image.jpg`, and `corrupted/15_corrupted_spreadsheet.xlsx` raise clean errors.

### 1.3 [test_ai_extractor.py](../worker/tests/test_ai_extractor.py) (1 test case)
- `test_fast_extract_does_not_confuse_tax_invoice_header_with_tax_line`: Verifies `try_structured_fast_extract()` in [ai_extractor.py](../worker/pipeline/ai_extractor.py) parses `BUNDLE-2026-0001` (`subtotal=340.00`, `tax=27.20`, `total=367.20`, 2 line items) without mistaking `TAX INVOICE` for the `Tax:` line.

### 1.4 [test_validator_and_cross_verify.py](../worker/tests/test_validator_and_cross_verify.py) (4 test cases)
- `test_valid_invoice_passes_all_checks`: Verifies `validate_single_invoice()` returns `[]` for a valid invoice.
- `test_math_errors_impossible_date_and_negative_tax`: Verifies `validate_single_invoice()` flags `INVALID_INVOICE_DATE` (`2026-02-30`), `INVALID_NEGATIVE_TAX`, `LINE_ITEM_CALC_ERROR`, `LINE_ITEMS_SUBTOTAL_MISMATCH`, and `TOTAL_MISMATCH`.
- `test_tier2_intra_document_dedup_keeps_first_as_original`: Verifies `validate_and_deduplicate_batch()` keeps page 1 clean (`needsReview is False`) and flags page 2 with `DUPLICATE_INVOICE_DETECTED`.
- `test_cross_verifier_flags_only_newer_pdf_on_conflict`: Verifies `build_cross_verifications()` emits `pdf_vs_pdf` `mismatch` and flags only `inv_b` with `relatedDocumentId == "doc_a"`, leaving original `inv_a` clean.

### 1.5 [test_api_endpoints.py](../worker/tests/test_api_endpoints.py) (2 test cases)
Live HTTP smoke tests against `http://localhost:3000`:
- `test_stats_and_documents_endpoints`: Verifies `GET /api/stats` (`documents`, `invoices`) and `GET /api/documents` (`documents`).
- `test_records_and_cross_verify_endpoints`: Verifies `GET /api/records?page=1&pageSize=10` (`counts`, `pagination`) and `GET /api/cross-verify?page=1&pageSize=10` (`items`, `summary`).
- **Skip condition:** `pytestmark = pytest.mark.skipif(not _server_is_up(), reason="Next.js server not running on localhost:3000")`, where `_server_is_up()` probes `GET http://localhost:3000/api/stats` (note: there is **no `/api/health` route**; `/api/stats` acts as the liveness probe).

---

## 2. Test Fixtures & Generators

- **`worker/data/` Corpus:**
  - `pdfs/`: `01_clean_invoice.pdf` through `06_scanned_invoice.pdf` (includes `04_duplicate_invoice_a.pdf`/`b.pdf` and `05_multipage_bundle.pdf`).
  - `images/`: `07_receipt_clean.png`, `08_receipt_noisy_skewed.jpg`, `09_multipage_scan.tiff`.
  - `spreadsheets/`: `10_invoices_ledger.xlsx`, `11_legacy_vendor_bills.xls`, `12_expenses_export.csv`.
  - `corrupted/`: `13_corrupted.pdf`, `14_corrupted_image.jpg`, `15_corrupted_spreadsheet.xlsx`, `16_fake_text_as_pdf.pdf`.
  - `ground_truth/labels.json`: Ground-truth expectations for `worker/evaluation/run_eval.py`.
- **Inert Security Fixture Generator ([generate_security_samples.py](../worker/scripts/data_gen/generate_security_samples.py)):**
  - Generates 11 harmless, non-executing fixtures in `worker/data/security_samples/`:
    `sec_01_exe_as_pdf.pdf`, `sec_02_pdf_javascript.pdf`, `sec_03_pdf_launch_embedded.pdf`, `sec_04_xlsx_macro.xlsx`, `sec_05_xlsx_xxe.xlsx`, `sec_06_xlsx_zip_bomb.xlsx`, `sec_06b_xlsx_zip_slip.xlsx`, `sec_07_xls_macro.xls`, `sec_08_image_pixel_bomb.png`, `sec_09_image_polyglot.jpg`, `sec_10_csv_formula_injection.csv`.

---

## 3. Web Package Scripts ([package.json](../web/package.json))

| Script | Command | Purpose |
| :--- | :--- | :--- |
| `dev` | `next dev` | Start Next.js development server (`localhost:3000`) |
| `build` | `next build` | Production Next.js build |
| `start` | `next start` | Run production Next.js server |
| `typecheck` | `tsc --noEmit` | Static TypeScript verification |

*(No `jest`, `vitest`, or `playwright` test runner is configured in `web/package.json`.)*

---

## 4. Exact Run Commands

### Python Suite (`worker/` with `.venv` active)
```bash
cd worker
pytest tests -v
```
*(In the latest recorded run in this project, all **31 collected items** passed in `17.37s` with Next.js running on `localhost:3000`; when Next.js is stopped, the 2 tests in `test_api_endpoints.py` are skipped automatically.)*

### Security Fixture Generation
```bash
cd worker
python scripts/data_gen/generate_security_samples.py
```

### Next.js TypeScript Check (`web/`)
```bash
cd web
npm run typecheck
```

---

## 5. Known Automated Test Coverage Gaps

- **Next.js Gateway Security ([fileSecurity.ts](../web/src/lib/fileSecurity.ts)):** `validateUploadedBuffer()` and `saveInertUpload()` (`MALICIOUS_EXECUTABLE_HEADER`, `MAGIC_BYTE_MISMATCH`, `FILE_TOO_LARGE`, `EMPTY_FILE`, `.dat` storage) have no automated Jest/Vitest unit tests.
- **API Mutation & Reconciliation Side Effects:**
  - `POST /api/documents`, `POST /api/documents/[id]/reprocess`, `PATCH /api/invoices/[id]`, `DELETE /api/invoices/[id]`, and `DELETE /api/documents/[id]` (including zero-LLM duplicate promotion and `flaggedCount` recomputation) are not covered by automated tests.
  - `GET /api/documents/stream` (SSE) and `GET/POST /api/search` (semantic search) have no automated tests.
- **ChromaDB & `extractionCache` Cleanup:** Deleting a document (`DELETE /api/documents/[id]`) or invoice (`DELETE /api/invoices/[id]`) removes MongoDB `embeddings` records, but does not prune ChromaDB (`storage/chroma_db`) or `extractionCache`; this behavior is not asserted by automated tests.
- **Worker Queue Loop (`worker/main.py`):** `claim_next_job()`, `recover_stale_jobs()`, `complete_job()`, and `fail_job()` in [mongo.py](../worker/db/mongo.py) do not have dedicated unit/integration tests.
