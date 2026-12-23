# Evaluation & System Benchmark Report — DocIntel AI

This report summarizes the verified evaluation results from [run_eval.py](../worker/evaluation/run_eval.py) and [report.md](../worker/evaluation/report.md), alongside pipeline architecture behavior and known trade-offs.

---

## 1. Evaluation Setup & Model Configuration

- **Runner:** [run_eval.py](../worker/evaluation/run_eval.py)
- **Ground-Truth Labels:** `worker/data/ground_truth/labels.json` (`17` evaluated files: `13` valid/error-bearing documents + `4` corrupted/spoofed documents)
- **Evaluated Scalar Fields (`SCALAR_FIELDS`):** `invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `currency`, `subtotal`, `tax`, `total` (numeric tolerance `<= 0.02`)
- **Models & Config ([config.py](../worker/config.py)):**
  - **LLM / Vision Model:** `gemini-3.5-flash-lite` (`GEMINI_LLM_MODEL`)
  - **Embedding Model:** `gemini-embedding-001` (`GEMINI_EMBED_MODEL`, `EMBED_DIMENSIONS = 768`)
  - **Demo Guardrails:** `MAX_LLM_PAGES_PER_DOC = 15`, `MAX_EMBED_RECORDS_PER_DOC = 15`
  - **Math Tolerance:** `MATH_TOLERANCE = "0.02"`
  - **Cache & Retry Behavior:** `_extract_for_eval()` checks MongoDB `extractionCache` (keyed by SHA-256 `fileHash`, 7-day TTL `604800`s) before calling Gemini, saves newly extracted `rawRecords` back to `extractionCache`, and wraps Gemini calls in `_call_gemini_with_retry()` (up to 3 attempts with `3s` / `6s` backoff on `503`, `429`, or `UNAVAILABLE`).

---

## 2. Metrics Summary (Verified vs. Unmeasured)

Source: [report.md](../worker/evaluation/report.md) (generated `2026-12-20T09:48:29.684944+00:00`).

| Metric | Measured Value | Status |
| :--- | :--- | :--- |
| **Field-Level Extraction Accuracy** | `72/72` (**100.0%**) | Verified |
| **Valid Document Success Rate** | `13/13` (**100.0%**) | Verified |
| **Corrupted / Malicious Rejection Rate** | `4/4` (**100.0%**) | Verified |
| **Average Processing Time (Eval Corpus)** | **2046 ms** per document | Verified (cache-assisted; see trade-offs) |
| **Cold-Start End-to-End Latency (No Cache)** | — | **Unmeasured / Pending** |
| **Semantic Search Precision / Recall & Latency** | — | **Unmeasured / Pending** |
| **Cross-Verification Precision / Recall** | — | **Unmeasured / Pending** |

---

## 3. Per-Document Breakdown (`worker/evaluation/report.md`)

| File | Category | Expected | Actual | Error Code | Records | Field Match | Time (ms) |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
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

---

## 4. Queue Recovery, Security, Cross-Verification & Trade-Offs

- **Queue & Stale-Job Recovery ([main.py](../worker/main.py), [mongo.py](../worker/db/mongo.py)):**
  - Worker claims jobs atomically via `claim_next_job()` (`find_one_and_update` on `status: "queued"`).
  - On startup, `recover_stale_jobs(older_than_minutes=10)` resets abandoned `"processing"` jobs back to `"queued"`. Failed jobs are marked `"failed"` without automatic retry loops.
- **Defense-in-Depth Security ([fileSecurity.ts](../web/src/lib/fileSecurity.ts), [security_scanner.py](../worker/pipeline/security_scanner.py)):**
  - Next.js rejects disallowed extensions, `0`-byte/`>100 MB` files, `MZ`/`ELF` executables, and magic-byte mismatches before writing inert `storage/uploads/<uuid>.dat`.
  - Python `scan_file()` blocks PDF active objects, `.xlsx` macros/XXE/Zip-Bombs/Zip-Slips, `.xls` VBA macros, `>40 MP` image pixel-bombs, polyglots, and flags CSV formulas.
- **Cross-Verification ([cross_verifier.py](../worker/pipeline/cross_verifier.py)):**
  - Reconciles `pdf_vs_pdf` (flags only newer duplicate, keeping original clean) and `pdf_vs_excel` (flags both sides on mismatch; inserts `missing_counterpart` when a ledger row lacks an uploaded PDF).
- **Known Trade-Offs:**
  - **Cache-Assisted Eval Timings:** Sub-50ms timings on `05_multipage_bundle.pdf` (`10 ms`), `07_receipt_clean.png` (`11 ms`), `08_receipt_noisy_skewed.jpg` (`4 ms`), and `09_multipage_scan.tiff` (`33 ms`) reflect MongoDB `extractionCache` hits from earlier runs rather than cold Gemini/OCR latency.
  - **Free-Tier Demo Caps:** Large PDF bundles and spreadsheets are capped at `15` LLM pages and `15` embedded records (`MAX_LLM_PAGES_PER_DOC`, `MAX_EMBED_RECORDS_PER_DOC`) to stay within Gemini free-tier RPM/RPD limits.
  - **Delete Drift (ChromaDB / Cache):** `DELETE /api/documents/[id]` and `DELETE /api/invoices/[id]` clean MongoDB `embeddings` and reconcile duplicate flags without LLM calls, but do not delete vectors from ChromaDB (`storage/chroma_db`) or clear `extractionCache`.
  - **ID & Error-Code Format Differences:** `documents._id` and `jobs.documentId` are stored as MongoDB `ObjectId`, whereas `invoices.documentId`, `crossVerifications.*DocumentId`, and `embeddings.*Id` store stringified IDs. Gateway vs. worker also use distinct error codes for executables (`MALICIOUS_EXECUTABLE_HEADER` vs. `EXECUTABLE_BLOCKED`) and magic-byte mismatches (`MAGIC_BYTE_MISMATCH` vs. `INVALID_FILE_SIGNATURE`).
