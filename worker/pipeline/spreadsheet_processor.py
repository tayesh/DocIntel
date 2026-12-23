"""Multi-sheet Excel (.xlsx, legacy .xls) and CSV structured parser.

Handles:
  - Multi-sheet .xlsx workbooks via openpyxl (read_only streaming mode for speed)
  - Legacy BIFF .xls workbooks via xlrd (multi-sheet)
  - CSV files via Python csv module (UTF-8 / BOM / Latin-1 fallback)
  - Flexible header mapping across vendor spreadsheet variations
  - Currency formatting cleanup ("$1,200.00" -> 1200.00)
  - Captures invalid numeric values ("N/A", "TBD") without crashing so Validator flags them
  - Skips non-tabular note/reference sheets cleanly while logging their sheet names
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import openpyxl
import xlrd

from worker.pipeline.security_scanner import CorruptedFileError, is_csv_formula_injection

# Canonical field aliases for flexible column-header matching
_COLUMN_ALIASES: dict[str, set[str]] = {
    "invoice_number": {
        "invoice_number", "invoice number", "invoice_no", "invoice no", "invoice#",
        "inv_no", "inv no", "inv#", "bill_no", "bill number", "document_number",
    },
    "invoice_date": {
        "invoice_date", "invoice date", "date", "bill_date", "bill date", "issued_date",
    },
    "supplier_name": {
        "supplier_name", "supplier name", "supplier", "vendor", "vendor_name", "vendor name", "merchant",
    },
    "customer_name": {
        "customer_name", "customer name", "customer", "client", "client_name", "bill_to", "bill to",
    },
    "currency": {
        "currency", "curr", "ccy",
    },
    "subtotal": {
        "subtotal", "sub_total", "sub total", "net_amount", "net amount", "net",
    },
    "tax": {
        "tax", "tax_amount", "tax amount", "vat", "gst",
    },
    "total": {
        "total", "total_amount", "total amount", "grand_total", "grand total", "amount_due", "amount due",
    },
    "description": {
        "description", "item", "item_description", "memo", "notes", "details", "reconciliation note",
    },
    "quantity": {
        "quantity", "qty",
    },
    "unit_price": {
        "unit_price", "unit price", "rate", "price",
    },
    "line_amount": {
        "line_amount", "line amount", "line_total", "line total", "amount",
    },
}

_CURRENCY_SYMBOL_MAP = {"$": "USD", "€": "EUR", "£": "GBP"}


@dataclass
class SpreadsheetParseResult:
    sheet_names: list[str]
    parsed_sheets: list[str]
    skipped_sheets: list[str]
    records: list[dict[str, Any]] = field(default_factory=list)
    raw_preview: str = ""
    warnings: list[str] = field(default_factory=list)


def _normalize_header(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"\s+", " ", text)
    return text


def _map_headers(raw_headers: list[Any]) -> dict[str, int]:
    """Map canonical field names to column indices."""
    mapping: dict[str, int] = {}
    for col_idx, raw in enumerate(raw_headers):
        norm = _normalize_header(raw)
        if not norm:
            continue
        for canonical, aliases in _COLUMN_ALIASES.items():
            if norm in aliases and canonical not in mapping:
                mapping[canonical] = col_idx
                break
    return mapping


def _parse_money_cell(raw_val: Any) -> tuple[float | None, str | None, str | None]:
    """Parse a spreadsheet cell into (float_val, detected_currency, invalid_raw_str).

    Returns:
      - (None, None, None) if cell is genuinely blank
      - (float, currency_or_None, None) if valid numeric
      - (None, None, raw_str) if non-empty but NOT a valid number (e.g. "N/A", "TBD")
    """
    if raw_val is None:
        return None, None, None
    if isinstance(raw_val, (int, float)):
        return round(float(raw_val), 2), None, None

    text = str(raw_val).strip()
    if text == "" or text == "—":
        return None, None, None

    detected_currency: str | None = None
    cleaned = text
    for sym, code in _CURRENCY_SYMBOL_MAP.items():
        if sym in cleaned:
            detected_currency = code
            cleaned = cleaned.replace(sym, "")

    cleaned = cleaned.replace(",", "").strip()
    # Handle trailing/leading ISO codes like "USD 120.00"
    iso_match = re.match(r"^(USD|EUR|GBP|CAD|AUD)\s+([-+]?\d+(?:\.\d+)?)$", cleaned, re.IGNORECASE)
    if iso_match:
        detected_currency = iso_match.group(1).upper()
        cleaned = iso_match.group(2)

    try:
        dec = Decimal(cleaned)
        return float(dec.quantize(Decimal("0.01"))), detected_currency, None
    except (InvalidOperation, ValueError):
        return None, None, text


def _clean_text_cell(raw_val: Any) -> str | None:
    if raw_val is None:
        return None
    text = str(raw_val).strip()
    if not text or text == "—":
        return None
    return text


def _is_invoice_summary_sheet(col_map: dict[str, int]) -> bool:
    """Return True if headers look like an invoice/bill summary table."""
    has_id_or_supplier = "invoice_number" in col_map or "supplier_name" in col_map
    has_money = "total" in col_map or "subtotal" in col_map
    return has_id_or_supplier and has_money


def _is_line_items_sheet(col_map: dict[str, int]) -> bool:
    """Return True if headers look like a line-item detail table."""
    return (
        "invoice_number" in col_map
        and "description" in col_map
        and ("quantity" in col_map or "unit_price" in col_map or "line_amount" in col_map)
        and "total" not in col_map
    )


def _extract_table_rows(
    sheet_name: str,
    rows: list[list[Any]],
    source_type: str,
    line_items_by_inv: dict[str, list[dict[str, Any]]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Convert raw 2D rows from a sheet into normalized invoice dicts."""
    if not rows:
        return [], []

    header_row = rows[0]
    col_map = _map_headers(header_row)
    warnings: list[str] = []

    if _is_line_items_sheet(col_map):
        for r_idx, row in enumerate(rows[1:], start=2):
            inv_no = _clean_text_cell(row[col_map["invoice_number"]] if col_map["invoice_number"] < len(row) else None)
            if not inv_no:
                continue
            desc = _clean_text_cell(row[col_map["description"]] if col_map["description"] < len(row) else None) or ""
            qty_raw = row[col_map["quantity"]] if "quantity" in col_map and col_map["quantity"] < len(row) else None
            unit_raw = row[col_map["unit_price"]] if "unit_price" in col_map and col_map["unit_price"] < len(row) else None
            amt_raw = row[col_map["line_amount"]] if "line_amount" in col_map and col_map["line_amount"] < len(row) else None

            qty, _, _ = _parse_money_cell(qty_raw)
            unit_p, _, _ = _parse_money_cell(unit_raw)
            amt, _, _ = _parse_money_cell(amt_raw)
            line_items_by_inv.setdefault(inv_no, []).append(
                {
                    "description": desc,
                    "quantity": qty,
                    "unit_price": unit_p,
                    "amount": amt,
                }
            )
        return [], warnings

    if not _is_invoice_summary_sheet(col_map):
        return [], warnings

    records: list[dict[str, Any]] = []
    for r_idx, row in enumerate(rows[1:], start=2):
        # Skip totally blank rows
        if all(cell is None or str(cell).strip() == "" for cell in row):
            continue

        def get_cell(key: str) -> Any:
            idx = col_map.get(key)
            if idx is None or idx >= len(row):
                return None
            return row[idx]

        invalid_numeric_fields: dict[str, str] = {}
        formula_warnings: list[str] = []

        # Check formula injection on text cells (CSV/Excel hygiene)
        for key in ("invoice_number", "supplier_name", "customer_name", "description"):
            val = get_cell(key)
            if isinstance(val, str) and is_csv_formula_injection(val):
                formula_warnings.append(f"Potentially unsafe formula string in column '{key}' at row {r_idx}")

        subtotal, cur_sub, bad_sub = _parse_money_cell(get_cell("subtotal"))
        tax, cur_tax, bad_tax = _parse_money_cell(get_cell("tax"))
        total, cur_tot, bad_tot = _parse_money_cell(get_cell("total"))

        if bad_sub is not None:
            invalid_numeric_fields["subtotal"] = bad_sub
        if bad_tax is not None:
            invalid_numeric_fields["tax"] = bad_tax
        if bad_tot is not None:
            invalid_numeric_fields["total"] = bad_tot

        inv_no = _clean_text_cell(get_cell("invoice_number"))
        inv_date = _clean_text_cell(get_cell("invoice_date"))
        supplier = _clean_text_cell(get_cell("supplier_name"))
        customer = _clean_text_cell(get_cell("customer_name"))
        currency = _clean_text_cell(get_cell("currency")) or cur_tot or cur_sub or cur_tax or "USD"
        desc = _clean_text_cell(get_cell("description"))
        qty_val, _, _ = _parse_money_cell(get_cell("quantity"))
        unit_val, _, _ = _parse_money_cell(get_cell("unit_price"))
        line_amt_val, _, _ = _parse_money_cell(get_cell("line_amount"))

        line_items: list[dict[str, Any]] = []
        if qty_val is not None or unit_val is not None or line_amt_val is not None:
            line_items = [
                {
                    "description": desc or "",
                    "quantity": qty_val,
                    "unit_price": unit_val,
                    "amount": line_amt_val,
                }
            ]

        raw_row_text = " | ".join(f"{header_row[i]}: {row[i]}" for i in range(min(len(header_row), len(row))) if row[i] is not None)

        records.append(
            {
                "invoice_number": inv_no,
                "invoice_date": inv_date,
                "supplier_name": supplier,
                "customer_name": customer,
                "currency": currency.upper() if currency else "USD",
                "subtotal": subtotal,
                "tax": tax,
                "total": total,
                "line_items": line_items,
                "source_type": source_type,
                "source_location": {"sheet": sheet_name, "row": r_idx, "page": None},
                "extraction_method": "spreadsheet",
                "confidence": 1.0 if not invalid_numeric_fields else 0.75,
                "raw_text": raw_row_text,
                "invalid_numeric_fields": invalid_numeric_fields,
                "security_warnings": formula_warnings,
            }
        )

    return records, warnings


