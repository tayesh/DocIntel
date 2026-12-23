"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, GitCompareArrows, RefreshCw } from "lucide-react";
import StatusBadge from "@/components/StatusBadge";
import type { CrossVerificationRecord } from "@/lib/types";

export default function CrossVerifyPage() {
  const [items, setItems] = useState<CrossVerificationRecord[]>([]);
  const [summary, setSummary] = useState<Record<string, number>>({});
  const [typeFilter, setTypeFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [pagination, setPagination] = useState({
    page: 1,
    pageSize: 25,
    totalItems: 0,
    totalPages: 1,
  });
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async (targetPage: number) => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (typeFilter !== "all") qs.set("type", typeFilter);
      if (statusFilter !== "all") qs.set("status", statusFilter);
      qs.set("page", String(targetPage));
      qs.set("pageSize", "25");
      const res = await fetch(`/api/cross-verify?${qs.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setItems(data.items || []);
        setSummary(data.summary || {});
        if (data.pagination) setPagination(data.pagination);
      }
    } finally {
      setLoading(false);
    }
  }, [typeFilter, statusFilter]);

  useEffect(() => {
    setPage(1);
    loadData(1);
  }, [loadData]);

  const handlePageChange = (newPage: number) => {
    setPage(newPage);
    loadData(newPage);
  };

  const renderPaginationBar = (position: "top" | "bottom") => (
    <div
      className={`flex flex-wrap items-center justify-between gap-3 bg-slate-50 px-4 py-2.5 text-xs text-slate-600 ${
        position === "top" ? "border-b border-slate-200" : "border-t border-slate-200"
      }`}
    >
      <span>
        Showing{" "}
        <strong>
          {pagination.totalItems === 0
            ? 0
            : (pagination.page - 1) * pagination.pageSize + 1}
        </strong>
        –
        <strong>
          {Math.min(
            pagination.page * pagination.pageSize,
            pagination.totalItems
          )}
        </strong>{" "}
        of <strong>{pagination.totalItems}</strong> record(s)
      </span>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => handlePageChange(Math.max(1, page - 1))}
          disabled={page <= 1 || loading}
          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
        >
          <ChevronLeft className="h-3.5 w-3.5" /> Prev
        </button>
        <span className="font-medium text-slate-700">
          Page {pagination.page} of {pagination.totalPages}
        </span>
        <button
          type="button"
          onClick={() =>
            handlePageChange(Math.min(pagination.totalPages, page + 1))
          }
          disabled={page >= pagination.totalPages || loading}
          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
        >
          Next <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <GitCompareArrows className="h-6 w-6 text-indigo-600" />
            Cross-Verification Report
          </h1>
          <p className="text-sm text-slate-500">
            Automated PDF ↔ PDF duplicate conflict detection and PDF ↔ Excel/CSV ledger reconciliation.
          </p>
        </div>

        <button
          onClick={() => loadData(page)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-4 w-4" /> Refresh
        </button>
      </div>

      {/* Summary Pills */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4">
          <p className="text-xs font-medium text-emerald-700">MATCHED</p>
          <p className="mt-1 text-2xl font-bold text-emerald-900">
            {summary.matched ?? 0}
          </p>
        </div>
        <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4">
          <p className="text-xs font-medium text-rose-700">MISMATCH / CONFLICT</p>
          <p className="mt-1 text-2xl font-bold text-rose-900">
            {summary.mismatch ?? 0}
          </p>
        </div>
        <div className="rounded-xl border border-orange-200 bg-orange-50/70 p-4">
          <p className="text-xs font-medium text-orange-700">MISSING COUNTERPART</p>
          <p className="mt-1 text-2xl font-bold text-orange-900">
            {summary.missing_counterpart ?? 0}
          </p>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center gap-2 text-xs font-medium text-slate-600">
          <span>Type:</span>
          {[
            { key: "all", label: "All" },
            { key: "pdf_vs_pdf", label: "PDF ↔ PDF" },
            { key: "pdf_vs_excel", label: "PDF ↔ Excel" },
          ].map((t) => (
            <button
              key={t.key}
              onClick={() => setTypeFilter(t.key)}
              className={`rounded-md px-2.5 py-1 transition ${
                typeFilter === t.key
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 text-xs font-medium text-slate-600">
          <span>Status:</span>
          {["all", "mismatch", "missing_counterpart", "matched"].map((s) => (
            <button
              key={s}
              onClick={() => setStatusFilter(s)}
              className={`rounded-md px-2.5 py-1 capitalize transition ${
                statusFilter === s
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {s.replace(/_/g, " ")}
            </button>
          ))}
        </div>
      </div>

      {/* Results Table */}
      <div className="overflow-hidden border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Loading cross-verification records...
          </div>
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No cross-verification records match the current filter.
          </div>
        ) : (
          <div className="overflow-x-auto">
            {renderPaginationBar("top")}
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Invoice #</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3">Target</th>
                  <th className="px-4 py-3">Discrepancies</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {items.map((cv) => (
                  <tr key={cv._id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-semibold text-slate-900">
                      {cv.invoiceNumber || "N/A"}
                    </td>
                    <td className="px-4 py-3 font-mono uppercase text-slate-600">
                      {cv.type === "pdf_vs_pdf" ? "PDF ↔ PDF" : "PDF ↔ Excel"}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={cv.status} />
                    </td>
                    <td className="px-4 py-3">
                      {cv.sourceDocumentId ? (
                        <Link
                          href={`/documents/${cv.sourceDocumentId}`}
                          className="font-medium text-indigo-600 hover:underline"
                        >
                          {cv.sourceFileName || cv.sourceDocumentId}
                        </Link>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      {cv.targetDocumentId ? (
                        <Link
                          href={`/documents/${cv.targetDocumentId}`}
                          className="font-medium text-indigo-600 hover:underline"
                        >
                          {cv.targetFileName || cv.targetDocumentId}
                        </Link>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                    <td className="max-w-md px-4 py-3 text-slate-600">
                      {cv.status === "missing_counterpart" ? (
                        <span className="text-orange-700">
                          In spreadsheet ledger, but no matching PDF/image invoice has been uploaded yet.
                        </span>
                      ) : cv.discrepancies && cv.discrepancies.length > 0 ? (
                        <ul className="space-y-0.5">
                          {cv.discrepancies.map((d, idx) => (
                            <li key={idx}>
                              <span className="font-semibold">{d.field}:</span>{" "}
                              {String(d.sourceValue ?? "—")} vs{" "}
                              {String(d.targetValue ?? "—")}
                              {d.difference !== null &&
                                d.difference !== undefined &&
                                ` (diff: ${d.difference})`}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-emerald-700">All fields match</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {renderPaginationBar("bottom")}
          </div>
        )}
      </div>
    </div>
  );
}
