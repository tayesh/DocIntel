import fs from "node:fs";
import path from "node:path";
import { NextRequest, NextResponse } from "next/server";
import { getStorageDir } from "@/lib/env";
import { resolveStoragePath } from "@/lib/fileSecurity";
import { getCollections, toObjectId } from "@/lib/mongodb";
import type { ValidationErrorItem } from "@/lib/types";

export const runtime = "nodejs";

export async function GET(
  _req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await context.params;
    const oid = toObjectId(id);
    if (!oid) {
      return NextResponse.json({ error: "Invalid document ID." }, { status: 400 });
    }

    const { documents, invoices, crossVerifications } = await getCollections();
    const doc = await documents.findOne({ _id: oid });
    if (!doc) {
      return NextResponse.json({ error: "Document not found." }, { status: 404 });
    }

    const invList = await invoices
      .find({ documentId: id })
      .sort({ "sourceLocation.page": 1, "sourceLocation.row": 1 })
      .toArray();

    const cvList = await crossVerifications
      .find({ $or: [{ sourceDocumentId: id }, { targetDocumentId: id }] })
      .sort({ createdAt: -1 })
      .toArray();

    return NextResponse.json({
      document: { ...doc, _id: String(doc._id) },
      invoices: invList.map((i) => ({ ...i, _id: String(i._id) })),
      crossVerifications: cvList.map((c) => ({ ...c, _id: String(c._id) })),
    });
  } catch (err) {
    console.error("GET /api/documents/[id] error:", err);
    return NextResponse.json({ error: "Failed to load document." }, { status: 500 });
  }
}

export async function DELETE(
  _req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await context.params;
    const oid = toObjectId(id);
    if (!oid) {
      return NextResponse.json({ error: "Invalid document ID." }, { status: 400 });
    }

    const { documents, jobs, invoices, crossVerifications, embeddings } =
      await getCollections();

    const doc = await documents.findOne({ _id: oid });
    if (!doc) {
      return NextResponse.json({ error: "Document not found." }, { status: 404 });
    }

    const deletedFileName = String(doc.fileName || "");
    const deletedInvoices = await invoices
      .find(
        { documentId: id },
        { projection: { dedupKey: 1, normalizedInvoiceNumber: 1 } }
      )
      .toArray();
    const affectedDedupKeys = Array.from(
      new Set(
        deletedInvoices
          .map((i) => i.dedupKey as string | null)
          .filter((k): k is string => Boolean(k))
      )
    );

    // Remove stored inert .dat file and any generated preview from disk
    if (doc.storagePath) {
      const absPath = resolveStoragePath(String(doc.storagePath));
      if (fs.existsSync(absPath)) {
        try {
          fs.unlinkSync(absPath);
        } catch {
          // ignore if file lock is held briefly
        }
      }
    }
    const previewDir = path.join(getStorageDir(), "previews", id);
    if (fs.existsSync(previewDir)) {
      try {
        fs.rmSync(previewDir, { recursive: true, force: true });
      } catch {
        // ignore
      }
    }
    const previewPath = path.join(getStorageDir(), "previews", `${id}.png`);
    if (fs.existsSync(previewPath)) {
      try {
        fs.unlinkSync(previewPath);
      } catch {
        // ignore
      }
    }

    await Promise.all([
      documents.deleteOne({ _id: oid }),
      jobs.deleteMany({ documentId: oid }),
      invoices.deleteMany({ documentId: id }),
      crossVerifications.deleteMany({
        $or: [{ sourceDocumentId: id }, { targetDocumentId: id }],
      }),
      embeddings.deleteMany({ documentId: id }),
    ]);

    // Zero-LLM state reconciliation: promote oldest remaining duplicate to original
    // and scrub stale cross-verify/duplicate errors pointing to the deleted file.
    const now = new Date();
    const parentDocIdsToRefresh = new Set<string>();

    // 1. Scrub errors referencing the deleted document directly
    const referencingInvoices = await invoices
      .find({
        $or: [
          { "validationErrors.relatedDocumentId": id },
          ...(affectedDedupKeys.length > 0
            ? [{ dedupKey: { $in: affectedDedupKeys } }]
            : []),
        ],
      })
      .toArray();

    for (const inv of referencingInvoices) {
      const errs = (inv.validationErrors || []) as ValidationErrorItem[];
      const filtered = errs.filter((e) => {
        if (e.relatedDocumentId === id) return false;
        if (
          (e.code === "DUPLICATE_INVOICE_DETECTED" ||
            e.code === "DUPLICATE_INVOICE" ||
            e.code === "CROSS_VERIFY_PDF_CONFLICT" ||
            e.code === "CROSS_VERIFY_EXCEL_MISMATCH") &&
          deletedFileName &&
          e.message.includes(`'${deletedFileName}'`)
        ) {
          return false;
        }
        return true;
      });

      if (filtered.length !== errs.length) {
        const needsReview = filtered.some((e) => e.severity === "error");
        await invoices.updateOne(
          { _id: inv._id },
          { $set: { validationErrors: filtered, needsReview, updatedAt: now } }
        );
        if (inv.documentId) parentDocIdsToRefresh.add(String(inv.documentId));
      }
    }

    // 2. For each affected dedupKey, ensure the oldest remaining invoice is treated as original
    for (const dKey of affectedDedupKeys) {
      const remaining = await invoices
        .find({ dedupKey: dKey })
        .sort({ createdAt: 1 })
        .toArray();

      if (remaining.length > 0) {
        const oldest = remaining[0];
        const errs = (oldest.validationErrors || []) as ValidationErrorItem[];
        const cleaned = errs.filter(
          (e) =>
            e.code !== "DUPLICATE_INVOICE_DETECTED" &&
            e.code !== "DUPLICATE_INVOICE" &&
            e.code !== "CROSS_VERIFY_PDF_CONFLICT"
        );
        if (cleaned.length !== errs.length) {
          const needsReview = cleaned.some((e) => e.severity === "error");
          await invoices.updateOne(
            { _id: oldest._id },
            { $set: { validationErrors: cleaned, needsReview, updatedAt: now } }
          );
          if (oldest.documentId) {
            parentDocIdsToRefresh.add(String(oldest.documentId));
          }
        }
      }
    }

    // 3. Recompute flaggedCount on affected parent documents
    for (const parentId of parentDocIdsToRefresh) {
      const parentOid = toObjectId(parentId);
      if (!parentOid) continue;
      const flagged = await invoices.countDocuments({
        documentId: parentId,
        needsReview: true,
      });
      await documents.updateOne(
        { _id: parentOid },
        { $set: { flaggedCount: flagged, updatedAt: now } }
      );
    }

    return NextResponse.json({ ok: true, deletedId: id });
  } catch (err) {
    console.error("DELETE /api/documents/[id] error:", err);
    return NextResponse.json(
      { error: "Failed to delete document." },
      { status: 500 }
    );
  }
}