def parse_xlsx(file_path: Path) -> SpreadsheetParseResult:
    try:
        # Open as binary stream because uploads are stored as inert `<uuid>.dat` files
        # and openpyxl rejects non-.xlsx file extensions when passed a path directly.
        with open(file_path, "rb") as fh:
            wb = openpyxl.load_workbook(fh, read_only=True, data_only=True)
            try:
                sheet_names = list(wb.sheetnames)
                raw_sheets: dict[str, list[list[Any]]] = {}
                for name in sheet_names:
                    ws = wb[name]
                    raw_sheets[name] = [list(r) for r in ws.iter_rows(values_only=True)]
            finally:
                wb.close()
    except CorruptedFileError:
        raise
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Failed to read .xlsx workbook: {exc}") from exc

    return _assemble_spreadsheet_result(sheet_names, raw_sheets, source_type="excel")


def parse_xls(file_path: Path) -> SpreadsheetParseResult:
    try:
        wb = xlrd.open_workbook(str(file_path))
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Failed to read legacy .xls workbook: {exc}") from exc

    sheet_names = wb.sheet_names()
    raw_sheets: dict[str, list[list[Any]]] = {}
    for name in sheet_names:
        sheet = wb.sheet_by_name(name)
        rows: list[list[Any]] = []
        for r_idx in range(sheet.nrows):
            row_vals: list[Any] = []
            for c_idx in range(sheet.ncols):
                cell = sheet.cell(r_idx, c_idx)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    dt = xlrd.xldate_as_tuple(cell.value, wb.datemode)
                    row_vals.append(f"{dt[0]:04d}-{dt[1]:02d}-{dt[2]:02d}")
                else:
                    row_vals.append(cell.value)
            rows.append(row_vals)
        raw_sheets[name] = rows

    return _assemble_spreadsheet_result(sheet_names, raw_sheets, source_type="excel")


