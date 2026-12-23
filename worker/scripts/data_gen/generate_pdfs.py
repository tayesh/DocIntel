"""Generate digital PDF sample invoices with realistic variations.

Produces:
  1. 01_clean_invoice.pdf         - Standard clean digital invoice (selectable text)
  2. 02_math_error_invoice.pdf    - Subtotal + tax != printed total (validation test)
  3. 03_missing_fields_invoice.pdf- Missing invoice #, customer, tax (anti-hallucination test)
  4. 04_duplicate_invoice_a.pdf   - Original invoice for PDF-vs-PDF cross-verification
  5. 04_duplicate_invoice_b.pdf   - Duplicate/revised invoice with altered line item & total
  6. 05_multipage_bundle.pdf      - Multi-page PDF bundling multiple invoices (configurable page count)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from datasets import (
    CLEAN_INVOICE,
    DUPLICATE_INVOICE_ORIGINAL,
    DUPLICATE_INVOICE_REVISED,
    MATH_ERROR_INVOICE,
    MISSING_FIELDS_INVOICE,
)

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£"}


def _fmt_money(amount: float | None, currency: str) -> str:
    if amount is None:
        return ""
    sym = CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    if amount < 0:
        return f"-{sym}{abs(amount):,.2f}"
    return f"{sym}{amount:,.2f}"


def draw_invoice_page(
    c: canvas.Canvas,
    invoice: dict[str, Any],
    *,
    watermark: str | None = None,
    page_note: str | None = None,
) -> None:
    """Draw a single clean business invoice onto the current ReportLab page."""
    width, height = letter
    margin = 0.75 * inch
    currency = invoice.get("currency") or "USD"

    # Optional subtle header tag (e.g., "REVISED COPY")
    if watermark:
        c.saveState()
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(colors.HexColor("#B91C1C"))
        c.drawRightString(width - margin, height - 0.5 * inch, watermark)
        c.restoreState()

    # Header bar
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(margin, height - 1.45 * inch, width - 2 * margin, 0.75 * inch, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(margin + 14, height - 1.05 * inch, invoice.get("supplier_name") or "UNKNOWN SUPPLIER")
    c.setFont("Helvetica", 10)
    c.drawString(margin + 14, height - 1.28 * inch, "TAX INVOICE / COMMERCIAL BILLING STATEMENT")

    c.setFont("Helvetica-Bold", 20)
    c.drawRightString(width - margin - 14, height - 1.15 * inch, "INVOICE")

    # Metadata block
    y = height - 1.85 * inch
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(margin, y, "Bill To:")
    c.setFont("Helvetica", 10)
    customer = invoice.get("customer_name")
    c.drawString(margin, y - 16, customer if customer else "[NOT PROVIDED]")
    c.drawString(margin, y - 30, "400 Commerce Park Blvd, Suite 300")

    right_label_x = width - margin - 2.3 * inch
    right_val_x = width - margin

    meta_rows = [
        ("Invoice Number:", invoice.get("invoice_number") or ""),
        ("Invoice Date:", invoice.get("invoice_date") or ""),
        ("Currency:", currency),
    ]
    for idx, (label, value) in enumerate(meta_rows):
        row_y = y - idx * 16
        c.setFont("Helvetica-Bold", 10)
        c.drawString(right_label_x, row_y, label)
        c.setFont("Helvetica", 10)
        c.drawRightString(right_val_x, row_y, value if value else "—")

    # Line items table header
    table_y = y - 78
    col_desc = margin + 8
    col_qty = width - margin - 2.4 * inch
    col_unit = width - margin - 1.4 * inch
    col_amt = width - margin - 8

    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(margin, table_y - 6, width - 2 * margin, 22, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(col_desc, table_y + 2, "Description")
    c.drawRightString(col_qty, table_y + 2, "Qty")
    c.drawRightString(col_unit, table_y + 2, "Unit Price")
    c.drawRightString(col_amt, table_y + 2, "Line Total")

    # Line items rows
    curr_y = table_y - 24
    c.setFont("Helvetica", 9.5)
    for idx, item in enumerate(invoice["line_items"]):
        if idx % 2 == 1:
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(margin, curr_y - 5, width - 2 * margin, 20, fill=1, stroke=0)
        c.setFillColor(colors.black)
        c.drawString(col_desc, curr_y + 1, str(item["description"]))
        c.drawRightString(col_qty, curr_y + 1, str(item["quantity"]))
        c.drawRightString(col_unit, curr_y + 1, _fmt_money(item["unit_price"], currency))
        c.drawRightString(col_amt, curr_y + 1, _fmt_money(item["amount"], currency))
        curr_y -= 22

    # Divider line
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.line(margin, curr_y + 8, width - margin, curr_y + 8)

    # Totals block
    totals_y = curr_y - 16
    totals_label_x = width - margin - 2.0 * inch

    c.setFont("Helvetica", 10)
    c.drawString(totals_label_x, totals_y, "Subtotal:")
    c.drawRightString(col_amt, totals_y, _fmt_money(invoice.get("subtotal"), currency))

    totals_y -= 18
    tax_val = invoice.get("tax")
    c.drawString(totals_label_x, totals_y, "Tax:")
    c.drawRightString(col_amt, totals_y, _fmt_money(tax_val, currency) if tax_val is not None else "—")

    totals_y -= 22
    c.setFillColor(colors.HexColor("#0F172A"))
    c.rect(totals_label_x - 8, totals_y - 6, width - margin - totals_label_x + 8, 24, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(totals_label_x, totals_y + 2, "TOTAL DUE:")
    c.drawRightString(col_amt, totals_y + 2, _fmt_money(invoice.get("total"), currency))

    # Footer
    c.setFillColor(colors.HexColor("#64748B"))
    c.setFont("Helvetica", 8.5)
    c.drawString(margin, 0.85 * inch, "Payment Terms: Net 30 Days. Please reference invoice number on wire transfer.")
    if page_note:
        c.drawRightString(width - margin, 0.85 * inch, page_note)


def generate_single_pdf(
    output_path: Path,
    invoice: dict[str, Any],
    *,
    watermark: str | None = None,
) -> None:
    c = canvas.Canvas(str(output_path), pagesize=letter)
    draw_invoice_page(c, invoice, watermark=watermark, page_note="Page 1 of 1")
    c.showPage()
    c.save()


def generate_multipage_bundle_pdf(output_path: Path, num_pages: int = 10) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate a multi-page PDF simulating a batch bundle (e.g., 10 pages or 1,000 pages).

    Each page is a separate vendor invoice inside one big PDF file, with realistic
    faulty invoices hidden at specific page numbers ("needles in a haystack").
    """
    suppliers = [
        "CloudScale Hosting Corp.",
        "BlueLine Packaging Ltd.",
        "Vertex Security Audits LLC",
        "GreenLeaf Janitorial Services",
        "Precision Print & Media Co.",
    ]
    c = canvas.Canvas(str(output_path), pagesize=letter)
    bundle_records: list[dict[str, Any]] = []
    faulty_pages: list[dict[str, Any]] = []

    for page_idx in range(1, num_pages + 1):
        supplier = suppliers[(page_idx - 1) % len(suppliers)]
        qty_a = (page_idx % 5) + 1
        unit_a = 100.0 + (page_idx % 7) * 25.0
        amt_a = round(qty_a * unit_a, 2)

        qty_b = 2
        unit_b = 45.0
        amt_b = round(qty_b * unit_b, 2)

        subtotal = round(amt_a + amt_b, 2)
        tax: float | None = round(subtotal * 0.08, 2)
        total = round(subtotal + tax, 2)

        inv_number: str | None = f"BUNDLE-2026-{page_idx:04d}"
        inv_date = f"2026-11-{(page_idx % 28) + 1:02d}"
        customer: str | None = "Apex Retail Holdings Inc."
        fault_code: str | None = None
        fault_detail: str | None = None

        # Inject realistic hidden faults at scattered page numbers
        if page_idx == 5:
            total = round(total + 50.0, 2)
            fault_code = "TOTAL_MISMATCH"
            fault_detail = "Printed total is +$50.00 higher than subtotal + tax"
        elif page_idx == 42:
            inv_number = None
            fault_code = "MISSING_INVOICE_NUMBER"
            fault_detail = "Invoice number is blank on page 42"
        elif page_idx == 137:
            subtotal = round(subtotal + 30.0, 2)
            total = round(subtotal + (tax or 0.0), 2)
            fault_code = "LINE_ITEMS_SUBTOTAL_MISMATCH"
            fault_detail = "Subtotal is +$30.00 higher than the sum of line items"
        elif page_idx == 256 and num_pages >= 256:
            # Exact duplicate of page 100 (same supplier & invoice number)
            inv_number = "BUNDLE-2026-0100"
            supplier = suppliers[(100 - 1) % len(suppliers)]
            fault_code = "DUPLICATE_INVOICE_IN_BUNDLE"
            fault_detail = "Duplicate of invoice BUNDLE-2026-0100 (originally on page 100)"
        elif page_idx == 404:
            customer = None
            tax = None
            total = subtotal
            fault_code = "MISSING_CUSTOMER_AND_TAX"
            fault_detail = "Customer name and tax are both missing on page 404"
        elif page_idx == 512:
            amt_a = round(amt_a + 15.0, 2)  # qty * unit_price != amt_a
            subtotal = round(amt_a + amt_b, 2)
            tax = round(subtotal * 0.08, 2)
            total = round(subtotal + tax, 2)
            fault_code = "LINE_ITEM_CALC_ERROR"
            fault_detail = "Line item 1 amount does not equal quantity * unit_price (+$15.00)"
        elif page_idx == 666 and num_pages >= 666:
            # Duplicate of page 200 WITH a higher total (PDF-PDF conflict)
            inv_number = "BUNDLE-2026-0200"
            supplier = suppliers[(200 - 1) % len(suppliers)]
            total = round(total + 120.0, 2)
            fault_code = "DUPLICATE_CONFLICTING_TOTAL"
            fault_detail = "Duplicate of BUNDLE-2026-0200 (page 200) with conflicting total (+$120.00)"
        elif page_idx == 777:
            tax = -15.00
            total = round(subtotal + tax, 2)
            fault_code = "INVALID_NEGATIVE_TAX"
            fault_detail = "Negative tax amount (-$15.00) on page 777"
        elif page_idx == 950:
            inv_date = "2026-02-30"
            fault_code = "INVALID_INVOICE_DATE"
            fault_detail = "Impossible calendar date (2026-02-30) on page 950"

        inv = {
            "invoice_number": inv_number,
            "invoice_date": inv_date,
            "supplier_name": supplier,
            "customer_name": customer,
            "currency": "USD",
            "line_items": [
                {
                    "description": f"Monthly Service Retainer - Unit #{page_idx}",
                    "quantity": qty_a,
                    "unit_price": unit_a,
                    "amount": amt_a,
                },
                {
                    "description": "Account Maintenance Fee",
                    "quantity": qty_b,
                    "unit_price": unit_b,
                    "amount": amt_b,
                },
            ],
            "subtotal": subtotal,
            "tax": tax,
            "total": total,
        }
        draw_invoice_page(
            c,
            inv,
            page_note=f"Batch Bundle — Page {page_idx} of {num_pages}",
        )
        c.showPage()

        if fault_code:
            faulty_pages.append(
                {
                    "page": page_idx,
                    "invoice_number": inv_number,
                    "fault_code": fault_code,
                    "detail": fault_detail,
                }
            )

        bundle_records.append(
            {
                "page": page_idx,
                "invoice": inv,
                "fault_code": fault_code,
            }
        )

    c.save()
    return bundle_records, faulty_pages


