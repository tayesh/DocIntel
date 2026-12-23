"""Deterministic Financial Data Validation + 3-Tier Scalable Deduplication.

Rule #1 of AI Engineering: Never trust an LLM to check arithmetic!
All math uses Python's exact `Decimal` type (never float) to avoid floating-point
bugs like `0.1 + 0.2 = 0.30000000000000004`.

Validation checks:
  1. Missing required fields (invoice_number, invoice_date, supplier_name, customer_name, total, tax)
  2. Invalid numeric values (e.g. "N/A", "TBD" from CSV/Excel) & negative amounts (tax < 0)
  3. Impossible/malformed calendar dates (e.g. "2026-02-30")
  4. Line-item calculation: quantity * unit_price == amount
  5. Line-items sum == subtotal
  6. Subtotal + tax == total
  7. Scalable 3-Tier Deduplication:
       - Tier 1: File-level SHA-256 hash check (handled at document level)
       - Tier 2: Intra-document duplicates via O(1) Python dict in RAM
       - Tier 3: Cross-document duplicates via ONE single indexed MongoDB `$in` query
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from worker.config import MATH_TOLERANCE

TOLERANCE = Decimal(MATH_TOLERANCE)


def normalize_text_key(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())


def compute_dedup_key(supplier_name: str | None, invoice_number: str | None) -> str | None:
    """Create normalized SHA-256 fingerprint for O(log N) MongoDB B-Tree indexed dedup."""
    inv = normalize_text_key(invoice_number)
    if not inv:
        return None
    sup = normalize_text_key(supplier_name)
    raw = f"{sup}|{inv}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _is_valid_date_str(date_str: str) -> bool:
    """Verify date string represents a genuine calendar date (catches 2026-02-30!)."""
    s = date_str.strip()
    formats = (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%d-%m-%Y",
        "%m-%d-%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
        "%d %B %Y",
    )
    for fmt in formats:
        try:
            datetime.strptime(s, fmt)
            return True
        except ValueError:
            continue
    return False


def validate_single_invoice(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Run all deterministic single-invoice validation rules on an extracted record."""
    errors: list[dict[str, Any]] = []

    def add_err(
        code: str,
        field: str,
        message: str,
        severity: str = "error",
        expected: Any = None,
        actual: Any = None,
    ) -> None:
        errors.append(
            {
                "code": code,
                "field": field,
                "severity": severity,
                "message": message,
                "expected": expected,
                "actual": actual,
            }
        )

    # 1. Missing required fields
    if not record.get("invoice_number"):
        add_err("MISSING_INVOICE_NUMBER", "invoice_number", "Invoice number is missing.")
    if not record.get("supplier_name"):
        add_err("MISSING_SUPPLIER_NAME", "supplier_name", "Supplier name is missing.")
    if not record.get("customer_name"):
        add_err("MISSING_CUSTOMER_NAME", "customer_name", "Customer name is missing.", severity="warning")
    if not record.get("invoice_date"):
        add_err("MISSING_INVOICE_DATE", "invoice_date", "Invoice date is missing.")
    elif not _is_valid_date_str(str(record["invoice_date"])):
        add_err(
            "INVALID_INVOICE_DATE",
            "invoice_date",
            f"Invalid or impossible calendar date: '{record['invoice_date']}'.",
            actual=record["invoice_date"],
        )

    # 2. Invalid raw numeric values caught during spreadsheet parsing (e.g. "N/A", "TBD")
    invalid_nums: dict[str, str] = record.get("invalid_numeric_fields") or {}
    for fld, bad_val in invalid_nums.items():
        add_err(
            "INVALID_NUMERIC_VALUE",
            fld,
            f"Non-numeric value '{bad_val}' found in numeric field '{fld}'.",
            expected="numeric amount",
            actual=bad_val,
        )

    subtotal = _to_decimal(record.get("subtotal"))
    tax = _to_decimal(record.get("tax"))
    total = _to_decimal(record.get("total"))

    if total is None and "total" not in invalid_nums:
        add_err("MISSING_TOTAL", "total", "Total amount is missing.")
    if tax is None and "tax" not in invalid_nums:
        add_err("MISSING_TAX", "tax", "Tax amount is missing or omitted.", severity="warning")

    # 3. Negative amount checks
    if subtotal is not None and subtotal < Decimal("0.00"):
        add_err("INVALID_NEGATIVE_AMOUNT", "subtotal", f"Subtotal cannot be negative ({subtotal}).", actual=float(subtotal))
    if tax is not None and tax < Decimal("0.00"):
        add_err("INVALID_NEGATIVE_TAX", "tax", f"Tax amount cannot be negative ({tax}).", actual=float(tax))
    if total is not None and total < Decimal("0.00"):
        add_err("INVALID_NEGATIVE_AMOUNT", "total", f"Total cannot be negative ({total}).", actual=float(total))

    # 4. Line-item math checks
    line_items = record.get("line_items") or []
    line_sum = Decimal("0.00")
    valid_line_amounts = 0

    for idx, item in enumerate(line_items, start=1):
        qty = _to_decimal(item.get("quantity"))
        unit_p = _to_decimal(item.get("unit_price"))
        amt = _to_decimal(item.get("amount"))

        if qty is not None and unit_p is not None and amt is not None:
            expected_amt = (qty * unit_p).quantize(Decimal("0.01"))
            if abs(expected_amt - amt) > TOLERANCE:
                add_err(
                    "LINE_ITEM_CALC_ERROR",
                    f"line_items[{idx - 1}].amount",
                    (
                        f"Line item #{idx} ('{item.get('description') or 'Item'}'): "
                        f"qty ({qty}) * unit_price ({unit_p}) = {expected_amt}, but amount is {amt}."
                    ),
                    expected=float(expected_amt),
                    actual=float(amt),
                )
        if amt is not None:
            line_sum += amt
            valid_line_amounts += 1

    # 5. Line items sum == subtotal
    if valid_line_amounts > 0 and subtotal is not None:
        if abs(line_sum - subtotal) > TOLERANCE:
            add_err(
                "LINE_ITEMS_SUBTOTAL_MISMATCH",
                "subtotal",
                f"Sum of line items ({line_sum}) does not match subtotal ({subtotal}).",
                expected=float(line_sum),
                actual=float(subtotal),
            )

    # 6. Subtotal + tax == total
    if subtotal is not None and total is not None:
        effective_tax = tax if tax is not None else Decimal("0.00")
        expected_total = (subtotal + effective_tax).quantize(Decimal("0.01"))
        if abs(expected_total - total) > TOLERANCE:
            diff = (total - expected_total).quantize(Decimal("0.01"))
            add_err(
                "TOTAL_MISMATCH",
                "total",
                (
                    f"Subtotal ({subtotal}) + Tax ({effective_tax}) = {expected_total}, "
                    f"but printed total is {total} (difference: {diff:+})."
                ),
                expected=float(expected_total),
                actual=float(total),
            )

    return errors


