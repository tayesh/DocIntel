import { NextRequest, NextResponse } from "next/server";
import {
  getEmbedDimensions,
  getGeminiApiKey,
  getGeminiEmbedModel,
} from "@/lib/env";
import { getCollections, toObjectId } from "@/lib/mongodb";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function embedQueryWithGemini(query: string): Promise<number[]> {
  const apiKey = getGeminiApiKey();
  if (!apiKey) {
    throw new Error("GEMINI_API_KEY is not configured in .env");
  }
  const model = getGeminiEmbedModel();
  const dimensions = getEmbedDimensions();
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:embedContent?key=${encodeURIComponent(
    apiKey
  )}`;

  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      model: `models/${model}`,
      content: { parts: [{ text: query }] },
      outputDimensionality: dimensions,
    }),
  });

  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`Gemini Embedding API error (${res.status}): ${errText}`);
  }

  const data = (await res.json()) as { embedding?: { values?: number[] } };
  const values = data.embedding?.values;
  if (!values || values.length === 0) {
    throw new Error("Gemini Embedding API returned an empty vector.");
  }

  const norm = Math.sqrt(values.reduce((acc, v) => acc + v * v, 0)) || 1;
  return values.map((v) => v / norm);
}

function dotProduct(a: number[], b: number[]): number {
  const len = Math.min(a.length, b.length);
  let sum = 0;
  for (let i = 0; i < len; i++) sum += a[i] * b[i];
  return sum;
}

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export async function GET(req: NextRequest) {
  try {
    const kwQ = (req.nextUrl.searchParams.get("kwQ") || "").trim();
    const smartQ = (req.nextUrl.searchParams.get("smartQ") || "").trim();
    const page = Math.max(1, Number(req.nextUrl.searchParams.get("page") || "1") || 1);
    const smartPage = Math.max(1, Number(req.nextUrl.searchParams.get("smartPage") || "1") || 1);
    const pageSize = Math.min(100, Math.max(1, Number(req.nextUrl.searchParams.get("pageSize") || "25") || 25));

    const { invoices, embeddings } = await getCollections();

    const [totalAllCount, embRows] = await Promise.all([
      invoices.countDocuments({}),
      embeddings
        .find({}, { projection: { invoiceId: 1, vector: 1 } })
        .toArray(),
    ]);

    const embeddedIdSet = new Set(embRows.map((e) => String(e.invoiceId)));
    const totalEmbeddedCount = embeddedIdSet.size;

    // 1. Keyword Search across ALL extracted records (paginated)
    const kwFilter: Record<string, unknown> = {};
    if (kwQ) {
      const rx = new RegExp(escapeRegex(kwQ), "i");
      kwFilter.$or = [
        { invoiceNumber: rx },
        { supplierName: rx },
        { customerName: rx },
        { fileName: rx },
        { rawText: rx },
        { "lineItems.description": rx },
      ];
    }

    const [kwTotalCount, allDocs] = await Promise.all([
      invoices.countDocuments(kwFilter),
      invoices
        .find(kwFilter)
        .sort({ createdAt: -1 })
        .skip((page - 1) * pageSize)
        .limit(pageSize)
        .toArray(),
    ]);

    const allRecords = allDocs.map((d) => ({
      invoice: { ...d, _id: String(d._id) },
      isEmbedded: embeddedIdSet.has(String(d._id)),
    }));

    // 2. Smart Search across AI-Indexed (Embedded) records
    let smartRecords: Array<{
      invoice: Record<string, unknown>;
      score?: number;
    }> = [];
    let smartWarning: string | null = null;

    let smartTotalItems = totalEmbeddedCount;

    if (smartQ) {
      try {
        const queryVec = await embedQueryWithGemini(smartQ);
        const allScored = embRows
          .map((e) => ({
            invoiceId: String(e.invoiceId),
            sim: dotProduct(queryVec, (e.vector as number[]) || []),
          }))
          .sort((a, b) => b.sim - a.sim);

        smartTotalItems = allScored.length;
        const pagedScored = allScored.slice(
          (smartPage - 1) * pageSize,
          smartPage * pageSize
        );

        const oids = pagedScored
          .map((s) => toObjectId(s.invoiceId))
          .filter((oid): oid is NonNullable<typeof oid> => oid !== null);

        const matched =
          oids.length > 0
            ? await invoices.find({ _id: { $in: oids } }).toArray()
            : [];
        const byId = new Map(matched.map((m) => [String(m._id), m]));

        smartRecords = pagedScored
          .map((s) => {
            const inv = byId.get(s.invoiceId);
            if (!inv) return null;
            return {
              invoice: { ...inv, _id: String(inv._id) },
              score: Number(Math.max(0, s.sim).toFixed(4)),
            };
          })
          .filter((x): x is NonNullable<typeof x> => x !== null);
      } catch (err) {
        smartWarning =
          err instanceof Error ? err.message : "Smart search unavailable";
      }
    } else {
      const embOids = Array.from(embeddedIdSet)
        .map((id) => toObjectId(id))
        .filter((oid): oid is NonNullable<typeof oid> => oid !== null);

      smartTotalItems = embOids.length;
      const embInvoices =
        embOids.length > 0
          ? await invoices
              .find({ _id: { $in: embOids } })
              .sort({ createdAt: -1 })
              .skip((smartPage - 1) * pageSize)
              .limit(pageSize)
              .toArray()
          : [];

      smartRecords = embInvoices.map((inv) => ({
        invoice: { ...inv, _id: String(inv._id) },
      }));
    }

    return NextResponse.json({
      counts: {
        totalAll: totalAllCount,
        totalEmbedded: totalEmbeddedCount,
      },
      pagination: {
        page,
        pageSize,
        totalItems: kwTotalCount,
        totalPages: Math.max(1, Math.ceil(kwTotalCount / pageSize)),
      },
      smartPagination: {
        page: smartPage,
        pageSize,
        totalItems: smartTotalItems,
        totalPages: Math.max(1, Math.ceil(smartTotalItems / pageSize)),
      },
      allRecords,
      smartRecords,
      smartWarning,
    });
  } catch (err) {
    console.error("GET /api/records error:", err);
    return NextResponse.json(
      { error: "Failed to load records." },
      { status: 500 }
    );
  }
}