def generate_all_pdfs(
    output_dir: Path,
    bundle_pages: int = 10,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    output_dir.mkdir(parents=True, exist_ok=True)

    generate_single_pdf(output_dir / "01_clean_invoice.pdf", CLEAN_INVOICE)
    generate_single_pdf(output_dir / "02_math_error_invoice.pdf", MATH_ERROR_INVOICE)
    generate_single_pdf(output_dir / "03_missing_fields_invoice.pdf", MISSING_FIELDS_INVOICE)
    generate_single_pdf(output_dir / "04_duplicate_invoice_a.pdf", DUPLICATE_INVOICE_ORIGINAL)
    generate_single_pdf(
        output_dir / "04_duplicate_invoice_b.pdf",
        DUPLICATE_INVOICE_REVISED,
        watermark="REVISED / DUPLICATE SUBMISSION",
    )
    bundle_records, faulty_pages = generate_multipage_bundle_pdf(
        output_dir / "05_multipage_bundle.pdf",
        num_pages=bundle_pages,
    )

    labels = {
        "01_clean_invoice.pdf": {
            "category": "digital_pdf",
            "purpose": "Clean baseline digital invoice; also matches Excel ledger",
            "expected_status": "completed",
            "expected_needs_review": False,
            "expected_errors": [],
            "expected_data": CLEAN_INVOICE,
        },
        "02_math_error_invoice.pdf": {
            "category": "digital_pdf",
            "purpose": "Math error: subtotal (1350) + tax (108) = 1458, but printed total is 1558",
            "expected_status": "completed",
            "expected_needs_review": True,
            "expected_errors": ["TOTAL_MISMATCH", "CROSS_VERIFY_EXCEL_MISMATCH"],
            "expected_data": MATH_ERROR_INVOICE,
        },
        "03_missing_fields_invoice.pdf": {
            "category": "digital_pdf",
            "purpose": "Missing invoice_number, customer_name, and tax (tests anti-hallucination nulls)",
            "expected_status": "completed",
            "expected_needs_review": True,
            "expected_errors": ["MISSING_INVOICE_NUMBER", "MISSING_CUSTOMER_NAME", "MISSING_TAX"],
            "expected_data": MISSING_FIELDS_INVOICE,
        },
        "04_duplicate_invoice_a.pdf": {
            "category": "digital_pdf",
            "purpose": "Original invoice INV-2026-1004 (total 3240.00)",
            "expected_status": "completed",
            "expected_needs_review": True,
            "expected_errors": ["DUPLICATE_INVOICE_DETECTED"],
            "expected_data": DUPLICATE_INVOICE_ORIGINAL,
        },
        "04_duplicate_invoice_b.pdf": {
            "category": "digital_pdf",
            "purpose": "Duplicate/revised INV-2026-1004 with altered total (3402.00) for PDF-PDF cross-verify",
            "expected_status": "completed",
            "expected_needs_review": True,
            "expected_errors": [
                "DUPLICATE_INVOICE_DETECTED",
                "CROSS_VERIFY_PDF_CONFLICT",
                "CROSS_VERIFY_EXCEL_MISMATCH",
            ],
            "expected_data": DUPLICATE_INVOICE_REVISED,
        },
        "05_multipage_bundle.pdf": {
            "category": "multipage_digital_pdf",
            "purpose": (
                f"Multi-page PDF ({bundle_pages} pages, 1 invoice/page) with "
                f"{len(faulty_pages)} hidden faulty page(s) scattered inside"
            ),
            "expected_status": "completed",
            "expected_needs_review": len(faulty_pages) > 0,
            "page_count": bundle_pages,
            "faulty_pages": faulty_pages,
            "expected_errors": [f"PAGE_{f['page']}_{f['fault_code']}" for f in faulty_pages],
            "sample_first_page": bundle_records[0]["invoice"],
        },
    }
    return labels, bundle_records


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "data" / "pdfs"
    generate_all_pdfs(out)
    print(f"Generated digital PDFs in {out}")
