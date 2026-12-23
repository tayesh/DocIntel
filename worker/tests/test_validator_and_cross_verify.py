"""Automated tests for Task 3: Deterministic Decimal Validation, 3-Tier Dedup & Cross-Verification."""

from __future__ import annotations

from worker.pipeline.cross_verifier import build_cross_verifications
from worker.pipeline.validator import (
    compute_dedup_key,
    validate_and_deduplicate_batch,
    validate_single_invoice,
)


def test_valid_invoice_passes_all_checks():
    rec = {
        "invoice_number": "INV-100",
        "invoice_date": "2026-11-05",
        "supplier_name": "Northstar LLC",
        "customer_name": "Apex Inc.",
        "subtotal": 100.0,
        "tax": 8.0,
        "total": 108.0,
        "line_items": [
            {"description": "Widget", "quantity": 2, "unit_price": 50.0, "amount": 100.0}
        ],
    }
    errors = validate_single_invoice(rec)
    assert errors == []


def test_math_errors_impossible_date_and_negative_tax():
    rec = {
        "invoice_number": "INV-ERR",
        "invoice_date": "2026-02-30",  # Impossible calendar date
        "supplier_name": "Bad Math Co",
        "customer_name": "Apex Inc.",
        "subtotal": 100.0,
        "tax": -5.0,
        "total": 150.0,
        "line_items": [
            {"description": "Item", "quantity": 2, "unit_price": 40.0, "amount": 90.0}
        ],
    }
    codes = {e["code"] for e in validate_single_invoice(rec)}
    assert "INVALID_INVOICE_DATE" in codes
    assert "INVALID_NEGATIVE_TAX" in codes
    assert "LINE_ITEM_CALC_ERROR" in codes
    assert "LINE_ITEMS_SUBTOTAL_MISMATCH" in codes
    assert "TOTAL_MISMATCH" in codes


def test_tier2_intra_document_dedup_keeps_first_as_original():
    r1 = {
        "invoice_number": "INV-DUP-1",
        "invoice_date": "2026-11-05",
        "supplier_name": "Vendor A",
        "customer_name": "Client",
        "subtotal": 50.0,
        "tax": 5.0,
        "total": 55.0,
        "source_location": {"page": 1},
    }
    r2 = {**r1, "source_location": {"page": 2}}
    out = validate_and_deduplicate_batch([r1, r2], existing_by_dedup_key={})
    assert out[0]["needsReview"] is False
    assert out[1]["needsReview"] is True
    assert any(e["code"] == "DUPLICATE_INVOICE_DETECTED" for e in out[1]["validationErrors"])


def test_cross_verifier_flags_only_newer_pdf_on_conflict():
    dkey = compute_dedup_key("Vendor A", "INV-2026-1004")
    assert dkey is not None

    new_inv = {
        "_id": "inv_b",
        "documentId": "doc_b",
        "fileName": "04_duplicate_invoice_b.pdf",
        "sourceType": "pdf",
        "sourceLocation": {"page": 1},
        "invoiceNumber": "INV-2026-1004",
        "normalizedInvoiceNumber": "inv-2026-1004",
        "currency": "USD",
        "subtotal": 3150.0,
        "tax": 252.0,
        "total": 3402.0,
    }
    existing_map = {
        "inv-2026-1004": [
            {
                "_id": "inv_a",
                "documentId": "doc_a",
                "fileName": "04_duplicate_invoice_a.pdf",
                "sourceType": "pdf",
                "sourceLocation": {"page": 1},
                "invoiceNumber": "INV-2026-1004",
                "normalizedInvoiceNumber": "inv-2026-1004",
                "currency": "USD",
                "subtotal": 3000.0,
                "tax": 240.0,
                "total": 3240.0,
            }
        ]
    }
    verifs, flags = build_cross_verifications(
        [new_inv], existing_map, current_doc_id="doc_b", current_file_name="04_duplicate_invoice_b.pdf"
    )
    assert len(verifs) == 1
    assert verifs[0]["type"] == "pdf_vs_pdf"
    assert verifs[0]["status"] == "mismatch"
    # Only the newer duplicate (inv_b) gets flagged; original inv_a stays clean
    assert len(flags) == 1
    assert flags[0][0] == "inv_b"
    assert flags[0][1]["relatedDocumentId"] == "doc_a"