def parse_csv(file_path: Path) -> SpreadsheetParseResult:
    text: str
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = file_path.read_text(encoding="latin-1")
        except Exception as exc:
            raise CorruptedFileError("CORRUPTED_FILE", f"Failed to decode CSV file: {exc}") from exc

    reader = csv.reader(text.splitlines())
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise CorruptedFileError("CORRUPTED_FILE", "CSV file contains no rows.")

    return _assemble_spreadsheet_result(["CSV"], {"CSV": rows}, source_type="csv")


def _assemble_spreadsheet_result(
    sheet_names: list[str],
    raw_sheets: dict[str, list[list[Any]]],
    source_type: str,
) -> SpreadsheetParseResult:
    line_items_by_inv: dict[str, list[dict[str, Any]]] = {}
    all_records: list[dict[str, Any]] = []
    parsed_sheets: list[str] = []
    skipped_sheets: list[str] = []
    warnings: list[str] = []

    # First pass: collect any Line_Items_Detail sheets
    for name in sheet_names:
        rows = raw_sheets[name]
        if not rows:
            skipped_sheets.append(name)
            continue
        col_map = _map_headers(rows[0])
        if _is_line_items_sheet(col_map):
            _, w = _extract_table_rows(name, rows, source_type, line_items_by_inv)
            warnings.extend(w)
            parsed_sheets.append(name)

    # Second pass: collect invoice summary sheets and attach line items if found
    for name in sheet_names:
        if name in parsed_sheets or name in skipped_sheets:
            continue
        rows = raw_sheets[name]
        recs, w = _extract_table_rows(name, rows, source_type, line_items_by_inv)
        warnings.extend(w)
        if recs:
            for rec in recs:
                inv_no = rec.get("invoice_number")
                if inv_no and inv_no in line_items_by_inv and not rec["line_items"]:
                    rec["line_items"] = line_items_by_inv[inv_no]
            all_records.extend(recs)
            parsed_sheets.append(name)
        else:
            skipped_sheets.append(name)

    preview_lines = [r["raw_text"] for r in all_records[:10]]
    return SpreadsheetParseResult(
        sheet_names=sheet_names,
        parsed_sheets=parsed_sheets,
        skipped_sheets=skipped_sheets,
        records=all_records,
        raw_preview="\n".join(preview_lines),
        warnings=warnings,
    )


def process_spreadsheet_file(file_path: Path, file_type: str) -> SpreadsheetParseResult:
    ft = file_type.lower().lstrip(".")
    if ft == "xlsx":
        return parse_xlsx(file_path)
    if ft == "xls":
        return parse_xls(file_path)
    if ft == "csv":
        return parse_csv(file_path)
    raise CorruptedFileError("UNSUPPORTED_FILE_TYPE", f"Unsupported spreadsheet format: {ft}")