def validate_and_deduplicate_batch(
    records: list[dict[str, Any]],
    existing_by_dedup_key: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Run single-invoice validation + Tier 2 (in-memory O(1)) & Tier 3 (DB batch) dedup."""
    existing_map = existing_by_dedup_key or {}
    seen_in_batch: dict[str, dict[str, Any]] = {}

    for rec in records:
        dedup_key = compute_dedup_key(rec.get("supplier_name"), rec.get("invoice_number"))
        norm_inv_no = normalize_text_key(rec.get("invoice_number")) or None
        rec["dedupKey"] = dedup_key
        rec["normalizedInvoiceNumber"] = norm_inv_no

        errors = validate_single_invoice(rec)

        if dedup_key:
            # --- Tier 2: Intra-document duplicate check via O(1) dict ---
            if dedup_key in seen_in_batch:
                prev = seen_in_batch[dedup_key]
                prev_loc = prev.get("source_location") or {}
                loc_label = (
                    f"page {prev_loc['page']}"
                    if prev_loc.get("page")
                    else f"sheet '{prev_loc.get('sheet')}' row {prev_loc.get('row')}"
                )
                prev_total = _to_decimal(prev.get("total"))
                curr_total = _to_decimal(rec.get("total"))

                if prev_total is not None and curr_total is not None and abs(prev_total - curr_total) > TOLERANCE:
                    errors.append(
                        {
                            "code": "DUPLICATE_CONFLICTING_TOTAL",
                            "field": "total",
                            "severity": "error",
                            "message": (
                                f"Duplicate invoice '{rec.get('invoice_number')}' (first seen on {loc_label}) "
                                f"with CONFLICTING total: {prev_total} vs {curr_total}."
                            ),
                            "expected": float(prev_total),
                            "actual": float(curr_total),
                        }
                    )
                else:
                    errors.append(
                        {
                            "code": "DUPLICATE_INVOICE_DETECTED",
                            "field": "invoice_number",
                            "severity": "error",
                            "message": (
                                f"Duplicate invoice '{rec.get('invoice_number')}' from "
                                f"'{rec.get('supplier_name')}' (already appears on {loc_label})."
                            ),
                            "expected": None,
                            "actual": rec.get("invoice_number"),
                        }
                    )
            else:
                seen_in_batch[dedup_key] = rec

            # --- Tier 3: Cross-document duplicate check against indexed DB results ---
            db_matches = existing_map.get(dedup_key) or []
            if db_matches:
                # Only treat same-source-family (e.g. PDF vs PDF, Excel vs Excel) as duplicate submission
                # (PDF vs Excel matching is handled by Cross-Verifier!)
                curr_family = "document" if rec.get("source_type") in ("pdf", "image") else "spreadsheet"
                same_family = [
                    m for m in db_matches
                    if ("document" if m.get("sourceType") in ("pdf", "image") else "spreadsheet") == curr_family
                ]
                if same_family:
                    first_db = same_family[0]
                    db_total = _to_decimal(first_db.get("total"))
                    curr_total = _to_decimal(rec.get("total"))
                    errors.append(
                        {
                            "code": "DUPLICATE_INVOICE_DETECTED",
                            "field": "invoice_number",
                            "severity": "error",
                            "message": (
                                f"Duplicate of existing invoice '{rec.get('invoice_number')}' "
                                f"in document '{first_db.get('fileName', first_db.get('documentId'))}'."
                            ),
                            "expected": float(db_total) if db_total is not None else None,
                            "actual": float(curr_total) if curr_total is not None else None,
                        }
                    )

        rec["validationErrors"] = errors
        rec["needsReview"] = len(errors) > 0

    return records
