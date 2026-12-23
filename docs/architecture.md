# System Architecture, Processing Pipelines & Database Schema

## 1. High-Level System Architecture

![High-Level System Architecture](diagrams/Overview.png)

---

## 2. Detailed Pipeline Stages

### Stage 1 — Gateway Upload & Multi-Layer Malware / Security Guard

Every uploaded file passes through **two independent security gates**—first in Next.js before a single byte touches disk, and again in the Python worker before any parser opens the file.

![Stage 1 — Gateway Upload & Security Guard](diagrams/Stage1.png)

**Why this matters:**
- **Inert Storage (`<uuid>.dat`):** Uploaded filenames are never used on disk (eliminating `../../` path-traversal attacks), and `.dat` reduces accidental OS execution risk.
- **Format-Specific Threat Coverage:** Because `.xlsx` files are secretly ZIP archives of XML files, the scanner checks uncompressed sizes before extraction (Zip-Bomb protection), inspects XML headers for `<!DOCTYPE` / `<!ENTITY` (XXE protection), and blocks `vbaProject.bin` macros. PDFs are scanned for active exploit objects, and images are checked for decompression bombs before pixels are decoded into RAM.

---

### Stage 2 — Multi-Format Parsing, OCR & AI Information Extraction

Once cleared, the orchestrator checks MongoDB's **7-day TTL `extractionCache`** (keyed by `fileHash`). If the exact file was already extracted (e.g., on **Reprocess** or re-upload), Stage 2 finishes immediately with **0 Gemini LLM calls**. Otherwise, it routes by file type:

![Stage 2 — Multi-Format Parsing, OCR & AI Extraction](diagrams/Stage2.png)

**Human-Readable Highlights:**
- **Anti-Hallucination Extraction:** Gemini is configured with a strict JSON schema and explicit instructions to return `null` whenever a field is missing, blank, or unreadable—it never invents invoice numbers or totals.
- **Multi-Sheet Intelligence:** For multi-tab workbooks like `10_invoices_ledger.xlsx`, summary tabs become invoice rows, `Line_Items_Detail` rows are merged onto their parent invoices by `invoice_number`, and non-invoice reference/notes tabs are cleanly skipped.
- **Free-Tier Demo Guardrail:** Large PDF bundles are capped at `MAX_LLM_PAGES_PER_DOC` (default `15` pages) with a formal upgrade notice in `warnings` so free-tier quotas are never exhausted by a single massive upload.

---

### Stage 3 — Deterministic `Decimal` Validation & 3-Tier Scalable Deduplication

AI models are not relied on alone for arithmetic. Every extracted record is checked in pure Python using exact `Decimal` math (avoiding floating-point rounding bugs) and deduplicated in `O(log N)` time.

![Stage 3 — Deterministic Validation & 3-Tier Deduplication](diagrams/Stage3.png)

**Why 3-Tier Deduplication Scales to Millions of Records:**
- **Tier 1 (Whole File):** Indexed `fileHash` (SHA-256) lookup catches identical re-uploads in typical indexed lookup time (~1 ms approximate).
- **Tier 2 (Within the Same File):** An in-memory Python `dict` tracks `dedupKey = sha256(lowercase(supplier) + "|" + lowercase(invoice_number))` in `O(1)` time across 1,000+ pages/rows.
- **Tier 3 (Across the Entire Database):** Instead of firing 1,000 separate database queries, Python sends **one** indexed `$in` query against MongoDB's B-tree `dedupKey` index—keeping checks in milliseconds even at millions of rows.

---

### Stage 4 — Automated Cross-Verification (`PDF ↔ PDF` & `PDF ↔ Excel/CSV`)

Companies receive vendor bills as PDFs/images while finance teams maintain internal Excel/CSV ledgers. Stage 4 reconciles both channels automatically.

![Stage 4 — Automated Cross-Verification](diagrams/Stage4.png)

---

