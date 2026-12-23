"""Shared sample invoice data and expected ground-truth labels.

Every scenario in 'Ai Engineer Task 1.3.pdf' is represented here so you can
visually open each generated file in `data/` and compare it against
`data/ground_truth/labels.json`.
"""

from __future__ import annotations

from typing import Any

# Base invoices used across PDF, Image, and Spreadsheet generators.
# Notice how several invoices intentionally contain edge cases (math error,
# missing fields, duplicates, PDF-vs-PDF mismatch, PDF-vs-Excel mismatch).

CLEAN_INVOICE: dict[str, Any] = {
    "invoice_number": "INV-2026-1001",
    "invoice_date": "2026-11-05",
    "supplier_name": "Northstar Cloud Systems LLC",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "USD",
    "line_items": [
        {
            "description": "Managed Kubernetes Cluster (Monthly)",
            "quantity": 2,
            "unit_price": 450.00,
            "amount": 900.00,
        },
        {
            "description": "Dedicated PostgreSQL Storage 2TB",
            "quantity": 1,
            "unit_price": 320.00,
            "amount": 320.00,
        },
        {
            "description": "24/7 Enterprise Support Plan",
            "quantity": 1,
            "unit_price": 280.00,
            "amount": 280.00,
        },
    ],
    "subtotal": 1500.00,
    "tax": 120.00,
    "total": 1620.00,
}

MATH_ERROR_INVOICE: dict[str, Any] = {
    "invoice_number": "INV-2026-1002",
    "invoice_date": "2026-11-08",
    "supplier_name": "Metro Office Furnishings Co.",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "USD",
    "line_items": [
        {
            "description": "Ergonomic Mesh Task Chair",
            "quantity": 4,
            "unit_price": 250.00,
            "amount": 1000.00,
        },
        {
            "description": "Standing Desk Converter",
            "quantity": 2,
            "unit_price": 175.00,
            "amount": 350.00,
        },
    ],
    # True line sum = 1350.00; subtotal printed = 1350.00; tax = 108.00;
    # True total should be 1458.00, but invoice wrongly prints 1558.00!
    "subtotal": 1350.00,
    "tax": 108.00,
    "total": 1558.00,
}

MISSING_FIELDS_INVOICE: dict[str, Any] = {
    "invoice_number": None,  # Intentionally blank on document
    "invoice_date": "2026-11-12",
    "supplier_name": "Rapid Courier Express",
    "customer_name": None,  # Intentionally blank on document
    "currency": "USD",
    "line_items": [
        {
            "description": "Overnight Freight Delivery - Zone A",
            "quantity": 3,
            "unit_price": 65.00,
            "amount": 195.00,
        },
        {
            "description": "Fuel Surcharge",
            "quantity": 1,
            "unit_price": 25.00,
            "amount": 25.00,
        },
    ],
    "subtotal": 220.00,
    "tax": None,  # Intentionally omitted
    "total": 220.00,
}

# PDF-vs-PDF Cross-Verification & Duplicate pair:
# Same supplier + same invoice_number, but Revised PDF B changed unit price & total!
DUPLICATE_INVOICE_ORIGINAL: dict[str, Any] = {
    "invoice_number": "INV-2026-1004",
    "invoice_date": "2026-11-14",
    "supplier_name": "BrightPixel Creative Agency",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "USD",
    "line_items": [
        {
            "description": "Q4 Brand Campaign Design",
            "quantity": 1,
            "unit_price": 2400.00,
            "amount": 2400.00,
        },
        {
            "description": "Social Media Ad Assets (Pack of 12)",
            "quantity": 1,
            "unit_price": 600.00,
            "amount": 600.00,
        },
    ],
    "subtotal": 3000.00,
    "tax": 240.00,
    "total": 3240.00,
}

DUPLICATE_INVOICE_REVISED: dict[str, Any] = {
    "invoice_number": "INV-2026-1004",  # Duplicate invoice number!
    "invoice_date": "2026-11-14",
    "supplier_name": "BrightPixel Creative Agency",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "USD",
    "line_items": [
        {
            "description": "Q4 Brand Campaign Design",
            "quantity": 1,
            "unit_price": 2400.00,
            "amount": 2400.00,
        },
        {
            "description": "Social Media Ad Assets (Pack of 12)",
            "quantity": 1,
            "unit_price": 750.00,  # Discrepancy vs Original PDF (600 -> 750)
            "amount": 750.00,
        },
    ],
    "subtotal": 3150.00,
    "tax": 252.00,
    "total": 3402.00,
}

SCANNED_PDF_INVOICE: dict[str, Any] = {
    "invoice_number": "INV-2026-1005",
    "invoice_date": "2026-11-18",
    "supplier_name": "Summit Hardware & Electrical Supply",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "EUR",
    "line_items": [
        {
            "description": "Industrial LED Panel 60W",
            "quantity": 10,
            "unit_price": 42.50,
            "amount": 425.00,
        },
        {
            "description": "Circuit Breaker Box 200A",
            "quantity": 2,
            "unit_price": 185.00,
            "amount": 370.00,
        },
    ],
    "subtotal": 795.00,
    "tax": 159.00,
    "total": 954.00,
}

