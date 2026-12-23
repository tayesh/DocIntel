"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Database,
  ExternalLink,
  Search,
  Sparkles,
} from "lucide-react";
import type { InvoiceRecord } from "@/lib/types";

interface AllRecordItem {
  invoice: InvoiceRecord;
  isEmbedded: boolean;
}

interface SmartRecordItem {
  invoice: InvoiceRecord;
  score?: number;
}

export default function AllRecordsPage() {
  const [activeTab, setActiveTab] = useState<"all" | "smart">("all");
  const [kwQuery, setKwQuery] = useState("");
  const [smartQuery, setSmartQuery] = useState("");
  const [page, setPage] = useState(1);
  const [smartPage, setSmartPage] = useState(1);
  const [pagination, setPagination] = useState({
    page: 1,
    pageSize: 25,
    totalItems: 0,
    totalPages: 1,
  });
  const [smartPagination, setSmartPagination] = useState({
    page: 1,
    pageSize: 25,
    totalItems: 0,
    totalPages: 1,
  });
  const [counts, setCounts] = useState({ totalAll: 0, totalEmbedded: 0 });
  const [allRecords, setAllRecords] = useState<AllRecordItem[]>([]);
  const [smartRecords, setSmartRecords] = useState<SmartRecordItem[]>([]);
  const [smartWarning, setSmartWarning] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchRecords = useCallback(
    async (kw: string, smart: string, targetPage: number, targetSmartPage: number) => {
      setLoading(true);
      setSmartWarning(null);
      try {
        const qs = new URLSearchParams();
        if (kw.trim()) qs.set("kwQ", kw.trim());
        if (smart.trim()) qs.set("smartQ", smart.trim());
        qs.set("page", String(targetPage));
        qs.set("smartPage", String(targetSmartPage));
        qs.set("pageSize", "25");

        const res = await fetch(`/api/records?${qs.toString()}`);
        if (res.ok) {
          const data = await res.json();
          setCounts(data.counts || { totalAll: 0, totalEmbedded: 0 });
          if (data.pagination) setPagination(data.pagination);
          if (data.smartPagination) setSmartPagination(data.smartPagination);
          setAllRecords(data.allRecords || []);
          setSmartRecords(data.smartRecords || []);
          if (data.smartWarning) setSmartWarning(data.smartWarning);
        }
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    fetchRecords("", "", 1, 1);
  }, [fetchRecords]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (activeTab === "all") {
      setPage(1);
      fetchRecords(kwQuery, smartQuery, 1, smartPage);
    } else {
      setSmartPage(1);
      fetchRecords(kwQuery, smartQuery, page, 1);
    }
  };

  const handlePageChange = (newPage: number) => {
    setPage(newPage);
    fetchRecords(kwQuery, smartQuery, newPage, smartPage);
  };

  const handleSmartPageChange = (newPage: number) => {
    setSmartPage(newPage);
    fetchRecords(kwQuery, smartQuery, page, newPage);
  };

  const renderPaginationBar = (
    position: "top" | "bottom",
    pag: { page: number; pageSize: number; totalItems: number; totalPages: number },
    onChange: (p: number) => void
  ) => (
    <div
      className={`flex flex-wrap items-center justify-between gap-3 bg-slate-50 px-4 py-2.5 text-xs text-slate-600 ${
        position === "top" ? "border-b border-slate-200" : "border-t border-slate-200"
      }`}
    >
      <span>
        Showing{" "}
        <strong>{pag.totalItems === 0 ? 0 : (pag.page - 1) * pag.pageSize + 1}</strong>–
        <strong>
          {Math.min(pag.page * pag.pageSize, pag.totalItems)}
        </strong>{" "}
        of <strong>{pag.totalItems}</strong> record(s)
      </span>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => onChange(Math.max(1, pag.page - 1))}
          disabled={pag.page <= 1 || loading}
          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
        >
          <ChevronLeft className="h-3.5 w-3.5" /> Prev
        </button>
        <span className="font-medium text-slate-700">
          Page {pag.page} of {pag.totalPages}
        </span>
        <button
          type="button"
          onClick={() => onChange(Math.min(pag.totalPages, pag.page + 1))}
          disabled={pag.page >= pag.totalPages || loading}
          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
        >
          Next <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Extracted Records
          </h1>
          <p className="text-sm text-slate-500">
            Switch between all extracted records (keyword search) and AI-indexed records (smart search).
          </p>
        </div>

        {/* Two Toggle Buttons with Total Counts */}
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm">
          <button
            type="button"
            onClick={() => setActiveTab("all")}
            className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition ${
              activeTab === "all"
                ? "bg-slate-900 text-white shadow-sm"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Database className="h-4 w-4" />
            <span>All Records</span>
            <span
              className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                activeTab === "all"
                  ? "bg-white/20 text-white"
                  : "bg-slate-100 text-slate-700"
              }`}
            >
              {counts.totalAll}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("smart")}
            className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition ${
              activeTab === "smart"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Sparkles className="h-4 w-4" />
            <span>Smart Records</span>
            <span
              className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                activeTab === "smart"
                  ? "bg-white/20 text-white"
                  : "bg-indigo-50 text-indigo-700"
              }`}
            >
              {counts.totalEmbedded}
            </span>
          </button>
        </div>
      </div>

      {/* Dynamic Single Search Bar */}
      <form
        onSubmit={handleSubmit}
        className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        {activeTab === "all" ? (
          <>
            <div className="flex flex-col gap-2 sm:flex-row">
              <div className="relative flex-1">
                <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  value={kwQuery}
                  onChange={(e) => setKwQuery(e.target.value)}
                  placeholder="Keyword search by invoice #, supplier, customer, or filename..."
                  className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-slate-700 focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="rounded-lg bg-slate-900 px-5 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {loading ? "Searching..." : "Keyword Search"}
              </button>
            </div>
            <p className="mt-2 text-xs text-slate-500">
              Showing keyword-searchable records •{" "}
              <strong className="text-slate-700">{counts.totalAll}</strong> total record(s) available
            </p>
          </>
        ) : (
          <>
            <div className="flex flex-col gap-2 sm:flex-row">
              <div className="relative flex-1">
                <Sparkles className="absolute left-3 top-2.5 h-4 w-4 text-indigo-400" />
                <input
                  type="text"
                  value={smartQuery}
                  onChange={(e) => setSmartQuery(e.target.value)}
                  placeholder='Smart search by meaning, e.g. "cloud server hosting" or "morning coffee"...'
                  className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="rounded-lg bg-indigo-600 px-5 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                {loading ? "Searching..." : "Smart Search"}
              </button>
            </div>
            <p className="mt-2 text-xs text-slate-500">
              Showing AI-indexed (embedded) records •{" "}
              <strong className="text-indigo-700">{counts.totalEmbedded}</strong> total record(s) available
            </p>
            {counts.totalEmbedded < counts.totalAll && (
              <div className="mt-2.5 rounded-lg border border-indigo-200 bg-indigo-50/70 px-3 py-2 text-xs text-indigo-900">
                <strong>Free-Tier Demo Scope:</strong> {counts.totalEmbedded} of{" "}
                {counts.totalAll} extracted records are semantically indexed. Large
                bundles are capped at 15 records per file to stay within free-tier
                Gemini API rate limits—upgrade your API plan and raise{" "}
                <code className="rounded bg-indigo-100 px-1 py-0.5 font-mono text-[11px]">
                  MAX_EMBED_RECORDS_PER_DOC
                </code>{" "}
                to index every record for Smart Search.
              </div>
            )}
            {smartWarning && (
              <p className="mt-2 rounded bg-amber-50 px-2.5 py-1.5 text-xs text-amber-800">
                {smartWarning}
              </p>
            )}
          </>
        )}
      </form>

      {/* Single Dynamic Table */}
      <div className="overflow-hidden border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Loading records...
          </div>
        ) : activeTab === "all" ? (
          allRecords.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">
              No records match your keyword search.
            </div>
          ) : (
            <div className="overflow-x-auto">
              {renderPaginationBar("top", pagination, handlePageChange)}
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 font-semibold uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Invoice #</th>
                    <th className="px-4 py-3">Supplier</th>
                    <th className="px-4 py-3">Source File</th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Total</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {allRecords.map(({ invoice, isEmbedded }) => (
                    <tr key={invoice._id} className="hover:bg-slate-50">
                      <td className="px-4 py-3 font-semibold text-slate-900">
                        {invoice.invoiceNumber || "No Inv #"}
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        {invoice.supplierName || "Unknown Supplier"}
                      </td>
                      <td className="px-4 py-3 text-slate-500">
                        {invoice.fileName}{" "}
                        <span className="ml-1 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] uppercase">
                          {invoice.sourceType}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-slate-500">
                        {invoice.invoiceDate || "N/A"}
                      </td>
                      <td className="px-4 py-3 font-medium text-slate-900">
                        {invoice.currency || "USD"}{" "}
                        {invoice.total !== null && invoice.total !== undefined
                          ? Number(invoice.total).toFixed(2)
                          : "N/A"}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-1">
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              isEmbedded
                                ? "bg-indigo-50 text-indigo-700"
                                : "bg-slate-100 text-slate-600"
                            }`}
                          >
                            {isEmbedded ? "Smart Indexed" : "Keyword Only"}
                          </span>
                          {invoice.needsReview && (
                            <span className="inline-flex items-center gap-0.5 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-medium text-rose-700">
                              <AlertTriangle className="h-2.5 w-2.5" /> Review
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Link
                          href={`/documents/${invoice.documentId}`}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
                        >
                          Inspect <ExternalLink className="h-3 w-3" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {renderPaginationBar("bottom", pagination, handlePageChange)}
            </div>
          )
        ) : smartRecords.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No smart-indexed records found.
          </div>
        ) : (
          <div className="overflow-x-auto">
            {renderPaginationBar("top", smartPagination, handleSmartPageChange)}
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Invoice #</th>
                  <th className="px-4 py-3">Supplier</th>
                  <th className="px-4 py-3">Source File</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Total</th>
                  <th className="px-4 py-3">Match</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {smartRecords.map(({ invoice, score }) => (
                  <tr key={invoice._id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-semibold text-slate-900">
                      {invoice.invoiceNumber || "No Inv #"}
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {invoice.supplierName || "Unknown Supplier"}
                    </td>
                    <td className="px-4 py-3 text-slate-500">
                      {invoice.fileName}{" "}
                      <span className="ml-1 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] uppercase">
                        {invoice.sourceType}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-500">
                      {invoice.invoiceDate || "N/A"}
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {invoice.currency || "USD"}{" "}
                      {invoice.total !== null && invoice.total !== undefined
                        ? Number(invoice.total).toFixed(2)
                        : "N/A"}
                    </td>
                    <td className="px-4 py-3">
                      {score !== undefined ? (
                        <span className="rounded bg-indigo-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-indigo-700">
                          {(score * 100).toFixed(0)}% match
                        </span>
                      ) : (
                        <span className="rounded bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                          AI Indexed
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        href={`/documents/${invoice.documentId}`}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
                      >
                        Inspect <ExternalLink className="h-3 w-3" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {renderPaginationBar("bottom", smartPagination, handleSmartPageChange)}
          </div>
        )}
      </div>
    </div>
  );
}
