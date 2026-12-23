import { NextResponse } from "next/server";
import { getCollections } from "@/lib/mongodb";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const { documents, invoices, crossVerifications } = await getCollections();

    const [
      totalDocs,
      queuedDocs,
      processingDocs,
      completedDocs,
      failedDocs,
      totalInvoices,
      flaggedInvoices,
      discrepancies,
    ] = await Promise.all([
      documents.countDocuments({}),
      documents.countDocuments({ status: "queued" }),
      documents.countDocuments({ status: "processing" }),
      documents.countDocuments({ status: "completed" }),
      documents.countDocuments({ status: "failed" }),
      invoices.countDocuments({}),
      invoices.countDocuments({ needsReview: true }),
      crossVerifications.countDocuments({
        status: { $in: ["mismatch", "duplicate_conflict", "missing_counterpart"] },
      }),
    ]);

    return NextResponse.json({
      documents: {
        total: totalDocs,
        queued: queuedDocs,
        processing: processingDocs,
        completed: completedDocs,
        failed: failedDocs,
      },
      invoices: {
        total: totalInvoices,
        flagged: flaggedInvoices,
      },
      crossVerifications: {
        discrepancies,
      },
    });
  } catch (err) {
    console.error("GET /api/stats error:", err);
    return NextResponse.json(
      { error: "Failed to fetch dashboard stats." },
      { status: 500 }
    );
  }
}
