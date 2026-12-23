import crypto from "node:crypto";
import type { LineItem, ValidationErrorItem } from "./types";

const TOLERANCE_CENTS = 2; // $0.02 matching Python MATH_TOLERANCE

export function normalizeTextKey(val?: string | null): string {
  if (!val) return "";
  return val.trim().toLowerCase().replace(/\s+/g, " ");
}

export function computeDedupKey(
  supplierName?: string | null,
  invoiceNumber?: string | null
): string | null {
  const inv = normalizeTextKey(invoiceNumber);
  if (!inv) return null;
  const sup = normalizeTextKey(supplierName);
  return crypto.createHash("sha256").update(`${sup}|${inv}`).digest("hex");
}

function toCents(val: unknown): number | null {
  if (val === null || val === undefined || val === "") return null;
  const num = Number(val);
  if (!Number.isFinite(num)) return null;
  return Math.round(num * 100);
}

function isValidDateStr(dateStr: string): boolean {
  const s = dateStr.trim();
  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  if (isoMatch) {
    const y = Number(isoMatch[1]);
    const m = Number(isoMatch[2]);
    const d = Number(isoMatch[3]);
    const dt = new Date(Date.UTC(y, m - 1, d));
    return (
      dt.getUTCFullYear() === y &&
      dt.getUTCMonth() === m - 1 &&
      dt.getUTCDate() === d
    );
  }
  const parsed = Date.parse(s);
  return !Number.isNaN(parsed);
}

export interface RevalidateInput {
  invoiceNumber?: string | null;
  invoiceDate?: string | null;
  supplierName?: string | null;
  customerName?: string | null;
  subtotal?: number | null;
  tax?: number | null;
  total?: number | null;
  lineItems?: LineItem[];
}

/**
 * Deterministic re-validation using exact integer cents (mirrors Python Decimal validator)
 * whenever a user saves manual corrections in the UI.
 */
export function revalidateInvoice(input: RevalidateInput): {
  validationErrors: ValidationErrorItem[];
  needsReview: boolean;
} {
  const errors: ValidationErrorItem[] = [];

  const addErr = (
    code: string,
    field: string,
    message: string,
    severity: "error" | "warning" = "error",
    expected?: string | number | null,
    actual?: string | number | null
  ) => {
    errors.push({ code, field, severity, message, expected, actual });
  };

  if (!input.invoiceNumber?.trim()) {
    addErr("MISSING_INVOICE_NUMBER", "invoice_number", "Invoice number is missing.");
  }
  if (!input.supplierName?.trim()) {
    addErr("MISSING_SUPPLIER_NAME", "supplier_name", "Supplier name is missing.");
  }
  if (!input.customerName?.trim()) {
    addErr(
      "MISSING_CUSTOMER_NAME",
      "customer_name",
      "Customer name is missing.",
      "warning"
    );
  }
  if (!input.invoiceDate?.trim()) {
    addErr("MISSING_INVOICE_DATE", "invoice_date", "Invoice date is missing.");
  } else if (!isValidDateStr(input.invoiceDate)) {
    addErr(
      "INVALID_INVOICE_DATE",
      "invoice_date",
      `Invalid or impossible calendar date: '${input.invoiceDate}'.`,
      "error",
      "YYYY-MM-DD",
      input.invoiceDate
    );
  }

  const subCents = toCents(input.subtotal);
  const taxCents = toCents(input.tax);
  const totCents = toCents(input.total);

  if (totCents === null) {
    addErr("MISSING_TOTAL", "total", "Total amount is missing.");
  }
  if (taxCents === null) {
    addErr(
      "MISSING_TAX",
      "tax",
      "Tax amount is missing or omitted.",
      "warning"
    );
  }

  if (subCents !== null && subCents < 0) {
    addErr(
      "INVALID_NEGATIVE_AMOUNT",
      "subtotal",
      `Subtotal cannot be negative (${(subCents / 100).toFixed(2)}).`
    );
  }
  if (taxCents !== null && taxCents < 0) {
    addErr(
      "INVALID_NEGATIVE_TAX",
      "tax",
      `Tax amount cannot be negative (${(taxCents / 100).toFixed(2)}).`
    );
  }
  if (totCents !== null && totCents < 0) {
    addErr(
      "INVALID_NEGATIVE_AMOUNT",
      "total",
      `Total cannot be negative (${(totCents / 100).toFixed(2)}).`
    );
  }

  const items = input.lineItems ?? [];
  let lineSumCents = 0;
  let validLineAmounts = 0;

  items.forEach((item, idx) => {
    const q = item.quantity;
    const p = item.unit_price;
    const aCents = toCents(item.amount);
    if (
      q !== null &&
      q !== undefined &&
      p !== null &&
      p !== undefined &&
      aCents !== null
    ) {
      const expectedCents = Math.round(Number(q) * Number(p) * 100);
      if (Math.abs(expectedCents - aCents) > TOLERANCE_CENTS) {
        addErr(
          "LINE_ITEM_MATH_MISMATCH",
          `line_items[${idx}]`,
          `Line item ${idx + 1}: ${q} × ${p} = ${(expectedCents / 100).toFixed(2)}, but amount is ${(aCents / 100).toFixed(2)}.`,
          "error",
          (expectedCents / 100).toFixed(2),
          (aCents / 100).toFixed(2)
        );
      }
    }
    if (aCents !== null) {
      lineSumCents += aCents;
      validLineAmounts++;
    }
  });

  if (validLineAmounts > 0 && subCents !== null) {
    if (Math.abs(lineSumCents - subCents) > TOLERANCE_CENTS) {
      addErr(
        "SUBTOTAL_MISMATCH",
        "subtotal",
        `Sum of line items (${(lineSumCents / 100).toFixed(2)}) does not match subtotal (${(subCents / 100).toFixed(2)}).`,
        "error",
        (lineSumCents / 100).toFixed(2),
        (subCents / 100).toFixed(2)
      );
    }
  }

  if (subCents !== null && taxCents !== null && totCents !== null) {
    const expectedTotal = subCents + taxCents;
    if (Math.abs(expectedTotal - totCents) > TOLERANCE_CENTS) {
      addErr(
        "TOTAL_MISMATCH",
        "total",
        `Subtotal (${(subCents / 100).toFixed(2)}) + Tax (${(taxCents / 100).toFixed(2)}) = ${(expectedTotal / 100).toFixed(2)}, but Total is ${(totCents / 100).toFixed(2)}.`,
        "error",
        (expectedTotal / 100).toFixed(2),
        (totCents / 100).toFixed(2)
      );
    }
  }

  const needsReview = errors.some((e) => e.severity === "error");
  return { validationErrors: errors, needsReview };
}
