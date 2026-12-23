# AI-Assisted Development Disclosure — DocIntel AI

This document discloses how AI tools were used during the design, verification, and documentation of **DocIntel AI**, alongside human ownership boundaries and engineering guardrails.

*(For the runtime Gemini extraction prompt and embedding summary format used in [ai_extractor.py](../worker/pipeline/ai_extractor.py) and [embeddings.py](../worker/pipeline/embeddings.py), see [ai_prompts_disclosure.md](ai_prompts_disclosure.md).)*

---

## 1. Tools Used

- **Runtime AI Models (Application):**
  - `gemini-3.5-flash-lite` — structured invoice JSON & multimodal Vision extraction ([ai_extractor.py](../worker/pipeline/ai_extractor.py)).
  - `gemini-embedding-001` — 768D L2-normalized semantic embeddings ([embeddings.py](../worker/pipeline/embeddings.py)).
- **AI Development Collaborators:**
  - **Gemini** — architecture trade-off discussions, diagram layout review, and documentation drafting.
  - **Antigravity CLI** — read-only codebase inspection (`fileSecurity.ts`, `mongo.py`, `embeddings.py`, `documents/[id]/route.ts`, `worker/tests/`) and scoped file edits.

---

## 2. Division of Ownership

| Area | Human-Owned Decisions & Execution | AI-Assisted Support |
| :--- | :--- | :--- |
| **System Architecture** | Chose Next.js App Router + local MongoDB atomic queue + Python worker + dual ChromaDB/MongoDB vector storage to avoid running a separate Python HTTP server. | Compared storage/queue alternatives and drafted [architecture.md](architecture.md) and diagram layouts. |
| **Security & Validation** | Defined two-layer defense-in-depth invariants (`fileSecurity.ts` magic-byte/EXE gateway + `security_scanner.py` deep scan) and exact `Decimal` (`0.02`) validation rules. | Cross-checked error codes and edge cases across Python and TypeScript modules. |
| **Queue & Recovery** | Owned atomic `find_one_and_update` job claiming and 10-minute stale-job recovery (`recover_stale_jobs`) in [mongo.py](../worker/db/mongo.py). | Inspected queue methods and verified recovery/attempt behavior. |
| **Caching & Storage** | Designed the 7-day TTL `extractionCache` (`fileHash`), dual ChromaDB (`invoices_v1_dim768`) + MongoDB `embeddings` storage, and B-tree/TTL indexes. | Verified index definitions and foreign-key/reference links across collections. |
| **Testing & Evaluation** | Executed all terminal commands (`npm run typecheck`, `pytest tests -v`, `run_eval.py`) and manual UI/malware upload checks locally. | Summarized verified outputs into [automated-tests.md](automated-tests.md) and [evaluation-report.md](evaluation-report.md). |

---

## 3. Verification Guardrails

- **No Autonomous External Commands:** Documentation and audit passes were performed via read-only file inspection; runtime tests, evaluations, and server/worker processes were executed manually by the developer.
- **Source-Grounded Documentation:** Every module name, collection index, API route, and metric (`72/72` **Field-Level Extraction Accuracy**, `13/13` **Valid Document Success Rate**, and `4/4` **Corrupted / Malicious Rejection Rate** in [report.md](../worker/evaluation/report.md) and [evaluation-report.md](evaluation-report.md)) was cross-checked directly against source files (`mongo.py`, `embeddings.py`, `fileSecurity.ts`, `worker/tests/`), with unmeasured metrics explicitly marked `Unmeasured / Pending`.
- **Explicit Caveat & Drift Disclosure:** Documented known system caveats rather than hiding them—including `ObjectId` (`documents._id`, `jobs.documentId`) vs. stringified IDs (`invoices.documentId`, `embeddings.invoiceId`), gateway vs. worker error-code differences (`MALICIOUS_EXECUTABLE_HEADER` / `MAGIC_BYTE_MISMATCH` in `fileSecurity.ts` vs. `EXECUTABLE_BLOCKED` / `INVALID_FILE_SIGNATURE` in `security_scanner.py` / `test_security_scanner.py`), and `DELETE /api/documents/[id]` cleanup drift (purges MongoDB records and disk uploads/previews while `extractionCache` relies on TTL and ChromaDB `storage/chroma_db` is not purged automatically).

---

## 4. Representative Engineering Prompts (Redacted Summaries)

**1. Comparing Architecture & Storage Options Before Committing**

> Before coding, compare keeping ChromaDB-only vs. mirroring 768D vectors into MongoDB `embeddings` so Next.js `/api/search` can run cosine dot-product directly without a separate Python HTTP server. Also evaluate free-tier Gemini RPM/RPD caps and where `MAX_LLM_PAGES_PER_DOC` (default 15 pages) + TTL `extractionCache` should sit.

**2. Evaluating Diagram Tooling Alternatives**

> D2 produced extreme horizontal stretching and trailing whitespace on the Stage 1 security flow. Let's compare refactoring the D2 layout vs. switching to left-to-right rectangular Mermaid subgraphs that can be imported cleanly into draw.io and exported as `Overview.png`, `Stage1.png`–`Stage5.png`, and `ERDiagram.png`.

**3. Read-Only Schema & Index Grounding (No Assumptions)**

> Read-only check with no terminal commands: inspect [architecture.md](architecture.md), [mongo.py](../worker/db/mongo.py), and TypeScript/Python schemas under `web/src/` and `worker/`. List exact collection names, TTL/unique/compound indexes, foreign-key references, ChromaDB collection/metadata (`invoices_v1_dim768`), and exact fields for `manualCorrections[]`, `validationErrors[]`, and `extractionCache`.

**4. Edge-Case & Side-Effect Verification**

> Inspect `worker/main.py`, `documents/route.ts`, `documents/[id]/route.ts`, and `invoices/[id]/route.ts`. Trace job claiming, `recover_stale_jobs`, reprocess `extractionCache` hits, zero-LLM duplicate promotion on `DELETE`, and any remaining cleanup drift on `extractionCache` or ChromaDB.

**5. Repeatable Test/Evaluation Summaries & Text-Only Review Passes**

> Generate [automated-tests.md](automated-tests.md) and [evaluation-report.md](evaluation-report.md) strictly from `worker/tests/` and [report.md](../worker/evaluation/report.md) without inventing unmeasured timings, then run a text-only accuracy pass on [architecture.md](architecture.md) to soften overstatements and document ID/cleanup caveats.
