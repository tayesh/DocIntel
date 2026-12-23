"""End-to-End Document Processing Orchestrator with Live Weighted Progress Tracking.

Runs all 5 stages for any uploaded file:
  Stage 1 (0%  ->  5%): Security & Malware Scan (magic bytes, PDF/XLSX/Image guards)
  Stage 2 (5%  -> 75%): Document Processing (PDF stream / OpenCV+OCR / Excel+CSV) + AI Extraction
  Stage 3 (75% -> 88%): Deterministic Validation + 3-Tier Scalable Deduplication
  Stage 4 (88% -> 94%): PDF <-> PDF & PDF <-> Excel Cross-Verification
  Stage 5 (94% -> 100%): Gemini 768D L2-Normalized Embeddings (ChromaDB + MongoDB)
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from worker.config import MAX_LLM_PAGES_PER_DOC, PROGRESS_UPDATE_INTERVAL_SEC, PROJECT_ROOT, STORAGE_DIR
from worker.db.mongo import MongoRepository
from worker.pipeline.ai_extractor import extract_invoice_with_gemini
from worker.pipeline.cross_verifier import build_cross_verifications
from worker.pipeline.embeddings import index_invoices_embeddings
from worker.pipeline.ocr_processor import process_image_file, run_ocr_on_image_bytes
from worker.pipeline.pdf_processor import get_pdf_page_count, stream_pdf_pages
from worker.pipeline.security_scanner import CorruptedFileError, SecurityScanError, scan_file
from worker.pipeline.spreadsheet_processor import process_spreadsheet_file
from worker.pipeline.validator import compute_dedup_key, validate_and_deduplicate_batch


def _save_tiff_preview(file_path: Path, doc_id_str: str) -> None:
    """Render per-page browser-friendly PNG previews for TIFF files."""
    try:
        from PIL import Image, ImageSequence

        preview_dir = STORAGE_DIR / "previews" / doc_id_str
        if preview_dir.exists() and any(preview_dir.iterdir()):
            return
        preview_dir.mkdir(parents=True, exist_ok=True)

        with Image.open(file_path) as img:
            for idx, frame in enumerate(ImageSequence.Iterator(img)):
                if idx >= 20:
                    break
                frame.convert("RGB").save(preview_dir / f"page_{idx + 1}.png", format="PNG")
    except Exception:
        pass


def _resolve_storage_path(storage_path: str) -> Path:
    p = Path(storage_path)
    if p.is_absolute():
        return p
    return PROJECT_ROOT / p


def _normalize_extracted_to_mongo_doc(
    rec: dict[str, Any],
    *,
    document_id: str,
    file_name: str,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    return {
        "documentId": document_id,
        "fileName": file_name,
        "sourceType": rec.get("source_type", "pdf"),
        "sourceLocation": rec.get("source_location") or {"page": 1, "sheet": None, "row": None},
        "invoiceNumber": rec.get("invoice_number"),
        "normalizedInvoiceNumber": rec.get("normalizedInvoiceNumber"),
        "dedupKey": rec.get("dedupKey"),
        "invoiceDate": rec.get("invoice_date"),
        "supplierName": rec.get("supplier_name"),
        "customerName": rec.get("customer_name"),
        "currency": rec.get("currency") or "USD",
        "subtotal": rec.get("subtotal"),
        "tax": rec.get("tax"),
        "total": rec.get("total"),
        "lineItems": rec.get("line_items") or [],
        "extractionMethod": rec.get("extraction_method", "llm"),
        "confidence": float(rec.get("confidence", 0.9)),
        "rawText": (rec.get("raw_text") or "")[:6000],
        "validationErrors": rec.get("validationErrors") or [],
        "needsReview": bool(rec.get("needsReview", False)),
        "manualCorrections": [],
        "createdAt": now,
        "updatedAt": now,
    }


def process_document_pipeline(
    repo: MongoRepository,
    document: dict[str, Any],
    *,
    enable_embeddings: bool = True,
    progress_cb: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run the full 5-stage pipeline for one MongoDB `document` record."""
    doc_oid = document["_id"]
    doc_id_str = str(doc_oid)
    file_name = document.get("fileName", "unknown")
    file_type = (document.get("fileType") or "").lower().lstrip(".")
    file_path = _resolve_storage_path(document["storagePath"])

    started_at = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    stage_timings: dict[str, int] = {}
    warnings: list[str] = []

    def report_progress(
        stage: str,
        current: int,
        total: int,
        percent: int,
        message: str,
        items_per_sec: float | None = None,
        eta_seconds: int | None = None,
    ) -> None:
        repo.update_document_progress(
            doc_oid,
            stage=stage,
            current=current,
            total=total,
            percent=percent,
            message=message,
            items_per_sec=items_per_sec,
            eta_seconds=eta_seconds,
        )
        if progress_cb:
            progress_cb(
                {
                    "stage": stage,
                    "current": current,
                    "total": total,
                    "percent": percent,
                    "message": message,
                }
            )

    try:
        # Clean previous records if this is a reprocess run
        repo.clear_previous_results_for_document(doc_id_str)

        # ==================================================================
        # STAGE 1: Security & Malware Guard (0% -> 5%)
        # ==================================================================
        s1_t0 = time.perf_counter()
        report_progress("security_scan", 0, 1, 2, f"Running malware & signature scan on {file_name}...")
        sec_report = scan_file(file_path, file_type)
        warnings.extend(sec_report.warnings)
        if file_type in ("tiff", "tif"):
            _save_tiff_preview(file_path, doc_id_str)
        stage_timings["security_scan_ms"] = int((time.perf_counter() - s1_t0) * 1000)
        report_progress("security_scan", 1, 1, 5, "Security scan passed.")

        # ==================================================================
        # STAGE 2: Parsing, OCR & AI Information Extraction (5% -> 75%)
        # ==================================================================
        s2_t0 = time.perf_counter()
        raw_records: list[dict[str, Any]] = []
        page_count: int | None = None
        sheet_names: list[str] = []
        preview_chunks: list[str] = []

        file_hash = document.get("fileHash")
        cached = repo.get_extraction_cache(file_hash)
        cached_vectors: list[list[float]] | None = None

        if cached and cached.get("rawRecords"):
            raw_records = cached["rawRecords"]
            page_count = cached.get("pageCount")
            sheet_names = cached.get("sheetNames") or []
            if cached.get("previewText"):
                preview_chunks = [cached["previewText"]]
            cached_vectors = cached.get("vectors")
            warnings.append("Used TTL-cached extraction (0 Gemini LLM calls).")
            if file_type == "pdf" and page_count and page_count > MAX_LLM_PAGES_PER_DOC:
                warnings.append(
                    f"Free-Tier API Notice: Processed {MAX_LLM_PAGES_PER_DOC} of {page_count} pages "
                    f"under the free-tier Gemini API demo limit. To process the full document, "
                    f"upgrade your Gemini API plan and increase MAX_LLM_PAGES_PER_DOC in .env."
                )
            report_progress(
                "extracting",
                len(raw_records),
                max(1, len(raw_records)),
                75,
                f"Loaded cached extraction ({len(raw_records)} record(s), 0 LLM calls).",
            )
        elif file_type == "pdf":
            page_count = get_pdf_page_count(file_path)
            effective_total = min(page_count, MAX_LLM_PAGES_PER_DOC)
            # Enable hybrid fast-path for large multi-page digital PDFs (>20 pages)
            allow_fast_path = page_count > 20
            last_push = 0.0
            extract_start = time.perf_counter()

            report_progress(
                "extracting",
                0,
                effective_total,
                6,
                f"Streaming {effective_total} of {page_count} PDF page(s)...",
            )

            for page_data in stream_pdf_pages(file_path):
                p_num = page_data.page_number
                if p_num > MAX_LLM_PAGES_PER_DOC:
                    break
                if page_data.is_scanned and page_data.image_bytes:
                    ocr_res = run_ocr_on_image_bytes(
                        page_data.image_bytes,
                        page_number=p_num,
                        total_pages=effective_total,
                    )
                    page_text = ocr_res.text
                    use_vision = ocr_res.confidence < 0.72 or len(page_text.strip()) < 40
                    extracted = extract_invoice_with_gemini(
                        page_text,
                        image_bytes=page_data.image_bytes,
                        use_vision=use_vision,
                        allow_fast_path=False,
                    )
                    if ocr_res.confidence < 0.75:
                        warnings.append(f"Page {p_num}: low OCR confidence ({ocr_res.confidence:.2f}), used Vision assist.")
                else:
                    page_text = page_data.text
                    extracted = extract_invoice_with_gemini(
                        page_text,
                        allow_fast_path=allow_fast_path,
                    )

                extracted["source_type"] = "pdf"
                extracted["source_location"] = {"page": p_num, "sheet": None, "row": None}
                extracted["raw_text"] = page_text
                raw_records.append(extracted)
                if len(preview_chunks) < 3:
                    preview_chunks.append(f"--- Page {p_num} ---\n{page_text[:1000]}")

                now_perf = time.perf_counter()
                if (now_perf - last_push) >= PROGRESS_UPDATE_INTERVAL_SEC or p_num == effective_total:
                    elapsed = max(0.001, now_perf - extract_start)
                    rate = p_num / elapsed
                    eta = int((effective_total - p_num) / rate) if rate > 0 else None
                    pct = 5 + int((p_num / max(1, effective_total)) * 70)
                    report_progress(
                        "extracting",
                        p_num,
                        effective_total,
                        pct,
                        f"Processed page {p_num} of {effective_total}...",
                        items_per_sec=rate,
                        eta_seconds=eta,
                    )
                    last_push = now_perf

            if page_count > MAX_LLM_PAGES_PER_DOC:
                warnings.append(
                    f"Free-Tier API Notice: Processed {MAX_LLM_PAGES_PER_DOC} of {page_count} pages "
                    f"under the free-tier Gemini API demo limit. To process the full document, "
                    f"upgrade your Gemini API plan and increase MAX_LLM_PAGES_PER_DOC in .env."
                )

        elif file_type in ("jpg", "jpeg", "png", "tiff", "tif"):
            report_progress("parsing", 0, 1, 10, f"Cleaning image & running OCR on {file_name}...")
            ocr_pages = process_image_file(file_path)
            page_count = len(ocr_pages)

            # Combine multi-page TIFF text so multi-page invoices keep all line items together!
            combined_text = "\n\n".join(
                f"--- Page {p.page_number} of {p.total_pages} ---\n{p.text}" for p in ocr_pages
            )
            avg_conf = sum(p.confidence for p in ocr_pages) / len(ocr_pages)
            use_vision = avg_conf < 0.75 or len(combined_text.strip()) < 50
            first_img_bytes = ocr_pages[0].image_bytes if ocr_pages else None

            report_progress("extracting", 1, page_count, 50, "Extracting structured invoice JSON with Gemini...")
            extracted = extract_invoice_with_gemini(
                combined_text,
                image_bytes=first_img_bytes,
                use_vision=use_vision,
                allow_fast_path=False,
            )
            extracted["source_type"] = "image"
            extracted["source_location"] = {
                "page": 1 if page_count == 1 else f"1-{page_count}",
                "sheet": None,
                "row": None,
            }
            extracted["raw_text"] = combined_text
            raw_records.append(extracted)
            preview_chunks.append(combined_text[:2500])

            report_progress("extracting", page_count, page_count, 75, f"OCR & AI extraction finished ({page_count} page(s)).")

        elif file_type in ("xlsx", "xls", "csv"):
            report_progress("parsing", 0, 1, 20, f"Parsing structured spreadsheet {file_name}...")
            sheet_res = process_spreadsheet_file(file_path, file_type)
            sheet_names = sheet_res.sheet_names
            warnings.extend(sheet_res.warnings)
            raw_records = sheet_res.records
            preview_chunks.append(sheet_res.raw_preview)
            report_progress(
                "extracting",
                len(raw_records),
                max(1, len(raw_records)),
                75,
                f"Parsed {len(raw_records)} row(s) across {len(sheet_res.parsed_sheets)} sheet(s).",
            )
        else:
            raise SecurityScanError("UNSUPPORTED_FILE_TYPE", f"Unsupported file type: {file_type}")

        stage_timings["extract_ms"] = int((time.perf_counter() - s2_t0) * 1000)

        # ==================================================================
        # STAGE 3: Deterministic Validation & 3-Tier Deduplication (75% -> 88%)
        # ==================================================================
        s3_t0 = time.perf_counter()
        report_progress("validating", 0, len(raw_records), 78, "Running Decimal math validation & indexed dedup...")

        candidate_dedup_keys = [
            k
            for k in (compute_dedup_key(r.get("supplier_name"), r.get("invoice_number")) for r in raw_records)
            if k
        ]
        existing_dedup_map = repo.find_existing_by_dedup_keys(candidate_dedup_keys, exclude_document_id=doc_id_str)
        validated_records = validate_and_deduplicate_batch(raw_records, existing_by_dedup_key=existing_dedup_map)

        mongo_invoice_docs = [
            _normalize_extracted_to_mongo_doc(r, document_id=doc_id_str, file_name=file_name)
            for r in validated_records
        ]
        saved_invoices = repo.insert_invoices_bulk(mongo_invoice_docs)
        stage_timings["validate_ms"] = int((time.perf_counter() - s3_t0) * 1000)
        report_progress("validating", len(saved_invoices), max(1, len(saved_invoices)), 88, "Validation & deduplication complete.")

        # ==================================================================
        # STAGE 4: Cross-Verification (PDF <-> PDF & PDF <-> Excel) (88% -> 94%)
        # ==================================================================
        s4_t0 = time.perf_counter()
        report_progress("cross_verifying", 0, len(saved_invoices), 90, "Running PDF <-> PDF and PDF <-> Excel cross-verification...")

        norm_inv_nos = [inv["normalizedInvoiceNumber"] for inv in saved_invoices if inv.get("normalizedInvoiceNumber")]
        existing_inv_map = repo.find_existing_by_invoice_numbers(norm_inv_nos, exclude_document_id=doc_id_str)

        verifications, flag_updates = build_cross_verifications(
            saved_invoices,
            existing_inv_map,
            current_doc_id=doc_id_str,
            current_file_name=file_name,
        )
        repo.insert_cross_verifications_bulk(verifications)
        for inv_id_str, err_obj in flag_updates:
            repo.flag_invoice_with_error(inv_id_str, err_obj)
            # Also reflect on in-memory saved_invoices for accurate flagged_count & embedding summary
            for si in saved_invoices:
                if str(si["_id"]) == inv_id_str:
                    si["needsReview"] = True
                    si["validationErrors"].append(err_obj)

        stage_timings["cross_verify_ms"] = int((time.perf_counter() - s4_t0) * 1000)
        report_progress("cross_verifying", len(saved_invoices), max(1, len(saved_invoices)), 94, f"Cross-verified {len(verifications)} link(s).")

        # ==================================================================
        # STAGE 5: Gemini 768D Embeddings -> ChromaDB + MongoDB (94% -> 100%)
        # ==================================================================
        s5_t0 = time.perf_counter()
        embed_info = {"indexed": 0, "skipped": 0, "warning": None, "vectors": []}
        if enable_embeddings and saved_invoices:
            report_progress("indexing", 0, len(saved_invoices), 96, "Generating Gemini 768D embeddings for semantic search...")
            embed_info = index_invoices_embeddings(
                saved_invoices,
                mongo_embeddings_col=repo.embeddings,
                cached_vectors=cached_vectors,
            )
            if embed_info.get("warning"):
                warnings.append(str(embed_info["warning"]))
        stage_timings["embed_ms"] = int((time.perf_counter() - s5_t0) * 1000)

        # Save/refresh TTL extraction cache so Reprocess & re-uploads cost 0 Gemini calls
        if file_hash and raw_records:
            vectors_to_cache = embed_info.get("vectors") or cached_vectors
            repo.save_extraction_cache(
                file_hash,
                page_count=page_count,
                sheet_names=sheet_names,
                raw_records=raw_records,
                preview_text="\n".join(preview_chunks),
                vectors=vectors_to_cache if vectors_to_cache else None,
            )

        total_duration_ms = int((time.perf_counter() - t0) * 1000)
        flagged_count = sum(1 for inv in saved_invoices if inv.get("needsReview"))

        history_entry = {
            "startedAt": started_at,
            "finishedAt": datetime.now(timezone.utc),
            "status": "completed",
            "durationMs": total_duration_ms,
            "stageTimings": stage_timings,
            "invoiceCount": len(saved_invoices),
            "flaggedCount": flagged_count,
            "crossVerificationsCount": len(verifications),
            "embeddingsIndexed": embed_info.get("indexed", 0),
        }

        repo.finalize_document_success(
            doc_oid,
            page_count=page_count,
            sheet_names=sheet_names,
            invoice_count=len(saved_invoices),
            flagged_count=flagged_count,
            extracted_text_preview="\n".join(preview_chunks),
            security_checks=sec_report.checks_passed,
            warnings=warnings,
            history_entry=history_entry,
        )

        return {
            "status": "completed",
            "durationMs": total_duration_ms,
            "invoiceCount": len(saved_invoices),
            "flaggedCount": flagged_count,
            "crossVerifications": len(verifications),
            "embeddingsIndexed": embed_info.get("indexed", 0),
            "stageTimings": stage_timings,
        }

    except (SecurityScanError, CorruptedFileError) as exc:
        total_duration_ms = int((time.perf_counter() - t0) * 1000)
        history_entry = {
            "startedAt": started_at,
            "finishedAt": datetime.now(timezone.utc),
            "status": "failed",
            "durationMs": total_duration_ms,
            "errorCode": exc.code,
            "errorMessage": exc.message,
        }
        repo.finalize_document_failure(
            doc_oid,
            error_code=exc.code,
            error_message=exc.message,
            history_entry=history_entry,
        )
        return {
            "status": "failed",
            "durationMs": total_duration_ms,
            "errorCode": exc.code,
            "errorMessage": exc.message,
        }

    except Exception as exc:
        total_duration_ms = int((time.perf_counter() - t0) * 1000)
        err_msg = f"{type(exc).__name__}: {exc}"
        history_entry = {
            "startedAt": started_at,
            "finishedAt": datetime.now(timezone.utc),
            "status": "failed",
            "durationMs": total_duration_ms,
            "errorCode": "PROCESSING_ERROR",
            "errorMessage": err_msg,
        }
        repo.finalize_document_failure(
            doc_oid,
            error_code="PROCESSING_ERROR",
            error_message=err_msg,
            history_entry=history_entry,
        )
        return {
            "status": "failed",
            "durationMs": total_duration_ms,
            "errorCode": "PROCESSING_ERROR",
            "errorMessage": err_msg,
        }
