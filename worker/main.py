"""Background Python Worker — consumes document processing jobs from MongoDB queue.

NOT a web server! Simply runs a lightweight polling loop claiming jobs atomically
from MongoDB (`jobs` collection), running the 5-stage pipeline, and writing live
progress + extracted results back to MongoDB + ChromaDB.

Usage (Windows Command Prompt):
    python -m worker.main
"""

from __future__ import annotations

import signal
import sys
import time
from pathlib import Path

# Ensure project root is on sys.path whether invoked as `python worker\main.py` or `python -m worker.main`
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from worker.config import MONGODB_DB_NAME, MONGODB_URI, WORKER_POLL_INTERVAL_SEC
from worker.db.mongo import MongoRepository
from worker.pipeline.orchestrator import process_document_pipeline

_RUNNING = True


def _handle_shutdown(signum, _frame) -> None:
    global _RUNNING
    print(f"\n[Worker] Shutdown signal ({signum}) received. Finishing current job cleanly...")
    _RUNNING = False


def main() -> None:
    signal.signal(signal.SIGINT, _handle_shutdown)
    signal.signal(signal.SIGTERM, _handle_shutdown)

    print("=" * 72)
    print("DocIntel AI -- Python Background Queue Worker")
    print(f"MongoDB: {MONGODB_URI} (db={MONGODB_DB_NAME})")
    print("Press Ctrl+C to stop cleanly.")
    print("=" * 72)

    repo = MongoRepository()
    try:
        repo.ensure_indexes()
        recovered = repo.recover_stale_jobs(older_than_minutes=10)
        if recovered:
            print(f"[Worker] Recovered {recovered} stale job(s) back to 'queued'.")
        print("[Worker] Connected to MongoDB & indexes verified. Waiting for jobs...\n")

        while _RUNNING:
            job = repo.claim_next_job()
            if not job:
                time.sleep(WORKER_POLL_INTERVAL_SEC)
                continue

            job_id = job["_id"]
            doc_id = job["documentId"]
            doc = repo.get_document(doc_id)

            if not doc:
                print(f"[Worker] Job {job_id}: document {doc_id} not found -> marking failed.")
                repo.fail_job(job_id, "DOCUMENT_NOT_FOUND", "Document record missing in MongoDB.", 0)
                continue

            fname = doc.get("fileName", "unknown")
            print(f"[Worker] Claimed job {job_id} -> '{fname}' ({doc.get('fileType')})")

            result = process_document_pipeline(repo, doc)
            duration_ms = int(result.get("durationMs", 0))

            if result["status"] == "completed":
                repo.complete_job(job_id, duration_ms)
                print(
                    f"[Worker] DONE '{fname}' in {duration_ms}ms | "
                    f"invoices={result['invoiceCount']}, flagged={result['flaggedCount']}, "
                    f"cross_verifs={result['crossVerifications']}, embedded={result['embeddingsIndexed']}"
                )
            else:
                repo.fail_job(
                    job_id,
                    result.get("errorCode", "PROCESSING_ERROR"),
                    result.get("errorMessage", "Unknown error"),
                    duration_ms,
                )
                print(
                    f"[Worker] FAILED '{fname}' in {duration_ms}ms | "
                    f"[{result.get('errorCode')}] {result.get('errorMessage')}"
                )
    finally:
        repo.close()
        print("[Worker] Closed MongoDB connection. Bye!")


if __name__ == "__main__":
    main()
