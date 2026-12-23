"""AI Information Extraction powered by Gemini Flash + Smart Hybrid Fast-Path.

Design highlights:
  - Uses strict Pydantic JSON Schema (response_schema) with Gemini Flash so
    extracted JSON always matches the required contract.
  - Anti-hallucination prompt explicitly instructs Gemini to return `null` for
    missing/blank/unreadable values AND to preserve exact printed numbers even
    if arithmetic looks wrong (so downstream deterministic validation catches errors!).
  - Supports Multimodal Vision fallback for low-confidence noisy/skewed scans.
  - Hybrid Fast-Path for huge multi-page digital PDFs (e.g., 1,000-page bundles):
    uses deterministic structured extraction on clean standard digital pages and
    automatically escalates messy, scanned, or low-confidence pages to Gemini.
"""

from __future__ import annotations

import json
import re
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from worker.config import GEMINI_API_KEY, GEMINI_LLM_MODEL


class LineItemSchema(BaseModel):
    description: str | None = Field(default=None, description="Item or service description")
    quantity: float | None = Field(default=None, description="Quantity if shown, else null")
    unit_price: float | None = Field(default=None, description="Unit price if shown, else null")
    amount: float | None = Field(default=None, description="Line total amount if shown, else null")


class ExtractedInvoiceSchema(BaseModel):
    invoice_number: str | None = Field(default=None, description="Exact invoice/receipt number, or null if missing/blank")
    invoice_date: str | None = Field(default=None, description="Exact date as printed (prefer YYYY-MM-DD if unambiguous), or null")
    supplier_name: str | None = Field(default=None, description="Vendor/issuer company name, or null")
    customer_name: str | None = Field(default=None, description="Billed customer/client name, or null if blank or [NOT PROVIDED]")
    currency: str | None = Field(default=None, description="3-letter ISO currency code (USD, EUR, GBP, etc.), or null")
    subtotal: float | None = Field(default=None, description="Printed subtotal amount, or null if missing")
    tax: float | None = Field(default=None, description="Printed tax amount (preserve minus sign if negative), or null if missing")
    total: float | None = Field(default=None, description="Exact printed total due amount (DO NOT recalculate!), or null")
    line_items: list[LineItemSchema] = Field(default_factory=list, description="List of extracted line items")
    confidence: float = Field(default=0.9, description="Extraction confidence between 0.0 and 1.0")


SYSTEM_EXTRACTION_PROMPT = """You are a strict financial document information extraction engine.
Extract structured invoice/receipt fields from the provided document text (and image if attached).

CRITICAL RULES:
1. NEVER invent, guess, or fabricate values. If a field is blank, missing, marked as '—', '-', 'N/A', or '[NOT PROVIDED]', you MUST return null.
2. NEVER fix or recalculate arithmetic errors! Always extract the EXACT numbers printed on the document (even if subtotal + tax != total, or a tax is negative, or a date looks impossible like 2026-02-30). Downstream validation code checks math and dates.
3. Return currency as a 3-letter ISO code when clear (e.g. '$' -> 'USD', '€' -> 'EUR', '£' -> 'GBP').
4. Preserve all line items with description, quantity, unit_price, and amount.
5. Return ONLY JSON conforming strictly to the schema.
"""

_GENAI_CLIENT: genai.Client | None = None


def _get_client() -> genai.Client | None:
    global _GENAI_CLIENT
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your_gemini_api_key_here":
        return None
    if _GENAI_CLIENT is None:
        _GENAI_CLIENT = genai.Client(api_key=GEMINI_API_KEY)
    return _GENAI_CLIENT


# ---------------------------------------------------------------------------
# Deterministic Structured Fast-Path (used for massive digital PDF bundles
# or offline fallback when GEMINI_API_KEY is not configured)
# ---------------------------------------------------------------------------
_MONEY_RE = re.compile(r"(-?)\s*(\$|€|£|USD|EUR|GBP)?\s*([\d,]+(?:\.\d{1,2})?)")


