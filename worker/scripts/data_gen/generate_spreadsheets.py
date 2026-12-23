"""Generate Excel (.xlsx, legacy .xls) and CSV sample files.

Produces:
  1. 10_invoices_ledger.xlsx    - Multi-sheet workbook (Summary + Line Items + Notes)
                                  with base cross-verification rows + bundle rows (scales with --bundle-pages)
  2. 11_legacy_vendor_bills.xls - Genuine legacy BIFF .xls workbook with 2 sheets
                                  (scales to match --bundle-pages rows)
  3. 12_expenses_export.csv     - CSV export with currency symbols, invalid numeric ("N/A"),
                                  duplicate row, and additional rows (scales to match --bundle-pages rows)
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Font, PatternFill
import xlwt

from datasets import (
    CLEAN_INVOICE,
    DUPLICATE_INVOICE_ORIGINAL,
    EXCEL_LEDGER_ROWS,
    SCANNED_PDF_INVOICE,
)


def generate_xlsx(
    output_path: Path,
    bundle_records: list[dict[str, Any]] | None = None,
) -> int:
    wb = openpyxl.Workbook()

    # --- Sheet 1: Invoices_Summary ---
    ws1 = wb.active
    ws1.title = "Invoices_Summary"

    headers = [
        "Invoice Number",
        "Invoice Date",
        "Supplier Name",
        "Customer Name",
        "Currency",
        "Subtotal",
        "Tax",
        "Total",
        "Payment Status",
        "Reconciliation Note",
    ]
    ws1.append(headers)

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in ws1[1]:
        cell.fill = header_fill
        cell.font = header_font

    total_rows = 0
    for row in EXCEL_LEDGER_ROWS:
        ws1.append(
            [
                row["invoice_number"],
                row["invoice_date"],
                row["supplier_name"],
                row["customer_name"],
                row["currency"],
                row["subtotal"],
                row["tax"],
                row["total"],
                row["payment_status"],
                row["note"],
            ]
        )
        total_rows += 1

    # Add matching rows for pages in 05_multipage_bundle.pdf so you can
    # test PDF <-> Excel cross-verification at full scale (e.g., 1,000 pages vs 1,000+ rows).
    if bundle_records:
        for rec in bundle_records:
            page = rec["page"]
            inv = rec["invoice"]
            # Skip duplicate/missing-invoice-number pages in the clean accounting ledger
            if not inv.get("invoice_number") or rec.get("fault_code") in (
                "DUPLICATE_INVOICE_IN_BUNDLE",
                "DUPLICATE_CONFLICTING_TOTAL",
            ):
                continue

            tax_val = inv["tax"] if inv["tax"] is not None else 0.0
            expected_total = round(inv["subtotal"] + tax_val, 2)

            # Intentional PDF-Excel discrepancies buried at page 10 and page 888
            if page == 10:
                excel_total = round(expected_total + 25.00, 2)
                status = "Pending Review"
                note = "Intentional PDF-Excel mismatch (+25.00 in Excel vs bundle PDF page 10)"
            elif page == 888:
                excel_total = round(expected_total - 40.00, 2)
                status = "Pending Review"
                note = "Intentional PDF-Excel mismatch (-40.00 in Excel vs bundle PDF page 888)"
            elif page == 5:
                excel_total = expected_total
                status = "Pending Review"
                note = "Correct total in Excel; disagrees with math-error total on bundle PDF page 5"
            else:
                excel_total = expected_total
                status = "Approved"
                note = f"Matches 05_multipage_bundle.pdf page {page}"

            ws1.append(
                [
                    inv["invoice_number"],
                    inv["invoice_date"],
                    inv["supplier_name"],
                    inv["customer_name"] or "Apex Retail Holdings Inc.",
                    inv["currency"],
                    inv["subtotal"],
                    tax_val,
                    excel_total,
                    status,
                    note,
                ]
            )
            total_rows += 1

    col_widths_ws1 = {
        "A": 20, "B": 14, "C": 36, "D": 28, "E": 10,
        "F": 12, "G": 10, "H": 12, "I": 16, "J": 52,
    }
    for col_letter, width in col_widths_ws1.items():
        ws1.column_dimensions[col_letter].width = width

    # --- Sheet 2: Line_Items_Detail ---
    ws2 = wb.create_sheet(title="Line_Items_Detail")
    ws2.append(["Invoice Number", "Description", "Quantity", "Unit Price", "Line Amount", "Currency"])
    for cell in ws2[1]:
        cell.fill = header_fill
        cell.font = header_font

    for inv in (CLEAN_INVOICE, DUPLICATE_INVOICE_ORIGINAL, SCANNED_PDF_INVOICE):
        for item in inv["line_items"]:
            ws2.append(
                [
                    inv["invoice_number"],
                    item["description"],
                    item["quantity"],
                    item["unit_price"],
                    item["amount"],
                    inv["currency"],
                ]
            )

    if bundle_records:
        for rec in bundle_records:
            inv = rec["invoice"]
            if not inv.get("invoice_number"):
                continue
            for item in inv["line_items"]:
                ws2.append(
                    [
                        inv["invoice_number"],
                        item["description"],
                        item["quantity"],
                        item["unit_price"],
                        item["amount"],
                        inv["currency"],
                    ]
                )

    col_widths_ws2 = {"A": 20, "B": 44, "C": 10, "D": 12, "E": 14, "F": 10}
    for col_letter, width in col_widths_ws2.items():
        ws2.column_dimensions[col_letter].width = width

    # --- Sheet 3: Notes_And_Summary (non-tabular sheet to test multi-sheet robustness) ---
    ws3 = wb.create_sheet(title="Notes_And_Summary")
    ws3["A1"] = "Monthly AP Ledger Export"
    ws3["A1"].font = Font(bold=True, size=14)
    ws3["A3"] = "Prepared By:"
    ws3["B3"] = "Accounts Payable Team"
    ws3["A4"] = "Period:"
    ws3["B4"] = "November 2026"
    ws3["A5"] = "Total Invoice Rows:"
    ws3["B5"] = total_rows
    ws3["A6"] = "Note:"
    ws3["B6"] = "Use Invoices_Summary to cross-verify uploaded vendor PDFs."

    wb.save(output_path)
    return total_rows


def generate_legacy_xls(output_path: Path, target_rows: int = 10) -> int:
    wb = xlwt.Workbook()
    bold_style = xlwt.easyxf("font: bold on;")

    # Sheet 1: Legacy Vendor Bills
    s1 = wb.add_sheet("Vendor_Bills")
    headers = ["Invoice_No", "Date", "Supplier", "Customer", "Currency", "Subtotal", "Tax", "Total"]
    for col_idx, h in enumerate(headers):
        s1.write(0, col_idx, h, bold_style)

    rows: list[list[Any]] = [
        ["XLS-2026-0001", "2026-11-02", "OldWorld Paper Mills", "Apex Retail Holdings Inc.", "USD", 840.00, 67.20, 907.20],
        ["XLS-2026-0002", "2026-11-09", "Classic Ink & Toner", "Apex Retail Holdings Inc.", "USD", 410.00, 32.80, 442.80],
        # Intentional math error on row 3: 600 + 48 = 648, written as 698
        ["XLS-2026-0003", "2026-11-15", "Classic Ink & Toner", "Apex Retail Holdings Inc.", "USD", 600.00, 48.00, 698.00],
    ]

    suppliers = [
        "OldWorld Paper Mills",
        "Classic Ink & Toner",
        "Midwest Freight Partners",
        "Delta Packaging Supply",
        "Pioneer Hardware Co.",
    ]
    currencies = ["USD", "USD", "USD", "EUR", "GBP"]

    for idx in range(len(rows) + 1, max(target_rows, len(rows)) + 1):
        subtotal = round(150.0 + (idx % 20) * 42.5, 2)
        tax = round(subtotal * 0.08, 2)
        total = round(subtotal + tax, 2)
        inv_no = f"XLS-2026-{idx:04d}"

        # Hidden faults inside large .xls file
        if idx == 250:
            total = round(total + 75.0, 2)  # Math error hidden at row 250
        elif idx == 600:
            inv_no = ""  # Missing invoice number hidden at row 600
        elif idx == 900:
            inv_no = "XLS-2026-0100"  # Duplicate invoice number hidden at row 900

        rows.append(
            [
                inv_no,
                f"2026-11-{(idx % 28) + 1:02d}",
                suppliers[idx % len(suppliers)],
                "Apex Retail Holdings Inc.",
                currencies[idx % len(currencies)],
                subtotal,
                tax,
                total,
            ]
        )

    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row):
            s1.write(r_idx, c_idx, val)

    # Sheet 2: Currency Rates
    s2 = wb.add_sheet("FX_Reference")
    s2.write(0, 0, "Currency", bold_style)
    s2.write(0, 1, "USD_Rate", bold_style)
    for idx, (cur, rate) in enumerate([("USD", 1.00), ("EUR", 1.08), ("GBP", 1.27)], start=1):
        s2.write(idx, 0, cur)
        s2.write(idx, 1, rate)

    wb.save(str(output_path))
    return len(rows)


def generate_csv(output_path: Path, target_rows: int = 10) -> int:
    fieldnames = [
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "customer_name",
        "currency",
        "subtotal",
        "tax",
        "total",
        "description",
    ]
    rows: list[dict[str, str]] = [
        {
            "invoice_number": "CSV-2026-0001",
            "invoice_date": "2026-11-03",
            "supplier_name": "City Utilities Corp.",
            "customer_name": "Apex Retail Holdings Inc.",
            "currency": "USD",
            "subtotal": "520.00",
            "tax": "41.60",
            "total": "561.60",
            "description": "Electricity & Water Billing - HQ",
        },
        {
            "invoice_number": "CSV-2026-0002",
            "invoice_date": "2026-11-11",
            "supplier_name": "FiberNet Telecom",
            "customer_name": "Apex Retail Holdings Inc.",
            "currency": "USD",
            "subtotal": "$1,200.00",  # Currency symbol + comma in CSV string
            "tax": "$96.00",
            "total": "$1,296.00",
            "description": "Dedicated 10Gbps Business Fiber",
        },
        {
            "invoice_number": "CSV-2026-0003",
            "invoice_date": "2026-11-16",
            "supplier_name": "CleanSpace Facility Mgmt",
            "customer_name": "Apex Retail Holdings Inc.",
            "currency": "USD",
            "subtotal": "780.00",
            "tax": "N/A",  # Invalid numeric value -> validation should flag this
            "total": "780.00",
            "description": "Monthly Office Sanitization",
        },
        {
            # Intentional duplicate of CSV-2026-0001
            "invoice_number": "CSV-2026-0001",
            "invoice_date": "2026-11-03",
            "supplier_name": "City Utilities Corp.",
            "customer_name": "Apex Retail Holdings Inc.",
            "currency": "USD",
            "subtotal": "520.00",
            "tax": "41.60",
            "total": "561.60",
            "description": "Electricity & Water Billing - HQ (Duplicate Export Row)",
        },
    ]

    suppliers = [
        "City Utilities Corp.",
        "FiberNet Telecom",
        "CleanSpace Facility Mgmt",
        "QuickShip Logistics",
        "Apex Cloud Backup",
    ]
    descriptions = [
        "Monthly Utility Service",
        "Branch Internet Connectivity",
        "Scheduled Maintenance Visit",
        "Regional Parcel Shipment",
        "Offsite Automated Backup",
    ]

    for idx in range(len(rows) + 1, max(target_rows, len(rows)) + 1):
        subtotal = round(95.0 + (idx % 25) * 30.0, 2)
        tax = round(subtotal * 0.08, 2)
        total = round(subtotal + tax, 2)
        inv_no = f"CSV-2026-{idx:04d}"
        tax_str = f"{tax:.2f}"
        total_str = f"{total:.2f}"

        # Hidden faults inside large .csv file
        if idx == 333:
            total_str = f"{total + 45.0:.2f}"  # Math error hidden at row 333
        elif idx == 700:
            tax_str = "TBD"  # Invalid numeric hidden at row 700
        elif idx == 850:
            inv_no = "CSV-2026-0050"  # Duplicate invoice hidden at row 850

        rows.append(
            {
                "invoice_number": inv_no,
                "invoice_date": f"2026-11-{(idx % 28) + 1:02d}",
                "supplier_name": suppliers[idx % len(suppliers)],
                "customer_name": "Apex Retail Holdings Inc.",
                "currency": "USD",
                "subtotal": f"{subtotal:.2f}",
                "tax": tax_str,
                "total": total_str,
                "description": f"{descriptions[idx % len(descriptions)]} #{idx}",
            }
        )

    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    return len(rows)


def generate_all_spreadsheets(
    output_dir: Path,
    bundle_records: list[dict[str, Any]] | None = None,
    target_rows: int = 10,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)

    xlsx_rows = generate_xlsx(output_dir / "10_invoices_ledger.xlsx", bundle_records=bundle_records)
    xls_rows = generate_legacy_xls(output_dir / "11_legacy_vendor_bills.xls", target_rows=target_rows)
    csv_rows = generate_csv(output_dir / "12_expenses_export.csv", target_rows=target_rows)

    xlsx_errors = [
        "CROSS_VERIFY_MISMATCH_INV-2026-1002",
        "CROSS_VERIFY_MISMATCH_INV-2026-1005",
        "UNMATCHED_LEDGER_ROW_INV-2026-9999",
    ]
    if bundle_records and len(bundle_records) >= 5:
        xlsx_errors.append("CROSS_VERIFY_MISMATCH_BUNDLE-2026-0005")
    if bundle_records and len(bundle_records) >= 10:
        xlsx_errors.append("CROSS_VERIFY_MISMATCH_BUNDLE-2026-0010")
    if bundle_records and len(bundle_records) >= 888:
        xlsx_errors.append("CROSS_VERIFY_MISMATCH_BUNDLE-2026-0888")

    xls_errors = ["ROW_3_TOTAL_MISMATCH"]
    if target_rows >= 250:
        xls_errors.append("ROW_250_TOTAL_MISMATCH")
    if target_rows >= 600:
        xls_errors.append("ROW_600_MISSING_INVOICE_NUMBER")
    if target_rows >= 900:
        xls_errors.append("ROW_900_DUPLICATE_INVOICE_XLS-2026-0100")

    csv_errors = ["INVALID_NUMERIC_TAX_ROW_3", "DUPLICATE_INVOICE_CSV-2026-0001"]
    if target_rows >= 333:
        csv_errors.append("ROW_333_TOTAL_MISMATCH")
    if target_rows >= 700:
        csv_errors.append("ROW_700_INVALID_NUMERIC_TAX")
    if target_rows >= 850:
        csv_errors.append("ROW_850_DUPLICATE_INVOICE_CSV-2026-0050")

    return {
        "spreadsheets/10_invoices_ledger.xlsx": {
            "category": "xlsx_multisheet",
            "purpose": f"3-sheet Excel ledger ({xlsx_rows} rows) for PDF-to-Excel cross-verification",
            "expected_status": "completed",
            "expected_needs_review": True,
            "sheet_names": ["Invoices_Summary", "Line_Items_Detail", "Notes_And_Summary"],
            "expected_rows_count": xlsx_rows,
            "expected_errors": xlsx_errors,
        },
        "spreadsheets/11_legacy_vendor_bills.xls": {
            "category": "xls_legacy_multisheet",
            "purpose": f"Legacy .xls workbook ({xls_rows} rows, 2 sheets) with {len(xls_errors)} hidden fault(s)",
            "expected_status": "completed",
            "expected_needs_review": True,
            "sheet_names": ["Vendor_Bills", "FX_Reference"],
            "expected_rows_count": xls_rows,
            "expected_errors": xls_errors,
        },
        "spreadsheets/12_expenses_export.csv": {
            "category": "csv",
            "purpose": f"CSV export ({csv_rows} rows) with currency string ('$1,200.00') and {len(csv_errors)} hidden fault(s)",
            "expected_status": "completed",
            "expected_needs_review": True,
            "expected_rows_count": csv_rows,
            "expected_errors": csv_errors,
        },
    }


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "data" / "spreadsheets"
    generate_all_spreadsheets(out)
    print(f"Generated spreadsheets in {out}")
