"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Clock,
  Eye,
  FileText,
  GitCompareArrows,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import StatusBadge from "@/components/StatusBadge";
import Uploader from "@/components/Uploader";
import type { DocumentRecord } from "@/lib/types";

interface StatsData {
  documents: {
    total: number;
    queued: number;
    processing: number;
    completed: number;
    failed: number;
  };
  invoices: {
    total: number;
    flagged: number;
  };
  crossVerifications: {
    discrepancies: number;
  };
}

export default function DashboardPage() {
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [stats, setStats] = useState<StatsData | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [reprocessingId, setReprocessingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const sseRef = useRef<EventSource | null>(null);

  const fetchStats = useCallback(async () => {
    try {
      const res = await fetch("/api/stats");
      if (res.ok) {
        setStats(await res.json());
      }
    } catch {
      // ignore transient errors
    }
  }, []);

  const startSseStream = useCallback(() => {
    if (sseRef.current) return;
    const es = new EventSource("/api/documents/stream");
    sseRef.current = es;

    es.addEventListener("progress", (ev) => {
      try {
        const data = JSON.parse((ev as MessageEvent).data) as {
          documents: DocumentRecord[];
          activeCount: number;
        };
        setDocs(data.documents);
        fetchStats();
      } catch {
        // ignore parse error
      }
    });

    es.addEventListener("done", () => {
      es.close();
      sseRef.current = null;
      fetchStats();
    });

    es.onerror = () => {
      es.close();
      sseRef.current = null;
    };
  }, [fetchStats]);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    try {
      const [docsRes] = await Promise.all([fetch("/api/documents"), fetchStats()]);
      if (docsRes.ok) {
        const data = (await docsRes.json()) as { documents: DocumentRecord[] };
        setDocs(data.documents);
        const hasActive = data.documents.some(
          (d) => d.status === "queued" || d.status === "processing"
        );
        if (hasActive) {
          startSseStream();
        }
      }
    } finally {
      setLoading(false);
    }
  }, [fetchStats, startSseStream]);

  useEffect(() => {
    loadInitial();
    return () => {
      if (sseRef.current) {
        sseRef.current.close();
        sseRef.current = null;
      }
    };
  }, [loadInitial]);

  const handleUploadComplete = () => {
    loadInitial();
    startSseStream();
  };

  const handleReprocess = async (id: string) => {
    setReprocessingId(id);
    try {
      const res = await fetch(`/api/documents/${id}/reprocess`, {
        method: "POST",
      });
      if (res.ok) {
        await loadInitial();
        startSseStream();
      }
    } finally {
      setReprocessingId(null);
    }
  };

  const handleDelete = async (id: string, fileName: string) => {
    if (!window.confirm(`Delete "${fileName}" and all its extracted records?`)) {
      return;
    }
    setDeletingId(id);
    try {
      const res = await fetch(`/api/documents/${id}`, { method: "DELETE" });
      if (res.ok) {
        await loadInitial();
      }
    } finally {
      setDeletingId(null);
    }
  };

  const filteredDocs =
    statusFilter === "all"
      ? docs
      : docs.filter((d) => d.status === statusFilter);

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Document Processing Dashboard
          </h1>
          <p className="text-sm text-slate-500">
            Upload invoices, receipts, scanned PDFs, images, Excel, and CSV files for automated extraction and validation.
          </p>
        </div>
        <button
          onClick={loadInitial}
          className="inline-flex items-center gap-1.5 self-start rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50"
        >
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      {/* Summary Stats */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>TOTAL DOCUMENTS</span>
            <FileText className="h-4 w-4 text-indigo-500" />
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {stats?.documents.total ?? docs.length}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            {stats?.documents.completed ?? 0} completed • {stats?.documents.failed ?? 0} failed
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>ACTIVE QUEUE</span>
            <Clock className="h-4 w-4 text-amber-500" />
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {(stats?.documents.queued ?? 0) + (stats?.documents.processing ?? 0)}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            {stats?.documents.processing ?? 0} processing • {stats?.documents.queued ?? 0} queued
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>FLAGGED RECORDS</span>
            <AlertTriangle className="h-4 w-4 text-rose-500" />
          </div>
          <p className="mt-2 text-2xl font-bold text-rose-600">
            {stats?.invoices.flagged ?? 0}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            Out of {stats?.invoices.total ?? 0} extracted invoices
          </p>
        </div>

        <Link
          href="/cross-verify"
          className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-indigo-300"
        >
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>CROSS-VERIFY ISSUES</span>
            <GitCompareArrows className="h-4 w-4 text-orange-500" />
          </div>
          <p className="mt-2 text-2xl font-bold text-orange-600">
            {stats?.crossVerifications.discrepancies ?? 0}
          </p>
          <p className="mt-0.5 text-xs text-indigo-600">
            View PDF↔PDF & PDF↔Excel →
          </p>
        </Link>
      </div>

      {/* Multi-File Uploader */}
      <Uploader onUploadComplete={handleUploadComplete} />

      {/* Documents List & Live Progress */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">
            Uploaded Documents ({filteredDocs.length})
          </h2>
          <div className="flex gap-1.5">
            {["all", "queued", "processing", "completed", "failed"].map((st) => (
              <button
                key={st}
                onClick={() => setStatusFilter(st)}
                className={`rounded-md px-2.5 py-1 text-xs font-medium capitalize transition ${
                  statusFilter === st
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {st}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Loading documents...
          </div>
        ) : filteredDocs.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No documents found. Upload files above to get started.
          </div>
        ) : (
          <div className="divide-y divide-slate-200">
            {filteredDocs.map((doc) => {
              const p = doc.progress;
              const isActive =
                doc.status === "queued" || doc.status === "processing";

              return (
                <div
                  key={doc._id}
                  className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold text-slate-900">
                        {doc.fileName}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] uppercase text-slate-600">
                        {doc.fileType}
                      </span>
                      <StatusBadge status={doc.status} />
                      {doc.flaggedCount > 0 && (
                        <span className="rounded-full bg-rose-100 px-2 py-0.5 text-xs font-medium text-rose-700">
                          {doc.flaggedCount} needs review
                        </span>
                      )}
                    </div>

                    {/* Live Progress Bar for Active Jobs */}
                    {isActive && p && (
                      <div className="max-w-xl space-y-1">
                        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                          <div
                            className="h-full rounded-full bg-indigo-600 transition-all duration-300"
                            style={{ width: `${p.percent}%` }}
                          />
                        </div>
                        <div className="flex flex-wrap items-center justify-between text-xs text-slate-600">
                          <span>
                            {p.percent}% • {p.message}
                          </span>
                          <span>
                            {p.total > 0 && `${p.current}/${p.total} (${p.remaining} left)`}
                            {p.etaSeconds !== null && p.etaSeconds !== undefined
                              ? ` • ~${p.etaSeconds}s ETA`
                              : ""}
                          </span>
                        </div>
                      </div>
                    )}

                    {/* Error / Security Rejection Message */}
                    {doc.status === "failed" && doc.errorMessage && (
                      <div className="flex items-center gap-1.5 text-xs text-rose-600">
                        <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                        <span>
                          [{doc.errorCode || "ERROR"}] {doc.errorMessage}
                        </span>
                      </div>
                    )}

                    {/* Completed Summary */}
                    {doc.status === "completed" && (
                      <p className="text-xs text-slate-500">
                        Extracted {doc.invoiceCount} record(s)
                        {doc.pageCount ? ` • ${doc.pageCount} page(s)` : ""}
                        {doc.sheetNames && doc.sheetNames.length > 0
                          ? ` • Sheets: ${doc.sheetNames.join(", ")}`
                          : ""}
                      </p>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    {doc.storagePath && (
                      <button
                        onClick={() => handleReprocess(doc._id)}
                        disabled={reprocessingId === doc._id || isActive}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        Reprocess
                      </button>
                    )}
                    <Link
                      href={`/documents/${doc._id}`}
                      className="inline-flex items-center gap-1 rounded-lg bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Inspect
                    </Link>
                    <button
                      onClick={() => handleDelete(doc._id, doc.fileName)}
                      disabled={deletingId === doc._id || isActive}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                      title="Delete document and all extracted records"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      {deletingId === doc._id ? "..." : "Delete"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
