# DocIntel AI — AI-Powered Document Intelligence System

Automated multi-format financial document processing, AI structured extraction, deterministic math validation, PDF↔PDF / PDF↔Excel cross-verification, and keyword + semantic search.

---

## Key Features

- **Multi-Format Document Ingestion:**
  - **Digital PDFs:** Page-by-page streaming via PyMuPDF (`pymupdf`) with bounded memory usage.
  - **Scanned PDFs & Images (`.jpg`, `.png`, `.tiff`):** OpenCV preprocessing (grayscale → deskew → denoise → CLAHE contrast) + RapidOCR (`rapidocr-onnxruntime`, no system Tesseract binary required), with automatic Gemini Vision fallback on low-confidence scans and per-page preview navigation for multi-page TIFFs.
  - **Spreadsheets (`.xlsx`, legacy `.xls`, `.csv`):** Multi-sheet parsing (`openpyxl` binary stream, `xlrd`, `csv`), automatic `Line_Items_Detail` merging, and graceful capture of invalid numeric cells (`N/A`, `TBD`).
- **Defense-in-Depth Malware & Security Guard:**
  - Next.js gateway magic-byte verification, executable header blocking (`MZ` / `ELF`), SHA-256 hashing, and inert `storage/uploads/<uuid>.dat` storage.
  - Python scanner for PDF active exploits (`/JavaScript`, `/JS`, `/Launch`, `/OpenAction`, `/AA`, `/EmbeddedFile`, `/RichMedia`, `/XFA`), `.xlsx` macros (`vbaProject.bin`), XXE (`<!DOCTYPE` / `<!ENTITY`), Zip-Bombs, Zip-Slips, `.xls` VBA macros, image pixel-bombs (`MAX_IMAGE_PIXELS`), polyglots, and CSV formula injection.
- **AI Extraction & Anti-Hallucination:**
  - Gemini `gemini-3.5-flash-lite` structured JSON extraction instructed to return `null` for missing/uncertain values to reduce hallucination, plus a deterministic fast-path parser for large digital bundles (`>20` pages) and a 7-day TTL `extractionCache` (`fileHash`) to reduce redundant API calls on cache hits.
- **Deterministic Validation & Scalable 3-Tier Deduplication:**
  - Exact `Decimal` arithmetic (`qty × unit_price == amount`, `sum(line_items) == subtotal`, `subtotal + tax == total` within `$0.02`), impossible calendar date checks, negative amount checks, and `O(log N)` B-tree indexed `$in` deduplication + PDF↔PDF / PDF↔Excel cross-verification.
- **REST API, SSE Live Progress & Next.js UI:**
  - Multi-file `XHR` upload progress bar + Server-Sent Events (`/api/documents/stream`) live worker progress.
  - Side-by-side Document Inspector & Editor with manual corrections, audit trail, automatic re-validation, duplicate record removal, and job reprocessing.
  - Dedicated **All Records / Smart Records** (`/records`), **Cross-Verify** (`/cross-verify`), and **Search** (`/search`) views.
- **Testing & Evaluation:**
  - 31 automated `pytest` items (live API endpoint tests in `worker/tests/test_api_endpoints.py` auto-skip when `http://localhost:3000` is not running) + benchmark runner (`worker/evaluation/run_eval.py`) achieving **100.0% field accuracy (72/72)**, **100.0% valid document success (13/13)**, and **100.0% corrupted/malicious rejection (4/4)** on the local benchmark corpus in [worker/evaluation/report.md](worker/evaluation/report.md).

---

## Architecture & Design Decisions

See [docs/architecture.md](docs/architecture.md) for the full architecture diagrams, MongoDB schema, and B-tree/TTL index design.

- **Next.js (App Router, TypeScript)** serves both the UI and REST API, including SSE live progress streaming and Node.js cosine-similarity semantic search (avoiding a separate Python HTTP server).
- **Local MongoDB** acts as both the document store and an atomic FIFO job queue (`findOneAndUpdate`); the worker handles atomic claiming, retry/attempt tracking, and stale-job recovery while keeping orchestration isolated from extraction and validation so migrating to Redis/BullMQ later would not require rewriting pipeline stages.
- **Python Background Worker (`worker/`)** handles CPU/IO-heavy PDF streaming, OpenCV/OCR, spreadsheets, `Decimal` math, and Gemini 768D embeddings (`gemini-embedding-001` → ChromaDB + MongoDB mirror).

