import { NextRequest, NextResponse } from "next/server";
import {
  getEmbedDimensions,
  getGeminiApiKey,
  getGeminiEmbedModel,
} from "@/lib/env";
import { getCollections, toObjectId } from "@/lib/mongodb";

export const runtime = "nodejs";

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

  const data = (await res.json()) as {
    embedding?: { values?: number[] };
  };
  const values = data.embedding?.values;
  if (!values || values.length === 0) {
    throw new Error("Gemini Embedding API returned an empty vector.");
  }

  // L2-normalize so cosine similarity = simple dot product
  const norm = Math.sqrt(values.reduce((acc, v) => acc + v * v, 0)) || 1;
  return values.map((v) => v / norm);
}

function dotProduct(a: number[], b: number[]): number {
  const len = Math.min(a.length, b.length);
  let sum = 0;
  for (let i = 0; i < len; i++) {
    sum += a[i] * b[i];
  }
  return sum;
}

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export async function GET(req: NextRequest) {
  try {
    const q = (req.nextUrl.searchParams.get("q") || "").trim();
    const mode = (req.nextUrl.searchParams.get("mode") || "hybrid").toLowerCase();
    const needsReviewParam = req.nextUrl.searchParams.get("needsReview");
    const sourceType = req.nextUrl.searchParams.get("sourceType");
    const limit = Math.min(50, Number(req.nextUrl.searchParams.get("limit") || "25"));

    const { invoices, embeddings } = await getCollections();

    const baseFilter: Record<string, unknown> = {};
    if (needsReviewParam === "true") baseFilter.needsReview = true;
    if (needsReviewParam === "false") baseFilter.needsReview = false;
    if (sourceType && sourceType !== "all") baseFilter.sourceType = sourceType;

    // If no search query, return filtered recent invoices
    if (!q) {
      const recent = await invoices
        .find(baseFilter)
        .sort({ createdAt: -1 })
        .limit(limit)
        .toArray();
      return NextResponse.json({
        mode,
        results: recent.map((inv) => ({
          invoice: { ...inv, _id: String(inv._id) },
          score: 1,
          matchType: "filter",
        })),
      });
    }

    const keywordScores = new Map<string, number>();
    const semanticScores = new Map<string, number>();
    const invoiceMap = new Map<string, Record<string, unknown>>();

    // 1. Keyword Search (MongoDB regex across key fields)
    if (mode === "keyword" || mode === "hybrid") {
      const rx = new RegExp(escapeRegex(q), "i");
      const kwDocs = await invoices
        .find({
          ...baseFilter,
          $or: [
            { invoiceNumber: rx },
            { supplierName: rx },
            { customerName: rx },
            { fileName: rx },
            { rawText: rx },
            { "lineItems.description": rx },
          ],
        })
        .limit(limit)
        .toArray();

      kwDocs.forEach((doc, idx) => {
        const id = String(doc._id);
        invoiceMap.set(id, { ...doc, _id: id });
        // Rank score between 0.5 and 1.0
        keywordScores.set(id, 1 - idx * 0.015);
      });
    }

    // 2. Semantic Search (Gemini 768D + MongoDB embeddings cosine dot-product)
    let semanticWarning: string | null = null;
    if (mode === "semantic" || mode === "hybrid") {
      try {
        const queryVec = await embedQueryWithGemini(q);
        const embDocs = await embeddings
          .find({}, { projection: { invoiceId: 1, vector: 1 } })
          .toArray();

        const scored = embDocs
          .map((e) => ({
            invoiceId: String(e.invoiceId),
            sim: dotProduct(queryVec, (e.vector as number[]) || []),
          }))
          .sort((a, b) => b.sim - a.sim)
          .slice(0, limit * 2);

        const missingIds = scored
          .map((s) => toObjectId(s.invoiceId))
          .filter((oid): oid is NonNullable<typeof oid> => oid !== null);

        if (missingIds.length > 0) {
          const matchedInvoices = await invoices
            .find({ ...baseFilter, _id: { $in: missingIds } })
            .toArray();
          for (const inv of matchedInvoices) {
            const id = String(inv._id);
            invoiceMap.set(id, { ...inv, _id: id });
          }
          for (const s of scored) {
            if (invoiceMap.has(s.invoiceId)) {
              semanticScores.set(s.invoiceId, Math.max(0, s.sim));
            }
          }
        }
      } catch (err) {
        semanticWarning =
          err instanceof Error ? err.message : "Semantic search unavailable";
        if (mode === "semantic") {
          return NextResponse.json(
            { error: semanticWarning, results: [] },
            { status: 500 }
          );
        }
      }
    }

    // 3. Combine & rank results
    const combinedIds = new Set<string>([
      ...keywordScores.keys(),
      ...semanticScores.keys(),
    ]);

    const ranked = Array.from(combinedIds)
      .map((id) => {
        const kw = keywordScores.get(id) ?? 0;
        const sem = semanticScores.get(id) ?? 0;
        const score =
          mode === "keyword"
            ? kw
            : mode === "semantic"
              ? sem
              : kw * 0.45 + sem * 0.55;
        const matchType =
          kw > 0 && sem > 0 ? "hybrid" : kw > 0 ? "keyword" : "semantic";
        return {
          invoice: invoiceMap.get(id)!,
          score: Number(score.toFixed(4)),
          keywordScore: Number(kw.toFixed(4)),
          semanticScore: Number(sem.toFixed(4)),
          matchType,
        };
      })
      .filter((r) => r.invoice)
      .sort((a, b) => b.score - a.score)
      .slice(0, limit);

    return NextResponse.json({
      mode,
      warning: semanticWarning,
      results: ranked,
    });
  } catch (err) {
    console.error("GET /api/search error:", err);
    return NextResponse.json({ error: "Search failed." }, { status: 500 });
  }
}