CLEAN_PNG_RECEIPT: dict[str, Any] = {
    "invoice_number": "RCP-88412",
    "invoice_date": "2026-11-19",
    "supplier_name": "TechHub Electronics Store",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "USD",
    "line_items": [
        {
            "description": "USB-C Multiport Dock",
            "quantity": 3,
            "unit_price": 59.99,
            "amount": 179.97,
        },
        {
            "description": "Wireless Mechanical Keyboard",
            "quantity": 2,
            "unit_price": 89.50,
            "amount": 179.00,
        },
    ],
    "subtotal": 358.97,
    "tax": 28.72,
    "total": 387.69,
}

NOISY_JPG_RECEIPT: dict[str, Any] = {
    "invoice_number": "RCP-90277",
    "invoice_date": "2026-11-20",
    "supplier_name": "Harbor Coffee & Catering Co.",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "USD",
    "line_items": [
        {
            "description": "Executive Breakfast Box (10 pax)",
            "quantity": 2,
            "unit_price": 115.00,
            "amount": 230.00,
        },
        {
            "description": "Artisan Espresso Carafe",
            "quantity": 3,
            "unit_price": 24.00,
            "amount": 72.00,
        },
    ],
    "subtotal": 302.00,
    "tax": 24.16,
    "total": 326.16,
}

MULTIPAGE_TIFF_INVOICE: dict[str, Any] = {
    "invoice_number": "INV-2026-1008",
    "invoice_date": "2026-11-22",
    "supplier_name": "Vanguard Logistics International",
    "customer_name": "Apex Retail Holdings Inc.",
    "currency": "GBP",
    "line_items": [
        {
            "description": "Container Freight - Felixstowe to Rotterdam",
            "quantity": 1,
            "unit_price": 1850.00,
            "amount": 1850.00,
        },
        {
            "description": "Customs Brokerage Clearance",
            "quantity": 1,
            "unit_price": 240.00,
            "amount": 240.00,
        },
        {
            "description": "Warehouse Pallet Handling (Page 2)",
            "quantity": 12,
            "unit_price": 15.00,
            "amount": 180.00,
        },
        {
            "description": "Last-Mile Delivery Surcharge (Page 2)",
            "quantity": 1,
            "unit_price": 130.00,
            "amount": 130.00,
        },
    ],
    "subtotal": 2400.00,
    "tax": 480.00,
    "total": 2880.00,
}

# Rows for Excel cross-verification (PDF <-> Excel)
# Notice:
#  - INV-2026-1001 matches 01_clean_invoice.pdf EXACTLY.
#  - INV-2026-1005 (scanned PDF) has a TOTAL MISMATCH in Excel (954.00 on PDF vs 994.00 in Excel).
#  - INV-2026-1004 matches the original PDF (3240.00), NOT the revised duplicate PDF (3402.00).
#  - INV-2026-9999 exists ONLY in Excel (missing corresponding PDF invoice).
EXCEL_LEDGER_ROWS: list[dict[str, Any]] = [
    {
        "invoice_number": "INV-2026-1001",
        "invoice_date": "2026-11-05",
        "supplier_name": "Northstar Cloud Systems LLC",
        "customer_name": "Apex Retail Holdings Inc.",
        "currency": "USD",
        "subtotal": 1500.00,
        "tax": 120.00,
        "total": 1620.00,
        "payment_status": "Approved",
        "note": "Matches 01_clean_invoice.pdf exactly",
    },
    {
        "invoice_number": "INV-2026-1002",
        "invoice_date": "2026-11-08",
        "supplier_name": "Metro Office Furnishings Co.",
        "customer_name": "Apex Retail Holdings Inc.",
        "currency": "USD",
        "subtotal": 1350.00,
        "tax": 108.00,
        "total": 1458.00,  # Correct math in Excel, disagrees with 02_math_error_invoice.pdf (1558.00)
        "payment_status": "Pending Review",
        "note": "Disagrees with printed total on 02_math_error_invoice.pdf",
    },
    {
        "invoice_number": "INV-2026-1004",
        "invoice_date": "2026-11-14",
        "supplier_name": "BrightPixel Creative Agency",
        "customer_name": "Apex Retail Holdings Inc.",
        "currency": "USD",
        "subtotal": 3000.00,
        "tax": 240.00,
        "total": 3240.00,
        "payment_status": "Approved",
        "note": "Matches 04_duplicate_invoice_a.pdf, conflicts with _b.pdf",
    },
    {
        "invoice_number": "INV-2026-1005",
        "invoice_date": "2026-11-18",
        "supplier_name": "Summit Hardware & Electrical Supply",
        "customer_name": "Apex Retail Holdings Inc.",
        "currency": "EUR",
        "subtotal": 795.00,
        "tax": 159.00,
        "total": 994.00,  # Intentional 40 EUR discrepancy vs 06_scanned_invoice.pdf (954.00)
        "payment_status": "Pending Review",
        "note": "PDF-Excel mismatch: PDF says 954.00, Excel says 994.00",
    },
    {
        "invoice_number": "INV-2026-9999",
        "invoice_date": "2026-11-25",
        "supplier_name": "Ghost Vendor Supplies Ltd.",
        "customer_name": "Apex Retail Holdings Inc.",
        "currency": "USD",
        "subtotal": 500.00,
        "tax": 40.00,
        "total": 540.00,
        "payment_status": "Unmatched",
        "note": "Present in Excel ledger only — no matching PDF uploaded",
    },
]