### Alternatives & Design Decisions

These stack choices are shaped by practical single-VM deployment experience on Windows and Linux using `nginx` reverse proxying and `PM2` process management—keeping the daemon count low, avoiding extra internal HTTP ports, and keeping OS-level dependencies predictable:

- **MongoDB (`doc_intel`) + Atomic FIFO Queue vs. PostgreSQL + Redis/BullMQ:** Using MongoDB with `find_one_and_update` (`claim_next_job`) provides a single operational datastore for documents, extracted invoices, cross-verifications, and background jobs—leaving fewer daemons to supervise/restart under `PM2` and back up on a single VM, while the worker handles atomic claiming, retry/attempt tracking, and stale-job recovery with orchestration isolated enough that migrating to Redis/BullMQ later would not require rewriting extraction or validation pipelines.
- **RapidOCR (`rapidocr-onnxruntime`) + OpenCV vs. System Tesseract Binaries:** Pure `pip`-installable ONNX runtime + OpenCV preprocessing avoids OS-specific binary/package drift across Windows and Linux VMs.
- **Dual ChromaDB (`invoices_v1_dim768`) + MongoDB `embeddings` Mirror vs. Separate Python Vector Microservice:** Mirroring L2-normalized 768D vectors into MongoDB lets Next.js `/api/search` compute cosine dot-product directly in Node.js—avoiding managing and `nginx`-proxying a third long-lived process just for `/api/search`, while retaining local ChromaDB persistence.
- **Gemini (`gemini-3.5-flash-lite` + `gemini-embedding-001`) with `Decimal` Validation & `extractionCache` TTL:** Pairs schema-enforced LLM/Vision extraction with pure-Python `Decimal` math validation (`0.02` tolerance) and a 7-day `fileHash` TTL cache to keep quota and retry behavior predictable on a single-node worker.

---

## Prerequisites (Fresh Setup)

Make sure the following are installed on your machine before cloning:

- **Git**
- **Node.js** `20+` and `npm`
- **Python** `3.10+` (3.10–3.12 recommended; includes `venv` and `pip`)
- **MongoDB** running locally on `localhost:27017` (either MongoDB Community Server or Docker):
  ```bash
  # Optional: start MongoDB quickly using Docker
  docker run -d --name docintel-mongo -p 27017:27017 mongo:7
  ```
  Verify MongoDB is listening:
  - **macOS / Linux:** `lsof -i :27017` (or `mongosh --eval "db.runCommand({ ping: 1 })"`)
  - **Windows (CMD / PowerShell):** `netstat -ano | findstr :27017`
- **Google Gemini API Key** (a free-tier key from Google AI Studio works out of the box)

---

## Installation & Environment Setup

### 1. Clone the Repository
```bash
git clone <your-repository-url>
cd "Job Tasks"
```
*(Replace `"Job Tasks"` with your cloned directory name if different.)*

### 2. Configure Root `.env`
Both `web/` and `worker/` automatically load the single `.env` file at the **repository root**.

- **macOS / Linux:**
  ```bash
  cp .env.example .env
  ```
- **Windows (CMD):**
  ```bat
  copy .env.example .env
  ```

Edit `.env` and set your credentials:
```env
GEMINI_API_KEY=your_actual_gemini_api_key
MONGODB_URI=mongodb://localhost:27017/doc_intel
```

<details>
<summary>Optional environment variables (defaults work out of the box)</summary>

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `MONGODB_DB_NAME` | `doc_intel` | MongoDB database name |
| `GEMINI_LLM_MODEL` | `gemini-3.5-flash-lite` | Gemini extraction / Vision model |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | Gemini embedding model |
| `EMBED_DIMENSIONS` | `768` | Vector embedding dimensions |
| `STORAGE_DIR` | `<repo-root>/storage` | Shared folder for uploads, previews, and ChromaDB |
| `MAX_FILE_SIZE_MB` | `100` | Max upload size per file |
| `MAX_LLM_PAGES_PER_DOC` | `15` | Page cap per bundle PDF (free-tier guardrail) |
| `MAX_EMBED_RECORDS_PER_DOC` | `15` | Max embedded records per document (free-tier guardrail) |
| `EXTRACTION_CACHE_TTL_SEC` | `604800` | 7-day TTL for `fileHash` extraction/vector cache |

