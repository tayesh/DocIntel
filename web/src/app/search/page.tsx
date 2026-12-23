"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ExternalLink, Search as SearchIcon, Sparkles } from "lucide-react";
import type { InvoiceRecord } from "@/lib/types";

interface SearchResultItem {
  invoice: InvoiceRecord;
  score: number;
  keywordScore?: number;
  semanticScore?: number;
  matchType: string;
}

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"hybrid" | "keyword" | "semantic">("hybrid");
  const [needsReview, setNeedsReview] = useState<string>("all");
  const [sourceType, setSourceType] = useState<string>("all");
  const [results, setResults] = useState<SearchResultItem[]>([]);
  const [warning, setWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const runSearch = useCallback(async () => {
    setLoading(true);
    setError(null);
    setWarning(null);
    try {
      const qs = new URLSearchParams();
      if (query.trim()) qs.set("q", query.trim());
      qs.set("mode", mode);
      if (needsReview !== "all") qs.set("needsReview", needsReview);
      if (sourceType !== "all") qs.set("sourceType", sourceType);

      const res = await fetch(`/api/search?${qs.toString()}`);
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || "Search failed.");
        setResults([]);
      } else {
        setResults(data.results || []);
        if (data.warning) setWarning(data.warning);
      }
    } catch {
      setError("Network error while searching.");
    } finally {
      setLoading(false);
    }
  }, [query, mode, needsReview, sourceType]);

  useEffect(() => {
    runSearch();
  }, [runSearch]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    runSearch();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Keyword & Semantic Search
        </h1>
        <p className="text-sm text-slate-500">
          Search extracted invoices by exact keywords (invoice #, supplier, line items) or natural-language meaning via Gemini 768D embeddings.
        </p>
      </div>

      {/* Search Bar & Filters */}
      <form
        onSubmit={handleSubmit}
        className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1">
            <SearchIcon className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder='Try "cloud hosting servers", "INV-2026-1001", or "office coffee snacks"...'
              className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-5 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            <Sparkles className="h-4 w-4" />
            {loading ? "Searching..." : "Search"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs">
          <div className="flex items-center gap-1.5">
            <span className="font-medium text-slate-600">Mode:</span>
            {(["hybrid", "keyword", "semantic"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className={`rounded-md px-2.5 py-1 font-medium capitalize ${
                  mode === m
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                {m}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <span className="font-medium text-slate-600">Review Status:</span>
            <select
              value={needsReview}
              onChange={(e) => setNeedsReview(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs"
            >
              <option value="all">All Records</option>
              <option value="true">Needs Review Only</option>
              <option value="false">Validated OK Only</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="font-medium text-slate-600">Source Type:</span>
            <select
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs"
            >
              <option value="all">All Types</option>
              <option value="pdf">PDF</option>
              <option value="image">Image / Scan</option>
              <option value="xlsx">XLSX</option>
              <option value="xls">XLS</option>
              <option value="csv">CSV</option>
            </select>
          </div>
        </div>
      </form>

      {warning && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          Semantic search notice: {warning} (showing keyword results)
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          {error}
        </div>
      )}

      {/* Results */}
      <div className="space-y-3">
        {results.length === 0 && !loading ? (
          <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            No matching invoices found.
          </div>
        ) : (
          results.map(({ invoice, score, matchType }) => (
            <div
              key={invoice._id}
              className="flex flex-col justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:flex-row sm:items-center"
            >
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-bold text-slate-900">
                    {invoice.invoiceNumber || "No Invoice #"}
                  </span>
                  <span className="text-sm text-slate-700">
                    — {invoice.supplierName || "Unknown Supplier"}
                  </span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] uppercase text-slate-600">
                    {invoice.sourceType}
                  </span>
                  {invoice.needsReview && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-xs font-medium text-rose-700">
                      <AlertTriangle className="h-3 w-3" /> Needs Review
                    </span>
                  )}
                </div>

                <p className="text-xs text-slate-500">
                  File: {invoice.fileName} • Date: {invoice.invoiceDate || "N/A"} •
                  Customer: {invoice.customerName || "N/A"} • Total:{" "}
                  <strong className="text-slate-800">
                    {invoice.currency || "USD"}{" "}
                    {invoice.total !== null && invoice.total !== undefined
                      ? Number(invoice.total).toFixed(2)
                      : "N/A"}
                  </strong>
                </p>
              </div>

              <div className="flex shrink-0 items-center gap-3">
                <div className="text-right">
                  <span className="block rounded bg-indigo-50 px-2 py-0.5 font-mono text-[11px] font-medium text-indigo-700">
                    {matchType} • {(score * 100).toFixed(0)}%
                  </span>
                </div>
                <Link
                  href={`/documents/${invoice.documentId}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Inspect <ExternalLink className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
