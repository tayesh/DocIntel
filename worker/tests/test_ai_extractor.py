"""Automated tests for Task 2: Fast-path structured parser & mocked Gemini extractor."""

from __future__ import annotations

from worker.pipeline.ai_extractor import try_structured_fast_extract


def test_fast_extract_does_not_confuse_tax_invoice_header_with_tax_line():
    sample_text = """
    CloudScale Hosting Corp.
    TAX INVOICE / COMMERCIAL BILLING STATEMENT
    INVOICE
    Bill To:
    Apex Retail Holdings Inc.
    Invoice Number: BUNDLE-2026-0001
    Invoice Date:
    2026-11-02
    Currency:
    USD
    Description
    Qty
    Unit Price
    Line Total
    Monthly Service Retainer - Unit #1
    2
    $125.00
    $250.00
    Account Maintenance Fee
    2
    $45.00
    $90.00
    Subtotal:
    $340.00
    Tax:
    $27.20
    TOTAL DUE:
    $367.20
    """
    parsed = try_structured_fast_extract(sample_text)
    assert parsed is not None
    assert parsed["invoice_number"] == "BUNDLE-2026-0001"
    assert parsed["supplier_name"] == "CloudScale Hosting Corp."
    assert parsed["subtotal"] == 340.00
    assert parsed["tax"] == 27.20
    assert parsed["total"] == 367.20
    assert len(parsed["line_items"]) == 2