</details>

### 3. Install Node.js Dependencies (`web/`)
```bash
cd web
npm install
cd ..
```

### 4. Create Python Virtual Environment & Install Worker Dependencies (`worker/`)
Keeping the virtual environment inside `worker/.venv` isolates Python dependencies from your global system Python.

- **macOS / Linux:**
  ```bash
  cd worker
  python3 -m venv .venv
  source .venv/bin/activate
  python -m pip install --upgrade pip
  pip install -r requirements.txt
  cd ..
  ```
- **Windows (CMD):**
  ```bat
  cd worker
  python -m venv .venv
  .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install -r requirements.txt
  cd ..
  ```

> **Note:** On the very first OCR run, `rapidocr-onnxruntime` automatically downloads its lightweight ONNX recognition models, so an internet connection is required for the first run.

---

## Running the Application (2 Terminals)

Start MongoDB first, then run the Next.js server and Python background worker in two separate terminals from the **repository root**:

### Terminal 1 — Next.js UI & REST API
```bash
cd web
npm run dev
```
Open **[http://localhost:3000](http://localhost:3000)** in your browser.

### Terminal 2 — Python Background Worker
- **macOS / Linux:**
  ```bash
  source worker/.venv/bin/activate
  python -m worker.main
  ```
- **Windows (CMD):**
  ```bat
  worker\.venv\Scripts\activate.bat
  python -m worker.main
  ```

You should see `[Worker] Connected to MongoDB & indexes verified. Waiting for jobs...`.

---

## Running Tests, Typechecks & Evaluation

### Next.js TypeScript Check
```bash
cd web
npm run typecheck
```

### Python Automated Tests & Evaluation
Activate `worker/.venv`, then run from inside `worker/`:

```bash
cd worker
pytest tests -v
python evaluation/run_eval.py
```

- `pytest tests -v` runs all 31 collected unit, security, processor, validator, and API endpoint test items (note: `worker/tests/test_api_endpoints.py` auto-skips when `http://localhost:3000` is not running).
- `python evaluation/run_eval.py` runs the ground-truth benchmark and writes `worker/evaluation/report.md`.
- *(Optional)* To regenerate the inert security test fixtures in `worker/data/security_samples/`:
  ```bash
  python scripts/data_gen/generate_security_samples.py
  ```

---

## Troubleshooting

- **MongoDB connection error:** Verify MongoDB is running on `localhost:27017` and `MONGODB_URI` in root `.env` matches your instance.
- **`ModuleNotFoundError: No module named 'worker'`:** Ensure `worker/.venv` is activated and run `python -m worker.main` from the **repository root**.
- **Gemini `429 RESOURCE_EXHAUSTED` on free tier:** The default guardrails (`MAX_LLM_PAGES_PER_DOC=15`, `MAX_EMBED_RECORDS_PER_DOC=15`) and 7-day `extractionCache` keep usage within free-tier quotas; wait ~15–60s if a burst RPM limit is hit, or raise the caps in `.env` on a paid tier.

---

## Deliverables Index
- **Architecture & Database Schema:** [docs/architecture.md](docs/architecture.md)
- **Automated Tests Guide:** [docs/automated-tests.md](docs/automated-tests.md)
- **Evaluation Report:** [docs/evaluation-report.md](docs/evaluation-report.md) (raw benchmark output: [worker/evaluation/report.md](worker/evaluation/report.md))
- **AI Prompts & Development Disclosure:** [docs/ai-disclosure.md](docs/ai-disclosure.md) & [docs/ai_prompts_disclosure.md](docs/ai_prompts_disclosure.md)
- **Manual Testing Checklist:** [docs/manual_testing_checklist.md](docs/manual_testing_checklist.md)
