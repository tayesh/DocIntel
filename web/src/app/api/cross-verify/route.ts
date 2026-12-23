import { NextRequest, NextResponse } from "next/server";
import { getCollections } from "@/lib/mongodb";

export const runtime = "nodejs";

export async function GET(req: NextRequest) {
  try {
    const { crossVerifications } = await getCollections();
    const type = req.nextUrl.searchParams.get("type");
    const status = req.nextUrl.searchParams.get("status");
    const page = Math.max(1, Number(req.nextUrl.searchParams.get("page") || "1") || 1);
    const pageSize = Math.min(100, Math.max(1, Number(req.nextUrl.searchParams.get("pageSize") || "25") || 25));

    const filter: Record<string, unknown> = {};
    if (type && type !== "all") filter.type = type;
    if (status && status !== "all") filter.status = status;

    const [totalItems, items, allCounts] = await Promise.all([
      crossVerifications.countDocuments(filter),
      crossVerifications
        .find(filter)
        .sort({ checkedAt: -1 })
        .skip((page - 1) * pageSize)
        .limit(pageSize)
        .toArray(),
      crossVerifications
        .aggregate([{ $group: { _id: "$status", count: { $sum: 1 } } }])
        .toArray(),
    ]);

    const summary: Record<string, number> = {
      matched: 0,
      mismatch: 0,
      missing_counterpart: 0,
    };
    for (const row of allCounts) {
      if (row._id) summary[String(row._id)] = Number(row.count);
    }

    return NextResponse.json({
      items: items.map((i) => ({ ...i, _id: String(i._id) })),
      summary,
      pagination: {
        page,
        pageSize,
        totalItems,
        totalPages: Math.max(1, Math.ceil(totalItems / pageSize)),
      },
    });
  } catch (err) {
    console.error("GET /api/cross-verify error:", err);
    return NextResponse.json(
      { error: "Failed to load cross-verification results." },
      { status: 500 }
    );
  }
}
