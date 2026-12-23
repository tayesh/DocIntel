"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import InvoiceEditor from "@/components/InvoiceEditor";
import StatusBadge from "@/components/StatusBadge";
import type {
  CrossVerificationRecord,
  DocumentRecord,
  InvoiceRecord,
} from "@/lib/types";

export default function DocumentInspectorPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const docId = params?.id;

  const [doc, setDoc] = useState<DocumentRecord | null>(null);
  const [invoices, setInvoices] = useState<InvoiceRecord[]>([]);
  const [crossVerifs, setCrossVerifs] = useState<CrossVerificationRecord[]>([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [tiffPage, setTiffPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reprocessing, setReprocessing] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const loadDocument = useCallback(async () => {
    if (!docId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/documents/${docId}`);
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || "Failed to load document.");
      } else {
        setDoc(data.document);
        setInvoices(data.invoices || []);
        setCrossVerifs(data.crossVerifications || []);
        setSelectedIdx(0);
        setTiffPage(1);
      }
    } catch {
      setError("Network error loading document.");
    } finally {
      setLoading(false);
    }
  }, [docId]);

  useEffect(() => {
    loadDocument();
  }, [loadDocument]);

  const handleReprocess = async () => {
    if (!docId) return;
    setReprocessing(true);
    try {
      const res = await fetch(`/api/documents/${docId}/reprocess`, {
        method: "POST",
      });
      if (res.ok) {
        await loadDocument();
      }
    } finally {
      setReprocessing(false);
    }
  };

  const handleDelete = async () => {
    if (!docId || !doc) return;
    if (!window.confirm(`Delete "${doc.fileName}" and all its extracted records?`)) {
      return;
    }
    setDeleting(true);
    try {
      const res = await fetch(`/api/documents/${docId}`, { method: "DELETE" });
      if (res.ok) {
        router.push("/");
      }
    } finally {
      setDeleting(false);
    }
  };

  const handleInvoiceSaved = (updated: InvoiceRecord) => {
    setInvoices((prev) =>
      prev.map((inv) => (inv._id === updated._id ? updated : inv))
    );
  };

  const handleInvoiceDeleted = (deletedId: string) => {
    setInvoices((prev) => {
      const next = prev.filter((inv) => inv._id !== deletedId);
      setSelectedIdx((idx) => Math.max(0, Math.min(idx, next.length - 1)));
      return next;
    });
  };

  if (loading) {
    return (
      <div className="p-10 text-center text-sm text-slate-500">
        Loading document inspector...
      </div>
    );
  }

  if (error || !doc) {
    return (
      <div className="space-y-4">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-indigo-600 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" /> Back to Dashboard
        </Link>
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {error || "Document not found."}
        </div>
      </div>
    );
  }

  const isPdf = doc.fileType === "pdf";
  const isTiff = doc.fileType === "tiff" || doc.fileType === "tif";
  const isImage = ["jpg", "jpeg", "png", "tiff", "tif"].includes(doc.fileType);
  const totalTiffPages = Math.max(1, doc.pageCount || 1);
  const currentInvoice = invoices[selectedIdx] || null;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <Link
            href="/"
            className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Dashboard
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-bold text-slate-900">{doc.fileName}</h1>
            <StatusBadge status={doc.status} />
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs uppercase text-slate-600">
              {doc.fileType}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {doc.storagePath && (
            <button
              onClick={handleReprocess}
              disabled={reprocessing}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <RefreshCw className="h-4 w-4" />
              {reprocessing ? "Re-queuing..." : "Reprocess"}
            </button>
          )}
          <button
            onClick={handleDelete}
            disabled={deleting}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-sm font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-60"
          >
            <Trash2 className="h-4 w-4" />
            {deleting ? "Deleting..." : "Delete"}
          </button>
        </div>
      </div>

      {/* Security & Warnings */}
      {doc.securityChecks && doc.securityChecks.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50/70 px-3.5 py-2 text-xs text-emerald-800">
          <ShieldCheck className="h-4 w-4 shrink-0" />
          <span className="font-semibold">Security Checks Passed:</span>
          <span>{doc.securityChecks.join(" • ")}</span>
        </div>
      )}

      {doc.warnings && doc.warnings.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800">
          <p className="font-semibold">Processing Warnings:</p>
          <ul className="mt-1 list-disc pl-4">
            {doc.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Side-by-Side Layout */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Pane: Read-Only Original Preview & Raw Text */}
        <div className="space-y-4 lg:col-span-5">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-3 flex items-center gap-1.5 text-sm font-semibold text-slate-800">
              <FileText className="h-4 w-4 text-indigo-500" />
              Original Document Preview (Read-Only)
            </h2>

            {doc.storagePath && isPdf ? (
              <iframe
                src={`/api/documents/${doc._id}/file`}
                className="h-[520px] w-full rounded-lg border border-slate-200"
                title={doc.fileName}
              />
            ) : doc.storagePath && isImage ? (
              <div className="space-y-2">
                {isTiff && totalTiffPages > 1 && (
                  <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs">
                    <button
                      type="button"
                      onClick={() => setTiffPage((p) => Math.max(1, p - 1))}
                      disabled={tiffPage <= 1}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
                    >
                      <ChevronLeft className="h-3.5 w-3.5" /> Prev
                    </button>
                    <span className="font-medium text-slate-700">
                      Page {tiffPage} of {totalTiffPages}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setTiffPage((p) => Math.min(totalTiffPages, p + 1))
                      }
                      disabled={tiffPage >= totalTiffPages}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
                    >
                      Next <ChevronRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}
                <div className="overflow-auto rounded-lg border border-slate-200 bg-slate-100 p-2">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={
                      isTiff
                        ? `/api/documents/${doc._id}/file?preview=1&page=${tiffPage}`
                        : `/api/documents/${doc._id}/file`
                    }
                    alt={`${doc.fileName} page ${tiffPage}`}
                    className="mx-auto max-h-[500px] object-contain"
                  />
                </div>
                {isTiff && (
                  <a
                    href={`/api/documents/${doc._id}/file`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-block text-xs font-medium text-indigo-600 hover:underline"
                  >
                    Download Original TIFF
                  </a>
                )}
              </div>
            ) : (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
                {doc.sheetNames && doc.sheetNames.length > 0 ? (
                  <p>
                    <strong>Spreadsheet Sheets:</strong> {doc.sheetNames.join(", ")}
                  </p>
                ) : (
                  <p>Inline preview not available for this file type.</p>
                )}
                {doc.storagePath && (
                  <a
                    href={`/api/documents/${doc._id}/file`}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-block font-medium text-indigo-600 hover:underline"
                  >
                    Download Original File
                  </a>
                )}
              </div>
            )}
          </div>

          {doc.extractedTextPreview && (
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Extracted Raw Text Preview
              </h3>
              <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-md bg-slate-50 p-3 font-mono text-[11px] text-slate-700">
                {doc.extractedTextPreview}
              </pre>
            </div>
          )}

          {crossVerifs.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Cross-Verification Findings ({crossVerifs.length})
              </h3>
              <ul className="space-y-2 text-xs">
                {crossVerifs.map((cv) => {
                  const otherDocId =
                    cv.sourceDocumentId === doc._id
                      ? cv.targetDocumentId
                      : cv.sourceDocumentId;
                  const otherFileName =
                    cv.sourceDocumentId === doc._id
                      ? cv.targetFileName
                      : cv.sourceFileName;

                  return (
                    <li
                      key={cv._id}
                      className="rounded-md border border-slate-200 bg-slate-50 p-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">
                          {cv.invoiceNumber || "N/A"} ({cv.type.replace(/_/g, " ").toUpperCase()})
                        </span>
                        <StatusBadge status={cv.status} />
                      </div>
                      <p className="mt-1 text-slate-600">
                        {cv.status === "missing_counterpart"
                          ? "In spreadsheet ledger, but no matching PDF/image invoice has been uploaded yet."
                          : cv.discrepancies && cv.discrepancies.length > 0
                            ? cv.discrepancies
                                .map((d) => `${d.field}: ${d.sourceValue ?? "—"} vs ${d.targetValue ?? "—"}`)
                                .join("; ")
                            : `Matched between ${cv.sourceFileName || "source"} and ${cv.targetFileName || "target"}.`}
                      </p>
                      {otherDocId && (
                        <div className="mt-2">
                          <Link
                            href={`/documents/${otherDocId}`}
                            className="inline-flex items-center gap-1 rounded bg-indigo-50 px-2 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
                          >
                            Open {otherFileName || "conflicting document"}
                            <ExternalLink className="h-3 w-3" />
                          </Link>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>

        {/* Right Pane: Extracted Records & Editable Form */}
        <div className="space-y-4 lg:col-span-7">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-800">
                  Extracted Invoice Data ({invoices.length} record{invoices.length === 1 ? "" : "s"})
                </h2>
                {currentInvoice && (
                  <p className="text-xs text-slate-500">
                    Source:{" "}
                    {currentInvoice.sourceLocation?.sheet
                      ? `Sheet "${currentInvoice.sourceLocation.sheet}", Row ${currentInvoice.sourceLocation.row}`
                      : `Page ${currentInvoice.sourceLocation?.page ?? 1}`}{" "}
                    • Method: {currentInvoice.extractionMethod || "llm"}
                  </p>
                )}
              </div>

              {invoices.length > 1 && (
                <select
                  value={selectedIdx}
                  onChange={(e) => setSelectedIdx(Number(e.target.value))}
                  className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700"
                >
                  {invoices.map((inv, idx) => (
                    <option key={inv._id} value={idx}>
                      #{idx + 1}: {inv.invoiceNumber || "No Inv #"} —{" "}
                      {inv.needsReview ? "Needs Review" : "OK"}
                    </option>
                  ))}
                </select>
              )}
            </div>

            {currentInvoice ? (
              <InvoiceEditor
                invoice={currentInvoice}
                onSaved={handleInvoiceSaved}
                onDeleted={handleInvoiceDeleted}
              />
            ) : (
              <div className="p-6 text-center text-sm text-slate-500">
                {doc.status === "queued" || doc.status === "processing"
                  ? "Document is still being processed by the Python worker..."
                  : "No extracted invoice records for this document."}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
