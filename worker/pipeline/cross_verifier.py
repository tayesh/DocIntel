"""Cross-Verification Engine: PDF <-> PDF and PDF <-> Excel/CSV Reconciliation.

Uses MongoDB's indexed `normalizedInvoiceNumber` batch lookup so reconciling
1,000 PDF pages against 1,000 Excel rows runs in milliseconds!

Detects:
  - PDF <-> PDF conflicts (e.g. duplicate/revised PDFs with different totals or line items)
  - PDF <-> Excel/CSV matches & discrepancies (e.g. PDF says 954.00 EUR, Excel says 994.00 EUR)
  - Unmatched Excel ledger rows (present in spreadsheet with no matching uploaded PDF)
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from worker.config import MATH_TOLERANCE

TOLERANCE = Decimal(MATH_TOLERANCE)


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _is_doc_source(source_type: str | None) -> bool:
    return source_type in ("pdf", "image")


def _compare_records(src: dict[str, Any], tgt: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare key financial fields between two matched invoice records."""
    diffs: list[dict[str, Any]] = []

    for field_name in ("subtotal", "tax", "total"):
        v1 = _dec(src.get(field_name))
        v2 = _dec(tgt.get(field_name))
        if v1 is not None and v2 is not None and abs(v1 - v2) > TOLERANCE:
            diffs.append(
                {
                    "field": field_name,
                    "sourceValue": float(v1),
                    "targetValue": float(v2),
                    "difference": float((v2 - v1).quantize(Decimal("0.01"))),
                }
            )

    c1 = (src.get("currency") or "").upper()
    c2 = (tgt.get("currency") or "").upper()
    if c1 and c2 and c1 != c2:
        diffs.append(
            {
                "field": "currency",
                "sourceValue": c1,
                "targetValue": c2,
                "difference": None,
            }
        )

    return diffs


