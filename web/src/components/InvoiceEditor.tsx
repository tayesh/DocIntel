"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, ExternalLink, History, Plus, Save, Trash2 } from "lucide-react";
import type { InvoiceRecord, LineItem } from "@/lib/types";

interface InvoiceEditorProps {
  invoice: InvoiceRecord;
  onSaved: (updated: InvoiceRecord) => void;
  onDeleted?: (invoiceId: string) => void;
}

function toInputNum(val: number | null | undefined): string {
  return val === null || val === undefined ? "" : String(val);
}

function parseInputNum(val: string): number | null {
  const trimmed = val.trim();
  if (!trimmed) return null;
  const n = Number(trimmed);
  return Number.isFinite(n) ? n : null;
}

export default function InvoiceEditor({ invoice, onSaved, onDeleted }: InvoiceEditorProps) {
  const [invoiceNumber, setInvoiceNumber] = useState(invoice.invoiceNumber ?? "");
  const [invoiceDate, setInvoiceDate] = useState(invoice.invoiceDate ?? "");
  const [supplierName, setSupplierName] = useState(invoice.supplierName ?? "");
  const [customerName, setCustomerName] = useState(invoice.customerName ?? "");
  const [currency, setCurrency] = useState(invoice.currency ?? "USD");
  const [subtotal, setSubtotal] = useState(toInputNum(invoice.subtotal));
  const [tax, setTax] = useState(toInputNum(invoice.tax));
  const [total, setTotal] = useState(toInputNum(invoice.total));
  const [lineItems, setLineItems] = useState<LineItem[]>(invoice.lineItems ?? []);

  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    setInvoiceNumber(invoice.invoiceNumber ?? "");
    setInvoiceDate(invoice.invoiceDate ?? "");
    setSupplierName(invoice.supplierName ?? "");
    setCustomerName(invoice.customerName ?? "");
    setCurrency(invoice.currency ?? "USD");
    setSubtotal(toInputNum(invoice.subtotal));
    setTax(toInputNum(invoice.tax));
    setTotal(toInputNum(invoice.total));
    setLineItems(invoice.lineItems ?? []);
    setStatusMsg(null);
  }, [invoice]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`/api/invoices/${invoice._id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          invoiceNumber: invoiceNumber.trim() || null,
          invoiceDate: invoiceDate.trim() || null,
          supplierName: supplierName.trim() || null,
          customerName: customerName.trim() || null,
          currency: currency.trim() || "USD",
          subtotal: parseInputNum(subtotal),
          tax: parseInputNum(tax),
          total: parseInputNum(total),
          lineItems,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setStatusMsg({ type: "error", text: data.error || "Save failed." });
      } else if (data.invoice) {
        onSaved(data.invoice);
        setStatusMsg({
          type: "success",
          text: data.invoice.needsReview
            ? "Saved & re-validated — some issues still remain."
            : "Saved & re-validated — all checks passed!",
        });
      }
    } catch {
      setStatusMsg({ type: "error", text: "Network error while saving." });
    } finally {
      setSaving(false);
    }
  };

  const updateLineItem = (idx: number, patch: Partial<LineItem>) => {
    setLineItems((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, ...patch } : item))
    );
  };

  const addLineItem = () => {
    setLineItems((prev) => [
      ...prev,
      { description: "", quantity: 1, unit_price: 0, amount: 0 },
    ]);
  };

  const removeLineItem = (idx: number) => {
    setLineItems((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleRemoveDuplicateRecord = async () => {
    if (
      !window.confirm(
        `Remove duplicate record '${invoice.invoiceNumber || "this record"}'?`
      )
    ) {
      return;
    }
    setRemoving(true);
    try {
      const res = await fetch(`/api/invoices/${invoice._id}`, {
        method: "DELETE",
      });
      if (res.ok && onDeleted) {
        onDeleted(invoice._id);
      } else {
        const data = await res.json().catch(() => ({}));
        setStatusMsg({
          type: "error",
          text: data.error || "Failed to remove duplicate record.",
        });
      }
    } catch {
      setStatusMsg({
        type: "error",
        text: "Network error while removing record.",
      });
    } finally {
      setRemoving(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Validation Errors Banner */}
      {invoice.validationErrors && invoice.validationErrors.length > 0 ? (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-3.5">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-rose-800">
            <AlertTriangle className="h-4 w-4" />
            <span>
              {invoice.validationErrors.length} Validation Issue(s) Detected
            </span>
          </div>
          <ul className="space-y-2 text-xs text-rose-700">
            {invoice.validationErrors.map((err, i) => (
              <li
                key={`${err.code}-${i}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-rose-200/80 bg-white/70 px-2.5 py-1.5"
              >
                  <div className="space-y-1">
                    <div className="flex items-start gap-2">
                      <span
                        className={`mt-0.5 shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                          err.severity === "error"
                            ? "bg-rose-200 text-rose-900"
                            : "bg-amber-200 text-amber-900"
                        }`}
                      >
                        {err.code}
                      </span>
                      {err.message.includes(": ") && err.message.includes("; ") ? (
                        <div>
                          <p className="font-medium text-rose-800">
                            {err.message.slice(0, err.message.indexOf(": "))}
                          </p>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-rose-700">
                            {err.message
                              .slice(err.message.indexOf(": ") + 2)
                              .split("; ")
                              .map((part, pIdx) => (
                                <li key={pIdx} className="capitalize">
                                  {part}
                                </li>
                              ))}
                          </ul>
                        </div>
                      ) : (
                        <span>{err.message}</span>
                      )}
                    </div>
                  </div>
                {err.relatedDocumentId && (
                  <Link
                    href={`/documents/${err.relatedDocumentId}`}
                    className="inline-flex shrink-0 items-center gap-1 rounded bg-indigo-50 px-2 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
                  >
                    Open {err.relatedFileName || "conflicting doc"}
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                )}
                {err.code === "DUPLICATE_INVOICE_DETECTED" && onDeleted && (
                  <button
                    type="button"
                    onClick={handleRemoveDuplicateRecord}
                    disabled={removing}
                    className="inline-flex shrink-0 items-center gap-1 rounded border border-rose-300 bg-rose-100 px-2.5 py-1 text-[11px] font-semibold text-rose-800 hover:bg-rose-200 disabled:opacity-50"
                  >
                    <Trash2 className="h-3 w-3" />
                    {removing ? "Removing..." : "Remove Duplicate Record"}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-sm font-medium text-emerald-800">
          <CheckCircle2 className="h-4 w-4" />
          <span>All deterministic validation checks passed.</span>
        </div>
      )}

      {/* Editable Form */}
      <form onSubmit={handleSave} className="space-y-4 rounded-lg border border-slate-200 bg-white p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Invoice Number
            </label>
            <input
              type="text"
              value={invoiceNumber}
              onChange={(e) => setInvoiceNumber(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Invoice Date
            </label>
            <input
              type="text"
              placeholder="YYYY-MM-DD"
              value={invoiceDate}
              onChange={(e) => setInvoiceDate(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Supplier Name
            </label>
            <input
              type="text"
              value={supplierName}
              onChange={(e) => setSupplierName(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Customer Name
            </label>
            <input
              type="text"
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Currency
            </label>
            <input
              type="text"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Subtotal
            </label>
            <input
              type="number"
              step="0.01"
              value={subtotal}
              onChange={(e) => setSubtotal(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Tax
            </label>
            <input
              type="number"
              step="0.01"
              value={tax}
              onChange={(e) => setTax(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Total
            </label>
            <input
              type="number"
              step="0.01"
              value={total}
              onChange={(e) => setTotal(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm font-semibold focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </div>

        {/* Line Items */}
        <div>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Line Items ({lineItems.length})
            </span>
            <button
              type="button"
              onClick={addLineItem}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Plus className="h-3.5 w-3.5" /> Add Item
            </button>
          </div>

          {lineItems.length > 0 && (
            <div className="space-y-2">
              <div className="grid grid-cols-12 gap-2 px-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                <span className="col-span-5">Description</span>
                <span className="col-span-2">Qty</span>
                <span className="col-span-2">Unit Price</span>
                <span className="col-span-2">Amount</span>
                <span className="col-span-1" />
              </div>
              {lineItems.map((item, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-12 items-center gap-2 rounded-md bg-slate-50 p-2"
                >
                  <input
                    type="text"
                    placeholder="Description"
                    value={item.description ?? ""}
                    onChange={(e) =>
                      updateLineItem(idx, { description: e.target.value })
                    }
                    className="col-span-5 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                  />
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Qty"
                    value={item.quantity ?? ""}
                    onChange={(e) =>
                      updateLineItem(idx, {
                        quantity: parseInputNum(e.target.value),
                      })
                    }
                    className="col-span-2 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                  />
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Unit $"
                    value={item.unit_price ?? ""}
                    onChange={(e) =>
                      updateLineItem(idx, {
                        unit_price: parseInputNum(e.target.value),
                      })
                    }
                    className="col-span-2 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                  />
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Amount"
                    value={item.amount ?? ""}
                    onChange={(e) =>
                      updateLineItem(idx, {
                        amount: parseInputNum(e.target.value),
                      })
                    }
                    className="col-span-2 rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium"
                  />
                  <button
                    type="button"
                    onClick={() => removeLineItem(idx)}
                    className="col-span-1 flex justify-center text-slate-400 hover:text-rose-600"
                    title="Remove line item"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {statusMsg && (
          <div
            className={`rounded-md px-3 py-2 text-xs font-medium ${
              statusMsg.type === "success"
                ? "bg-emerald-50 text-emerald-800"
                : "bg-rose-50 text-rose-800"
            }`}
          >
            {statusMsg.text}
          </div>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-indigo-700 disabled:opacity-60"
          >
            <Save className="h-4 w-4" />
            {saving ? "Saving..." : "Save & Re-Validate"}
          </button>
        </div>
      </form>

      {/* Manual Corrections Audit Log */}
      {invoice.manualCorrections && invoice.manualCorrections.length > 0 && (
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-600">
            <History className="h-3.5 w-3.5" />
            <span>Manual Correction Audit Trail</span>
          </div>
          <ul className="space-y-1 text-xs text-slate-600">
            {invoice.manualCorrections.map((c, idx) => (
              <li key={idx}>
                <span className="font-mono text-slate-500">
                  {new Date(c.editedAt).toLocaleString()}
                </span>{" "}
                — <span className="font-semibold">{c.field}</span>:{" "}
                <span className="line-through text-rose-600">
                  {JSON.stringify(c.oldValue)}
                </span>{" "}
                →{" "}
                <span className="font-medium text-emerald-700">
                  {JSON.stringify(c.newValue)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