### Stage 5 — Dual Vector Indexing & Hybrid Search

To enable natural-language semantic search without running a separate Python web server, Stage 5 stores L2-normalized 768-dimensional vectors in **two** places:

- **ChromaDB** (`storage/chroma_db`, `invoices_v1_dim768`, cosine space) written and read by the Python worker.
- **MongoDB `embeddings` collection** queried via Node.js cosine dot-product for `/api/search`.

![Stage 5 — Dual Vector Indexing & Hybrid Search](diagrams/Stage5.png)

---

## 3. MongoDB Collections & Indexes

![MongoDB Collections & ER Diagram](diagrams/ERDiagram.png)

### `documents`
- Stores uploaded file metadata (`fileName`, `fileType`, `fileSizeBytes`, `fileHash`, `storagePath`), `status` (`queued` | `processing` | `completed` | `failed`), live `progress` (`stage`, `current`, `total`, `remaining`, `percent`, `etaSeconds`, `message`), `securityChecks[]`, `warnings[]`, and `processingHistory[]`.
- **Indexes:** `{ fileHash: 1 }`, `{ status: 1, createdAt: -1 }`.

### `jobs`
- Atomic FIFO background queue claimed by `worker/main.py` via `find_one_and_update({ status: "queued" })`.
- **Indexes:** `{ status: 1, createdAt: 1 }`, `{ documentId: 1 }`.

### `invoices`
- Extracted financial records (`documentId`, `fileName`, `sourceType`, `sourceLocation`, `invoiceNumber`, `normalizedInvoiceNumber`, `dedupKey`, `invoiceDate`, `supplierName`, `customerName`, `currency`, `subtotal`, `tax`, `total`, `lineItems[]`, `validationErrors[]`, `needsReview`, `manualCorrections[]`).
- **Indexes:** `{ documentId: 1 }`, `{ dedupKey: 1 }` (B-tree for `O(log N)` dedup), `{ normalizedInvoiceNumber: 1 }` (B-tree for cross-verification), `{ needsReview: 1 }`, `{ supplierName: 1 }`, and full-text index `invoices_keyword_text_idx`.

### `crossVerifications`
- Reconciliation links (`type`: `pdf_vs_pdf` | `pdf_vs_excel`, `status`: `matched` | `mismatch` | `missing_counterpart`, `sourceInvoiceId`, `targetInvoiceId`, `sourceDocumentId`, `targetDocumentId`, `discrepancies[]`, `checkedAt`).
- **Indexes:** `{ normalizedInvoiceNumber: 1 }`, `{ type: 1, status: 1 }`, `{ sourceDocumentId: 1 }`, `{ targetDocumentId: 1 }`.

### `embeddings`
- Mirrors L2-normalized 768D vectors (`invoiceId`, `documentId`, `summary`, `vector[]`, `dimensions`) alongside ChromaDB (`storage/chroma_db`).
- **Indexes:** `{ invoiceId: 1 }` (unique), `{ documentId: 1 }`.

### `extractionCache`
- Caches extracted `rawRecords` and `vectors` keyed by `fileHash` to avoid redundant Gemini API calls on cache hits during reprocess or re-upload.
- **Indexes:** `{ fileHash: 1 }` (unique), `{ createdAt: 1 }` (TTL index expiring after `EXTRACTION_CACHE_TTL_SEC`, default 7 days).

> **ID Conventions & Cleanup Drift:** `jobs.documentId` is stored as a MongoDB `ObjectId`, whereas `invoices.documentId`, `crossVerifications.*DocumentId` / `*InvoiceId`, and `embeddings.invoiceId` / `documentId` store stringified IDs. `DELETE /api/documents/[id]` removes MongoDB records (`documents`, `jobs`, `invoices`, `crossVerifications`, `embeddings`) and disk uploads/previews, while `extractionCache` relies on its 7-day TTL and ChromaDB entries in `storage/chroma_db` are not purged automatically.