def build_cross_verifications(
    new_invoices: list[dict[str, Any]],
    existing_by_inv_no: dict[str, list[dict[str, Any]]],
    current_doc_id: str,
    current_file_name: str,
) -> tuple[list[dict[str, Any]], list[tuple[str, dict[str, Any]]]]:
    """Compare newly saved invoices against existing invoices in MongoDB.

    Returns:
      - cross_verifications: list of crossVerification docs to insert/upsert
      - invoice_flag_updates: list of (invoice_id_str, validation_error_dict) to flag
    """
    verifications: list[dict[str, Any]] = []
    flag_updates: list[tuple[str, dict[str, Any]]] = []
    now = datetime.now(timezone.utc)

    for inv in new_invoices:
        norm_no = inv.get("normalizedInvoiceNumber")
        if not norm_no:
            continue

        peers = [p for p in existing_by_inv_no.get(norm_no, []) if str(p["_id"]) != str(inv["_id"])]
        curr_is_doc = _is_doc_source(inv.get("sourceType"))

        doc_peers = [p for p in peers if _is_doc_source(p.get("sourceType"))]
        sheet_peers = [p for p in peers if not _is_doc_source(p.get("sourceType"))]

        if curr_is_doc:
            # 1. PDF <-> PDF cross-verification (different documents or duplicate pages)
            for peer in doc_peers:
                diffs = _compare_records(inv, peer)
                status = "mismatch" if diffs else "matched"
                verifications.append(
                    {
                        "type": "pdf_vs_pdf",
                        "invoiceNumber": inv.get("invoiceNumber"),
                        "normalizedInvoiceNumber": norm_no,
                        "sourceInvoiceId": str(inv["_id"]),
                        "sourceDocumentId": current_doc_id,
                        "sourceFileName": current_file_name,
                        "sourceLocation": inv.get("sourceLocation"),
                        "targetInvoiceId": str(peer["_id"]),
                        "targetDocumentId": str(peer.get("documentId")),
                        "targetFileName": peer.get("fileName", ""),
                        "targetLocation": peer.get("sourceLocation"),
                        "status": status,
                        "discrepancies": diffs,
                        "checkedAt": now,
                    }
                )
                if diffs:
                    err = {
                        "code": "CROSS_VERIFY_PDF_CONFLICT",
                        "field": diffs[0]["field"],
                        "severity": "error",
                        "message": (
                            f"PDF-vs-PDF conflict with '{peer.get('fileName', '')}': "
                            + "; ".join(f"{d['field']} ({d['sourceValue']} vs {d['targetValue']})" for d in diffs)
                        ),
                        "expected": diffs[0]["targetValue"],
                        "actual": diffs[0]["sourceValue"],
                        "relatedDocumentId": str(peer.get("documentId")) if peer.get("documentId") else None,
                        "relatedFileName": peer.get("fileName", ""),
                    }
                    # Keep the first-uploaded original PDF unflagged; flag the conflicting duplicate
                    flag_updates.append((str(inv["_id"]), err))

            # 2. PDF <-> Excel/CSV cross-verification
            for sheet_peer in sheet_peers:
                diffs = _compare_records(inv, sheet_peer)
                status = "mismatch" if diffs else "matched"
                verifications.append(
                    {
                        "type": "pdf_vs_excel",
                        "invoiceNumber": inv.get("invoiceNumber"),
                        "normalizedInvoiceNumber": norm_no,
                        "sourceInvoiceId": str(inv["_id"]),
                        "sourceDocumentId": current_doc_id,
                        "sourceFileName": current_file_name,
                        "sourceLocation": inv.get("sourceLocation"),
                        "targetInvoiceId": str(sheet_peer["_id"]),
                        "targetDocumentId": str(sheet_peer.get("documentId")),
                        "targetFileName": sheet_peer.get("fileName", ""),
                        "targetLocation": sheet_peer.get("sourceLocation"),
                        "status": status,
                        "discrepancies": diffs,
                        "checkedAt": now,
                    }
                )
                if diffs:
                    summary_txt = "; ".join(
                        f"{d['field']} (PDF: {d['sourceValue']} vs Sheet: {d['targetValue']})" for d in diffs
                    )
                    err_pdf = {
                        "code": "CROSS_VERIFY_EXCEL_MISMATCH",
                        "field": diffs[0]["field"],
                        "severity": "error",
                        "message": f"PDF-vs-Excel mismatch with '{sheet_peer.get('fileName', '')}': {summary_txt}",
                        "expected": diffs[0]["targetValue"],
                        "actual": diffs[0]["sourceValue"],
                        "relatedDocumentId": str(sheet_peer.get("documentId")) if sheet_peer.get("documentId") else None,
                        "relatedFileName": sheet_peer.get("fileName", ""),
                    }
                    err_sheet = {
                        "code": "CROSS_VERIFY_EXCEL_MISMATCH",
                        "field": diffs[0]["field"],
                        "severity": "error",
                        "message": f"PDF-vs-Excel mismatch with '{current_file_name}': {summary_txt}",
                        "expected": diffs[0]["sourceValue"],
                        "actual": diffs[0]["targetValue"],
                        "relatedDocumentId": current_doc_id,
                        "relatedFileName": current_file_name,
                    }
                    flag_updates.append((str(inv["_id"]), err_pdf))
                    flag_updates.append((str(sheet_peer["_id"]), err_sheet))
        else:
            # Current record is from Excel/CSV -> reconcile against uploaded PDFs/images
            if doc_peers:
                for doc_peer in doc_peers:
                    diffs = _compare_records(doc_peer, inv)
                    status = "mismatch" if diffs else "matched"
                    verifications.append(
                        {
                            "type": "pdf_vs_excel",
                            "invoiceNumber": inv.get("invoiceNumber"),
                            "normalizedInvoiceNumber": norm_no,
                            "sourceInvoiceId": str(doc_peer["_id"]),
                            "sourceDocumentId": str(doc_peer.get("documentId")),
                            "sourceFileName": doc_peer.get("fileName", ""),
                            "sourceLocation": doc_peer.get("sourceLocation"),
                            "targetInvoiceId": str(inv["_id"]),
                            "targetDocumentId": current_doc_id,
                            "targetFileName": current_file_name,
                            "targetLocation": inv.get("sourceLocation"),
                            "status": status,
                            "discrepancies": diffs,
                            "checkedAt": now,
                        }
                    )
                    if diffs:
                        summary_txt = "; ".join(
                            f"{d['field']} (PDF: {d['sourceValue']} vs Sheet: {d['targetValue']})" for d in diffs
                        )
                        err_sheet = {
                            "code": "CROSS_VERIFY_EXCEL_MISMATCH",
                            "field": diffs[0]["field"],
                            "severity": "error",
                            "message": f"PDF-vs-Excel mismatch with '{doc_peer.get('fileName', '')}': {summary_txt}",
                            "expected": diffs[0]["sourceValue"],
                            "actual": diffs[0]["targetValue"],
                            "relatedDocumentId": str(doc_peer.get("documentId")) if doc_peer.get("documentId") else None,
                            "relatedFileName": doc_peer.get("fileName", ""),
                        }
                        err_pdf = {
                            "code": "CROSS_VERIFY_EXCEL_MISMATCH",
                            "field": diffs[0]["field"],
                            "severity": "error",
                            "message": f"PDF-vs-Excel mismatch with '{current_file_name}': {summary_txt}",
                            "expected": diffs[0]["targetValue"],
                            "actual": diffs[0]["sourceValue"],
                            "relatedDocumentId": current_doc_id,
                            "relatedFileName": current_file_name,
                        }
                        flag_updates.append((str(inv["_id"]), err_sheet))
                        flag_updates.append((str(doc_peer["_id"]), err_pdf))
            else:
                # Ledger row exists in Excel/CSV, but no corresponding PDF has been uploaded yet
                verifications.append(
                    {
                        "type": "pdf_vs_excel",
                        "invoiceNumber": inv.get("invoiceNumber"),
                        "normalizedInvoiceNumber": norm_no,
                        "sourceInvoiceId": None,
                        "sourceDocumentId": None,
                        "sourceFileName": None,
                        "sourceLocation": None,
                        "targetInvoiceId": str(inv["_id"]),
                        "targetDocumentId": current_doc_id,
                        "targetFileName": current_file_name,
                        "targetLocation": inv.get("sourceLocation"),
                        "status": "missing_counterpart",
                        "discrepancies": [
                            {
                                "field": "invoice_number",
                                "sourceValue": None,
                                "targetValue": inv.get("invoiceNumber"),
                                "difference": "No matching PDF/image invoice uploaded",
                            }
                        ],
                        "checkedAt": now,
                    }
                )

    return verifications, flag_updates
