import fs from "node:fs";
import { NextRequest, NextResponse } from "next/server";
import { resolveStoragePath } from "@/lib/fileSecurity";
import { getCollections, toObjectId } from "@/lib/mongodb";

export const runtime = "nodejs";

export async function POST(
  _req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await context.params;
    const oid = toObjectId(id);
    if (!oid) {
      return NextResponse.json({ error: "Invalid document ID." }, { status: 400 });
    }

    const { documents, jobs } = await getCollections();
    const doc = await documents.findOne({ _id: oid });
    if (!doc) {
      return NextResponse.json({ error: "Document not found." }, { status: 404 });
    }

    if (!doc.storagePath || !fs.existsSync(resolveStoragePath(doc.storagePath))) {
      return NextResponse.json(
        { error: "Cannot reprocess: original file was rejected or is missing on disk." },
        { status: 400 }
      );
    }

    const now = new Date();
    await documents.updateOne(
      { _id: oid },
      {
        $set: {
          status: "queued",
          errorCode: null,
          errorMessage: null,
          updatedAt: now,
          progress: {
            stage: "queued",
            current: 0,
            total: 1,
            remaining: 1,
            percent: 0,
            itemsPerSec: null,
            etaSeconds: null,
            message: "Re-queued for Python background worker...",
          },
        },
      }
    );

    await jobs.insertOne({
      documentId: oid,
      status: "queued",
      attempts: 0,
      createdAt: now,
      updatedAt: now,
    });

    return NextResponse.json({ ok: true, status: "queued" });
  } catch (err) {
    console.error("POST /api/documents/[id]/reprocess error:", err);
    return NextResponse.json({ error: "Failed to re-queue document." }, { status: 500 });
  }
}
