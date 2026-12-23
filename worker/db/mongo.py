"""PyMongo repository for Documents, Jobs (Queue), Invoices, Cross-Verifications & Embeddings.

Sets up all B-Tree indexes automatically on startup so 3-Tier Deduplication
and PDF <-> Excel cross-verification stay O(log N) even at millions of rows.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument, TEXT

from worker.config import EXTRACTION_CACHE_TTL_SEC, MONGODB_DB_NAME, MONGODB_URI


class MongoRepository:
    def __init__(self, uri: str = MONGODB_URI, db_name: str = MONGODB_DB_NAME):
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[db_name]
        self.documents = self.db["documents"]
        self.invoices = self.db["invoices"]
        self.cross_verifications = self.db["crossVerifications"]
        self.jobs = self.db["jobs"]
        self.embeddings = self.db["embeddings"]
        self.extraction_cache = self.db["extractionCache"]

    def ensure_indexes(self) -> None:
        """Create B-Tree and text indexes for fast scalable dedup, cross-verify, and search."""
        # Documents
        self.documents.create_index([("fileHash", ASCENDING)])
        self.documents.create_index([("status", ASCENDING), ("createdAt", DESCENDING)])

        # Jobs (MongoDB-backed FIFO queue)
        self.jobs.create_index([("status", ASCENDING), ("createdAt", ASCENDING)])
        self.jobs.create_index([("documentId", ASCENDING)])

        # Invoices (B-Tree indexes for O(log N) dedup & cross-verification!)
        self.invoices.create_index([("documentId", ASCENDING)])
        self.invoices.create_index([("dedupKey", ASCENDING)])
        self.invoices.create_index([("normalizedInvoiceNumber", ASCENDING)])
        self.invoices.create_index([("needsReview", ASCENDING)])
        self.invoices.create_index([("supplierName", ASCENDING)])
        self.invoices.create_index(
            [
                ("invoiceNumber", TEXT),
                ("supplierName", TEXT),
                ("customerName", TEXT),
                ("rawText", TEXT),
            ],
            name="invoices_keyword_text_idx",
        )

        # Cross-Verifications
        self.cross_verifications.create_index([("normalizedInvoiceNumber", ASCENDING)])
        self.cross_verifications.create_index([("type", ASCENDING), ("status", ASCENDING)])
        self.cross_verifications.create_index([("sourceDocumentId", ASCENDING)])
        self.cross_verifications.create_index([("targetDocumentId", ASCENDING)])

        # Embeddings (for zero-server Next.js semantic search)
        self.embeddings.create_index([("invoiceId", ASCENDING)], unique=True)
        self.embeddings.create_index([("documentId", ASCENDING)])

        # Extraction Cache (TTL-indexed by fileHash to avoid repeat Gemini calls)
        self.extraction_cache.create_index([("fileHash", ASCENDING)], unique=True)
        self.extraction_cache.create_index(
            [("createdAt", ASCENDING)],
            expireAfterSeconds=EXTRACTION_CACHE_TTL_SEC,
        )

    def close(self) -> None:
        self.client.close()

    # ------------------------------------------------------------------
    # Queue Operations (Atomic MongoDB Job Queue)
    # ------------------------------------------------------------------
    def claim_next_job(self) -> dict[str, Any] | None:
        """Atomically claim the oldest queued job so multiple workers never collide."""
        now = datetime.now(timezone.utc)
        return self.jobs.find_one_and_update(
            {"status": "queued"},
            {
                "$set": {"status": "processing", "startedAt": now, "updatedAt": now},
                "$inc": {"attempts": 1},
            },
            sort=[("createdAt", ASCENDING)],
            return_document=ReturnDocument.AFTER,
        )

    def recover_stale_jobs(self, older_than_minutes: int = 10) -> int:
        """Reset jobs stuck in 'processing' (e.g. after a crash/Ctrl+C) back to 'queued'."""
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)
        res = self.jobs.update_many(
            {"status": "processing", "updatedAt": {"$lt": cutoff}},
            {"$set": {"status": "queued", "updatedAt": datetime.now(timezone.utc)}},
        )
        return res.modified_count

    def complete_job(self, job_id: ObjectId, duration_ms: int) -> None:
        now = datetime.now(timezone.utc)
        self.jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": "completed",
                    "finishedAt": now,
                    "updatedAt": now,
                    "durationMs": duration_ms,
                    "lastError": None,
                }
            },
        )

    def fail_job(self, job_id: ObjectId, error_code: str, error_message: str, duration_ms: int) -> None:
        now = datetime.now(timezone.utc)
        self.jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": "failed",
                    "finishedAt": now,
                    "updatedAt": now,
                    "durationMs": duration_ms,
                    "lastError": f"[{error_code}] {error_message}",
                }
            },
        )

    # ------------------------------------------------------------------
    # Document Operations
    # ------------------------------------------------------------------
    def get_document(self, doc_id: str | ObjectId) -> dict[str, Any] | None:
        oid = ObjectId(doc_id) if isinstance(doc_id, str) else doc_id
        return self.documents.find_one({"_id": oid})

    def update_document_progress(
        self,
        doc_id: str | ObjectId,
        *,
        status: str = "processing",
        stage: str,
        current: int,
        total: int,
        percent: int,
        message: str,
        items_per_sec: float | None = None,
        eta_seconds: int | None = None,
    ) -> None:
        oid = ObjectId(doc_id) if isinstance(doc_id, str) else doc_id
        now = datetime.now(timezone.utc)
        self.documents.update_one(
            {"_id": oid},
            {
                "$set": {
                    "status": status,
                    "updatedAt": now,
                    "progress": {
                        "stage": stage,
                        "current": current,
                        "total": total,
                        "remaining": max(0, total - current),
                        "percent": max(0, min(100, int(percent))),
                        "itemsPerSec": round(items_per_sec, 2) if items_per_sec is not None else None,
                        "etaSeconds": eta_seconds,
                        "message": message,
                    },
                }
            },
        )

    def finalize_document_success(
        self,
        doc_id: str | ObjectId,
        *,
        page_count: int | None,
        sheet_names: list[str],
        invoice_count: int,
        flagged_count: int,
        extracted_text_preview: str,
        security_checks: list[str],
        warnings: list[str],
        history_entry: dict[str, Any],
    ) -> None:
        oid = ObjectId(doc_id) if isinstance(doc_id, str) else doc_id
        now = datetime.now(timezone.utc)
        self.documents.update_one(
            {"_id": oid},
            {
                "$set": {
                    "status": "completed",
                    "pageCount": page_count,
                    "sheetNames": sheet_names,
                    "invoiceCount": invoice_count,
                    "flaggedCount": flagged_count,
                    "extractedTextPreview": extracted_text_preview[:4000],
                    "securityChecks": security_checks,
                    "warnings": warnings,
                    "errorCode": None,
                    "errorMessage": None,
                    "updatedAt": now,
                    "progress": {
                        "stage": "completed",
                        "current": invoice_count,
                        "total": invoice_count,
                        "remaining": 0,
                        "percent": 100,
                        "itemsPerSec": None,
                        "etaSeconds": 0,
                        "message": f"Completed: {invoice_count} record(s), {flagged_count} flagged for review.",
                    },
                },
                "$push": {"processingHistory": history_entry},
            },
        )

    def finalize_document_failure(
        self,
        doc_id: str | ObjectId,
        *,
        error_code: str,
        error_message: str,
        history_entry: dict[str, Any],
    ) -> None:
        oid = ObjectId(doc_id) if isinstance(doc_id, str) else doc_id
        now = datetime.now(timezone.utc)
        self.documents.update_one(
            {"_id": oid},
            {
                "$set": {
                    "status": "failed",
                    "errorCode": error_code,
                    "errorMessage": error_message,
                    "updatedAt": now,
                    "progress": {
                        "stage": "failed",
                        "current": 0,
                        "total": 0,
                        "remaining": 0,
                        "percent": 0,
                        "itemsPerSec": None,
                        "etaSeconds": None,
                        "message": f"Failed: {error_message}",
                    },
                },
                "$push": {"processingHistory": history_entry},
            },
        )

    # ------------------------------------------------------------------
    # Reprocessing Cleanup + Batch Queries (O(log N) Indexed)
    # ------------------------------------------------------------------
    def clear_previous_results_for_document(self, doc_id_str: str) -> None:
        """Ensure reprocessing a document is 100% idempotent with no stale records."""
        self.invoices.delete_many({"documentId": doc_id_str})
        self.cross_verifications.delete_many(
            {"$or": [{"sourceDocumentId": doc_id_str}, {"targetDocumentId": doc_id_str}]}
        )
        self.embeddings.delete_many({"documentId": doc_id_str})

    # ------------------------------------------------------------------
    # Extraction Cache (TTL-backed by fileHash)
    # ------------------------------------------------------------------
    def get_extraction_cache(self, file_hash: str | None) -> dict[str, Any] | None:
        if not file_hash:
            return None
        return self.extraction_cache.find_one({"fileHash": file_hash})

    def save_extraction_cache(
        self,
        file_hash: str | None,
        *,
        page_count: int | None,
        sheet_names: list[str],
        raw_records: list[dict[str, Any]],
        preview_text: str,
        vectors: list[list[float]] | None = None,
    ) -> None:
        if not file_hash:
            return
        now = datetime.now(timezone.utc)
        payload: dict[str, Any] = {
            "fileHash": file_hash,
            "pageCount": page_count,
            "sheetNames": sheet_names,
            "rawRecords": raw_records,
            "previewText": preview_text[:4000],
            "createdAt": now,
        }
        if vectors is not None:
            payload["vectors"] = vectors
        self.extraction_cache.update_one(
            {"fileHash": file_hash},
            {"$set": payload},
            upsert=True,
        )

    def find_existing_by_dedup_keys(
        self,
        dedup_keys: list[str],
        exclude_document_id: str,
    ) -> dict[str, list[dict[str, Any]]]:
        """Tier 3 Dedup: ONE single B-Tree indexed `$in` query across the entire DB."""
        unique_keys = list({k for k in dedup_keys if k})
        if not unique_keys:
            return {}
        cursor = self.invoices.find(
            {
                "dedupKey": {"$in": unique_keys},
                "documentId": {"$ne": exclude_document_id},
            },
            {
                "_id": 1,
                "documentId": 1,
                "fileName": 1,
                "sourceType": 1,
                "dedupKey": 1,
                "invoiceNumber": 1,
                "total": 1,
            },
        )
        grouped: dict[str, list[dict[str, Any]]] = {}
        for doc in cursor:
            grouped.setdefault(doc["dedupKey"], []).append(doc)
        return grouped

    def find_existing_by_invoice_numbers(
        self,
        norm_invoice_numbers: list[str],
        exclude_document_id: str,
    ) -> dict[str, list[dict[str, Any]]]:
        """Cross-Verification: ONE single B-Tree indexed `$in` query on normalizedInvoiceNumber."""
        unique_nos = list({n for n in norm_invoice_numbers if n})
        if not unique_nos:
            return {}
        cursor = self.invoices.find(
            {
                "normalizedInvoiceNumber": {"$in": unique_nos},
                "documentId": {"$ne": exclude_document_id},
            },
            {
                "_id": 1,
                "documentId": 1,
                "fileName": 1,
                "sourceType": 1,
                "sourceLocation": 1,
                "invoiceNumber": 1,
                "normalizedInvoiceNumber": 1,
                "supplierName": 1,
                "currency": 1,
                "subtotal": 1,
                "tax": 1,
                "total": 1,
            },
        )
        grouped: dict[str, list[dict[str, Any]]] = {}
        for doc in cursor:
            grouped.setdefault(doc["normalizedInvoiceNumber"], []).append(doc)
        return grouped

    def insert_invoices_bulk(self, invoice_docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not invoice_docs:
            return []
        res = self.invoices.insert_many(invoice_docs)
        for doc, oid in zip(invoice_docs, res.inserted_ids):
            doc["_id"] = oid
        return invoice_docs

    def insert_cross_verifications_bulk(self, verifications: list[dict[str, Any]]) -> None:
        if not verifications:
            return
        # Remove old 'missing_counterpart' rows if a matching PDF was just uploaded!
        matched_nos = [
            v["normalizedInvoiceNumber"]
            for v in verifications
            if v.get("status") != "missing_counterpart" and v.get("normalizedInvoiceNumber")
        ]
        if matched_nos:
            self.cross_verifications.delete_many(
                {
                    "normalizedInvoiceNumber": {"$in": list(set(matched_nos))},
                    "status": "missing_counterpart",
                }
            )
        self.cross_verifications.insert_many(verifications)

    def flag_invoice_with_error(self, invoice_id_str: str, error_obj: dict[str, Any]) -> None:
        oid = ObjectId(invoice_id_str)
        existing = self.invoices.find_one({"_id": oid}, {"validationErrors": 1, "documentId": 1})
        if not existing:
            return
        already_has = any(
            e.get("code") == error_obj.get("code") and e.get("message") == error_obj.get("message")
            for e in (existing.get("validationErrors") or [])
        )
        if not already_has:
            self.invoices.update_one(
                {"_id": oid},
                {
                    "$push": {"validationErrors": error_obj},
                    "$set": {"needsReview": True, "updatedAt": datetime.now(timezone.utc)},
                },
            )
            # Keep parent document's flaggedCount accurate
            doc_id = existing.get("documentId")
            if doc_id:
                flagged = self.invoices.count_documents({"documentId": doc_id, "needsReview": True})
                self.documents.update_one(
                    {"_id": ObjectId(doc_id)},
                    {"$set": {"flaggedCount": flagged, "updatedAt": datetime.now(timezone.utc)}},
                )
