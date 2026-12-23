# Manual Testing Checklist — DocIntel AI

## 0. Pre-Flight: Verify MongoDB & Start Services

MongoDB is a separate database server—**Next.js does not start MongoDB automatically**. Before starting the app:

1. Check if MongoDB is listening on port `27017`:
   ```bat
   netstat -ano | findstr :27017
   ```
   Or check the Windows Service:
   ```bat
   sc query MongoDB
   ```
2. If it is not running (`STOPPED`), start it in an **Administrator Command Prompt**:
   ```bat
   net start MongoDB
   ```
   *(If you installed MongoDB without the Windows Service, run `mongod --dbpath "C:\data\db"` in a separate terminal.)*

3. Ensure `.env` exists at the project root with your `GEMINI_API_KEY`.
4. Start the two app terminals from `T:\Projects\FreeLance\Job Tasks`:
   - **Terminal 1 (Next.js UI + REST API):**
     ```bat
     cd web
     npm run dev
     ```
     Open `http://localhost:3000`
   - **Terminal 2 (Python Background Worker):**
     ```bat
     worker\.venv\Scripts\python.exe -m worker.main
     ```

---

## Phase A — Digital & Scanned PDFs (`worker\data\pdfs\`)

- [ ] **1. Clean Digital PDF (`01_clean_invoice.pdf`)**
  - Watch the live upload bar (`0% -> 100%`) and live SSE worker progress bar (`queued -> security_scan -> extracting -> completed`).
  - Open **Inspect**: verify the PDF preview loads on the left, all fields (`invoiceNumber`, `supplierName`, `customerName`, `subtotal`, `tax`, `total`, `lineItems`) are extracted accurately, and it shows **"All deterministic validation checks passed."**
- [ ] **2. Math Error PDF (`02_math_error_invoice.pdf`)**
  - Verify status is `completed` with **`needs review`** badge.
  - Open **Inspect**: verify red validation errors appear (`LINE_ITEM_MATH_MISMATCH` / `SUBTOTAL_MISMATCH` / `TOTAL_MISMATCH`).
  - **Manual Correction:** Fix the incorrect number(s) in the right-hand form and click **Save & Re-Validate**. Confirm the red error clears, `Manual Correction Audit Trail` records old → new values, and the Dashboard `flagged` count updates.
- [ ] **3. Missing Fields PDF (`03_missing_fields_invoice.pdf`)**
  - Verify Gemini did **not** invent missing values (fields remain blank/`null`), and the validator flagged `MISSING_*` errors.
- [ ] **4. PDF ↔ PDF Duplicate & Conflict (`04_duplicate_invoice_a.pdf` & `04_duplicate_invoice_b.pdf`)**
  - Verify Tier 3 deduplication flags the duplicate invoice.
  - Open **Cross-Verify** (`/cross-verify`): filter by `PDF ↔ PDF` and confirm it reports the duplicate/conflict with source & target links.
- [ ] **5. Multi-Page PDF Bundle (`05_multipage_bundle.pdf`)**
  - Watch the live progress bar count pages (`current / total`, remaining, ETA).
  - Open **Inspect**: use the **record dropdown** on the right pane to switch between extracted pages/invoices.
- [ ] **6. Scanned PDF (`06_scanned_invoice.pdf`)**
  - Verify the worker routes it through OpenCV + RapidOCR (check Terminal 2 logs) and extracts structured JSON cleanly.

---

## Phase B — Images & Multi-Page Scans (`worker\data\images\`)

- [ ] **7. Clean Receipt Image (`07_receipt_clean.png`)**
  - Open **Inspect**: verify the image preview renders on the left and fields are extracted on the right.
- [ ] **8. Noisy / Skewed Receipt Image (`08_receipt_noisy_skewed.jpg`)**
  - Verify OpenCV deskew/denoise + OCR (or Gemini Vision fallback if confidence is low) extracts the receipt without crashing.
- [ ] **9. Multi-Page TIFF Scan (`09_multipage_scan.tiff`)**
  - Verify multi-page TIFF handling combines all pages cleanly into one invoice record with its line items.

---

## Phase C — Spreadsheets & PDF ↔ Excel Cross-Verification (`worker\data\spreadsheets\`)

- [ ] **10. Modern Excel (`10_invoices_ledger.xlsx`)**
  - Verify multi-sheet parsing (check sheet names on Dashboard/Inspect) and row-level validation.
  - Open **Cross-Verify** (`/cross-verify`): filter by `PDF ↔ Excel` and verify it reconciles spreadsheet rows against the PDFs uploaded in Phase A (`matched`, `mismatch`, or `missing_counterpart`).
- [ ] **11. Legacy Excel (`11_legacy_vendor_bills.xls`)**
  - Verify `xlrd` parses legacy `.xls` cleanly and flags any invalid/missing cells.
- [ ] **12. CSV Export (`12_expenses_export.csv`)**
  - Verify CSV parsing catches invalid numeric strings (like `N/A`, `TBD`), impossible dates, or negative amounts.

---

## Phase D — Security Guard & Corrupted Files (`worker\data\corrupted\`)

- [ ] **13. Corrupted Files & Fake Extension** (upload all 4 together: `13_corrupted.pdf`, `14_corrupted_image.jpg`, `15_corrupted_spreadsheet.xlsx`, `16_fake_text_as_pdf.pdf`)
  - `16_fake_text_as_pdf.pdf` is **blocked immediately at the Next.js security gateway** (`MAGIC_BYTE_MISMATCH`) without saving to disk.
  - `13_corrupted.pdf`, `14_corrupted_image.jpg`, and `15_corrupted_spreadsheet.xlsx` are caught cleanly by the Python worker and marked **`failed`** with clear error codes—without crashing Terminal 2.
  - Test **Reprocess** on a failed or completed document from the Dashboard/Inspector.

---

## Phase E — Tier 1 File Duplicate & Search (`/search`)

- [ ] **14. Tier 1 Whole-File Duplicate**
  - Re-upload `01_clean_invoice.pdf`.
  - Open **Inspect**: verify the **Processing Warnings** banner notes the SHA-256 exact file duplicate.
- [ ] **15. Search Modes (`/search`)**
  - **Keyword mode:** Search an exact invoice number (e.g., `INV-`) or supplier name.
  - **Semantic mode:** Search by meaning (e.g., `"cloud server hosting"` or `"coffee and snacks"`).
  - **Hybrid mode + Filters:** Combine a query with `Needs Review Only` and `Source Type` (`PDF`, `XLSX`, `Image`).