def _parse_money_token(raw: str | None) -> tuple[float | None, str | None]:
    if not raw:
        return None, None
    s = raw.strip()
    if not s or s in ("—", "-", "N/A", "[NOT PROVIDED]"):
        return None, None

    currency = None
    if "$" in s or "USD" in s.upper():
        currency = "USD"
    elif "€" in s or "EUR" in s.upper():
        currency = "EUR"
    elif "£" in s or "GBP" in s.upper():
        currency = "GBP"

    m = _MONEY_RE.search(s)
    if not m:
        return None, currency
    sign = -1.0 if m.group(1) == "-" or s.startswith("-") else 1.0
    num_str = m.group(3).replace(",", "")
    try:
        return round(sign * float(num_str), 2), currency
    except ValueError:
        return None, currency


def try_structured_fast_extract(text: str) -> dict[str, Any] | None:
    """Fast deterministic parser for cleanly formatted digital invoices.

    Returns a structured dict ONLY when high-confidence labeled fields are detected;
    otherwise returns None so the caller escalates to Gemini LLM.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 6:
        return None

    def find_after_label(label_patterns: list[str]) -> str | None:
        for i, ln in enumerate(lines):
            for pat in label_patterns:
                m = re.match(pat, ln, re.IGNORECASE)
                if m:
                    inline_val = m.group(1).strip() if m.lastindex else ""
                    if inline_val:
                        return inline_val
                    # Value might sit on the very next line in PyMuPDF column extraction
                    if i + 1 < len(lines):
                        nxt = lines[i + 1]
                        if not re.match(r"^(Invoice|Date|Currency|Bill To|Description|Subtotal|Tax|TOTAL)", nxt, re.IGNORECASE):
                            return nxt
        return None

    # Supplier is typically the first non-watermark header line
    supplier: str | None = None
    for ln in lines[:5]:
        if re.search(r"(REVISED|DUPLICATE|INVOICE|TAX INVOICE|COMMERCIAL|BILLING STATEMENT)", ln, re.IGNORECASE):
            continue
        supplier = ln
        break

    inv_no_raw = find_after_label([r"^Invoice\s*(?:Number|No\.?|#)\s*(?::\s*(.*)|$)$"])
    inv_no = None if not inv_no_raw or inv_no_raw in ("—", "-", "N/A") else inv_no_raw

    inv_date_raw = find_after_label([r"^Invoice\s*Date\s*(?::\s*(.*)|$)$"])
    inv_date = None if not inv_date_raw or inv_date_raw in ("—", "-", "N/A") else inv_date_raw

    currency_raw = find_after_label([r"^Currency\s*(?::\s*(.*)|$)$"])
    currency = currency_raw.upper()[:3] if currency_raw and len(currency_raw) >= 3 else None

    # Customer after "Bill To:"
    customer: str | None = None
    for i, ln in enumerate(lines):
        m = re.match(r"^Bill\s*To\s*:\s*(.*)$", ln, re.IGNORECASE)
        if m:
            val = m.group(1).strip() or (lines[i + 1] if i + 1 < len(lines) else "")
            if val and val not in ("[NOT PROVIDED]", "—", "-", "N/A"):
                customer = val
            break

    subtotal_raw = find_after_label([r"^Subtotal\s*(?::\s*(.*)|$)$"])
    tax_raw = find_after_label([r"^Tax(?:\s*\([^)]*\))?\s*(?::\s*(.*)|$)$"])
    total_raw = find_after_label([r"^TOTAL(?:\s+DUE)?\s*(?::\s*(.*)|$)$"])

    subtotal, cur_s = _parse_money_token(subtotal_raw)
    tax, cur_t = _parse_money_token(tax_raw)
    total, cur_tot = _parse_money_token(total_raw)
    currency = currency or cur_tot or cur_s or cur_t

    # Require core structure to be clearly recognized before trusting fast path
    if supplier is None or total is None:
        return None

    # Parse line items between table header and Subtotal
    line_items: list[dict[str, Any]] = []
    start_idx = None
    end_idx = None
    for i, ln in enumerate(lines):
        if start_idx is None and re.search(r"Line\s*Total|^Amount$", ln, re.IGNORECASE):
            start_idx = i + 1
        elif start_idx is not None and re.match(r"^Subtotal\s*:?", ln, re.IGNORECASE):
            end_idx = i
            break

    if start_idx is not None and end_idx is not None and end_idx > start_idx:
        table_tokens = lines[start_idx:end_idx]
        # PyMuPDF typically emits 4 lines per row: description, qty, unit_price, line_total
        idx = 0
        while idx + 3 < len(table_tokens):
            desc = table_tokens[idx]
            qty_str = table_tokens[idx + 1]
            unit_str = table_tokens[idx + 2]
            amt_str = table_tokens[idx + 3]
            if re.fullmatch(r"\d+(?:\.\d+)?", qty_str):
                unit_val, _ = _parse_money_token(unit_str)
                amt_val, _ = _parse_money_token(amt_str)
                if unit_val is not None and amt_val is not None:
                    line_items.append(
                        {
                            "description": desc,
                            "quantity": float(qty_str),
                            "unit_price": unit_val,
                            "amount": amt_val,
                        }
                    )
                    idx += 4
                    continue
            idx += 1

    return {
        "invoice_number": inv_no,
        "invoice_date": inv_date,
        "supplier_name": supplier,
        "customer_name": customer,
        "currency": currency or "USD",
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "line_items": line_items,
        "confidence": 0.96,
        "extraction_method": "hybrid_fast_path",
    }


def extract_invoice_with_gemini(
    raw_text: str,
    *,
    image_bytes: bytes | None = None,
    use_vision: bool = False,
    allow_fast_path: bool = False,
) -> dict[str, Any]:
    """Extract structured invoice JSON using Gemini Flash (with optional hybrid fast-path).

    - When `allow_fast_path=True` (used for large digital PDF bundles > 20 pages),
      tries deterministic structured extraction first and escalates to Gemini if ambiguous.
    - When `use_vision=True` and `image_bytes` is provided (for low-confidence scans),
      sends both the image and OCR text to Gemini Flash multimodal.
    """
    if allow_fast_path and not use_vision:
        fast = try_structured_fast_extract(raw_text)
        if fast is not None:
            return fast

    client = _get_client()
    if client is None:
        # Offline fallback (e.g. unit tests without API key)
        fast = try_structured_fast_extract(raw_text)
        if fast is not None:
            fast["extraction_method"] = "offline_fallback"
            return fast
        return {
            "invoice_number": None,
            "invoice_date": None,
            "supplier_name": None,
            "customer_name": None,
            "currency": None,
            "subtotal": None,
            "tax": None,
            "total": None,
            "line_items": [],
            "confidence": 0.0,
            "extraction_method": "offline_fallback",
        }

    contents: list[Any] = [
        f"Extract the structured invoice data from the following document text:\n\n---\n{raw_text}\n---"
    ]
    method = "llm"

    if use_vision and image_bytes:
        contents.append(types.Part.from_bytes(data=image_bytes, mime_type="image/png"))
        method = "ocr_vision_llm"
    elif image_bytes is not None:
        method = "ocr_llm"

    response = client.models.generate_content(
        model=GEMINI_LLM_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_EXTRACTION_PROMPT,
            response_mime_type="application/json",
            response_schema=ExtractedInvoiceSchema,
            temperature=0.0,
        ),
    )

    raw_json = response.text or "{}"
    parsed = json.loads(raw_json)
    validated = ExtractedInvoiceSchema.model_validate(parsed)
    data = validated.model_dump()
    data["extraction_method"] = method
    return data
