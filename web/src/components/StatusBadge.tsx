import React from "react";

const STYLES: Record<string, string> = {
  queued: "bg-slate-100 text-slate-700 border-slate-200",
  processing: "bg-amber-50 text-amber-700 border-amber-200",
  completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
  failed: "bg-rose-50 text-rose-700 border-rose-200",
  matched: "bg-emerald-50 text-emerald-700 border-emerald-200",
  mismatch: "bg-rose-50 text-rose-700 border-rose-200",
  duplicate_conflict: "bg-amber-50 text-amber-800 border-amber-300",
  missing_counterpart: "bg-orange-50 text-orange-700 border-orange-200",
};

export default function StatusBadge({ status }: { status: string }) {
  const cls = STYLES[status] || "bg-slate-100 text-slate-700 border-slate-200";
  const label = status.replace(/_/g, " ");
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${cls}`}
    >
      {status === "processing" && (
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-amber-500" />
      )}
      {label}
    </span>
  );
}
