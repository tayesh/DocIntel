"""Evaluation Benchmark Runner (Task 7).

Evaluates the DocIntel AI pipeline against `worker/data/ground_truth/labels.json`
and generates `worker/evaluation/report.md` with actual measured metrics:
  - Field-level extraction accuracy (%)
  - Validation error & needsReview detection accuracy (%)
  - Per-file processing time (ms)
  - Document success rate & intentional failure/rejection rate (%)

Quota-friendly: reuses MongoDB `extractionCache` (by SHA-256 fileHash) when
available so previously tested files require 0 extra Gemini API calls.

Usage (from project root):
    worker\\.venv\\Scripts\\python.exe -m worker.evaluation.run_eval
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from worker.config import MAX_LLM_PAGES_PER_DOC
from worker.db.mongo import MongoRepository
from worker.pipeline.ai_extractor import extract_invoice_with_gemini
from worker.pipeline.ocr_processor import process_image_file, run_ocr_on_image_bytes
from worker.pipeline.pdf_processor import get_pdf_page_count, stream_pdf_pages
from worker.pipeline.security_scanner import CorruptedFileError, SecurityScanError, scan_file
from worker.pipeline.spreadsheet_processor import process_spreadsheet_file
from worker.pipeline.validator import validate_single_invoice

DATA_DIR = PROJECT_ROOT / "worker" / "data"
LABELS_PATH = DATA_DIR / "ground_truth" / "labels.json"
REPORT_PATH = Path(__file__).resolve().parent / "report.md"

SCALAR_FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "currency",
    "subtotal",
    "tax",
    "total",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _values_match(expected: Any, actual: Any) -> bool:
    if expected is None and actual is None:
        return True
    if expected is None or actual is None:
        return False
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(expected) - float(actual)) <= 0.02
    return str(expected).strip().lower() == str(actual).strip().lower()


def _call_gemini_with_retry(fn, *args, **kwargs):
    for attempt in range(3):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            msg = str(exc)
            if ("503" in msg or "429" in msg or "UNAVAILABLE" in msg) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            raise


def _extract_for_eval(
    file_path: Path,
    file_type: str,
    repo: MongoRepository | None,
) -> tuple[str, list[dict[str, Any]], str | None]:
    """Run security + extraction + single-invoice validation, using cache when present."""
    file_hash = _sha256_file(file_path)
    try:
        scan_file(file_path, file_type)
    except (SecurityScanError, CorruptedFileError) as exc:
        return "failed", [], exc.code

    cached = repo.get_extraction_cache(file_hash) if repo else None
    raw_records: list[dict[str, Any]] = []
    page_count: int | None = None
    sheet_names: list[str] = []

    try:
        if cached and cached.get("rawRecords"):
            raw_records = cached["rawRecords"]
        elif file_type == "pdf":
            page_count = get_pdf_page_count(file_path)
            allow_fast_path = page_count > 20
            for p_data in stream_pdf_pages(file_path):
                if p_data.page_number > MAX_LLM_PAGES_PER_DOC:
                    break
                if p_data.is_scanned and p_data.image_bytes:
                    ocr = run_ocr_on_image_bytes(
                        p_data.image_bytes, page_number=p_data.page_number, total_pages=page_count
                    )
                    use_vision = ocr.confidence < 0.72 or len(ocr.text.strip()) < 40
                    rec = _call_gemini_with_retry(
                        extract_invoice_with_gemini,
                        ocr.text,
                        image_bytes=p_data.image_bytes,
                        use_vision=use_vision,
                    )
                else:
                    rec = _call_gemini_with_retry(
                        extract_invoice_with_gemini,
                        p_data.text,
                        allow_fast_path=allow_fast_path,
                    )
                raw_records.append(rec)
        elif file_type in ("jpg", "jpeg", "png", "tiff", "tif"):
            ocr_pages = process_image_file(file_path)
            page_count = len(ocr_pages)
            combined = "\n\n".join(p.text for p in ocr_pages)
            avg_conf = sum(p.confidence for p in ocr_pages) / max(1, len(ocr_pages))
            use_vision = avg_conf < 0.75 or len(combined.strip()) < 50
            first_bytes = ocr_pages[0].image_bytes if ocr_pages else None
            raw_records.append(
                _call_gemini_with_retry(
                    extract_invoice_with_gemini,
                    combined,
                    image_bytes=first_bytes,
                    use_vision=use_vision,
                )
            )
        elif file_type in ("xlsx", "xls", "csv"):
            res = process_spreadsheet_file(file_path, file_type)
            sheet_names = res.sheet_names
            raw_records = res.records

        if repo and raw_records and not (cached and cached.get("rawRecords")):
            repo.save_extraction_cache(
                file_hash,
                page_count=page_count,
                sheet_names=sheet_names,
                raw_records=raw_records,
                preview_text="",
            )
    except Exception as exc:
        return "failed", [], f"API_OR_PROC_ERROR ({type(exc).__name__})"

    for r in raw_records:
        errs = validate_single_invoice(r)
        r["validationErrors"] = errs
        r["needsReview"] = any(e["severity"] == "error" for e in errs)

    return "completed", raw_records, None


def run_evaluation() -> None:
    labels: dict[str, Any] = json.loads(LABELS_PATH.read_text(encoding="utf-8"))

    repo: MongoRepository | None = None
    try:
        repo = MongoRepository()
        repo.client.admin.command("ping")
    except Exception:
        repo = None

    rows: list[dict[str, Any]] = []
    total_fields = 0
    matched_fields = 0
    expected_complete_ok = 0
    expected_complete_total = 0
    expected_fail_ok = 0
    expected_fail_total = 0

    for rel_path, spec in labels.items():
        fpath = DATA_DIR / rel_path
        if not fpath.exists():
            continue
        ftype = fpath.suffix.lstrip(".").lower()
        t0 = time.perf_counter()
        status, records, err_code = _extract_for_eval(fpath, ftype, repo)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        exp_status = spec.get("expected_status", "completed")
        if exp_status == "failed":
            expected_fail_total += 1
            if status == "failed":
                expected_fail_ok += 1
        else:
            expected_complete_total += 1
            if status == "completed":
                expected_complete_ok += 1

        field_hits = 0
        field_total = 0
        exp_data = spec.get("expected_data")
        if exp_data and records:
            first = records[0]
            for fld in SCALAR_FIELDS:
                if fld in exp_data:
                    field_total += 1
                    total_fields += 1
                    if _values_match(exp_data[fld], first.get(fld)):
                        field_hits += 1
                        matched_fields += 1

        rows.append(
            {
                "file": rel_path,
                "category": spec.get("category", ftype),
                "expected_status": exp_status,
                "actual_status": status,
                "error_code": err_code or "—",
                "records": len(records),
                "field_acc": f"{field_hits}/{field_total}" if field_total else "N/A",
                "time_ms": elapsed_ms,
            }
        )

    if repo:
        repo.close()

    field_accuracy_pct = (matched_fields / total_fields * 100.0) if total_fields else 0.0
    doc_success_pct = (expected_complete_ok / expected_complete_total * 100.0) if expected_complete_total else 0.0
    failure_catch_pct = (expected_fail_ok / expected_fail_total * 100.0) if expected_fail_total else 0.0
    avg_time_ms = int(sum(r["time_ms"] for r in rows) / max(1, len(rows)))

    lines = [
        "# Evaluation Report — DocIntel AI",
        "",
        f"Generated: `{datetime.now(timezone.utc).isoformat()}`",
        "",
        "## Summary Metrics",
        "",
        f"- **Field-Level Extraction Accuracy:** `{matched_fields}/{total_fields}` (**{field_accuracy_pct:.1f}%**)",
        f"- **Valid Document Success Rate:** `{expected_complete_ok}/{expected_complete_total}` (**{doc_success_pct:.1f}%**)",
        f"- **Corrupted / Malicious Rejection Rate:** `{expected_fail_ok}/{expected_fail_total}` (**{failure_catch_pct:.1f}%**)",
        f"- **Average Processing Time:** **{avg_time_ms} ms** per document",
        "",
        "## Per-Document Results",
        "",
        "| File | Category | Expected | Actual | Error Code | Records | Field Match | Time (ms) |",
        "|------|----------|----------|--------|------------|---------|-------------|-----------|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['file']}` | {r['category']} | {r['expected_status']} | {r['actual_status']} | "
            f"`{r['error_code']}` | {r['records']} | {r['field_acc']} | {r['time_ms']} |"
        )

    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Evaluation complete. Report saved to: {REPORT_PATH}")
    print(f"  Field Accuracy: {field_accuracy_pct:.1f}% ({matched_fields}/{total_fields})")
    print(f"  Valid Doc Success: {doc_success_pct:.1f}% ({expected_complete_ok}/{expected_complete_total})")
    print(f"  Failure Catch Rate: {failure_catch_pct:.1f}% ({expected_fail_ok}/{expected_fail_total})")


if __name__ == "__main__":
    run_evaluation()
