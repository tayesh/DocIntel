import { NextRequest, NextResponse } from "next/server";
import type { Document, UpdateFilter } from "mongodb";
import { getCollections, toObjectId } from "@/lib/mongodb";
import {
  computeDedupKey,
  normalizeTextKey,
  revalidateInvoice,
} from "@/lib/validator";
import type { LineItem, ManualCorrectionEntry } from "@/lib/types";

export const runtime = "nodejs";

export async function PATCH(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await context.params;
    const oid = toObjectId(id);
    if (!oid) {
      return NextResponse.json({ error: "Invalid invoice ID." }, { status: 400 });
    }

    const body = (await req.json()) as {
      invoiceNumber?: string | null;
      invoiceDate?: string | null;
      supplierName?: string | null;
      customerName?: string | null;
      currency?: string | null;
      subtotal?: number | null;
      tax?: number | null;
      total?: number | null;
      lineItems?: LineItem[];
    };

    const { invoices, documents } = await getCollections();
    const existing = await invoices.findOne({ _id: oid });
    if (!existing) {
      return NextResponse.json({ error: "Invoice not found." }, { status: 404 });
    }

    const now = new Date();
    const editableFields = [
      "invoiceNumber",
      "invoiceDate",
      "supplierName",
      "customerName",
      "currency",
      "subtotal",
      "tax",
      "total",
      "lineItems",
    ] as const;

    const corrections: ManualCorrectionEntry[] = [];
    const updates: Record<string, unknown> = { updatedAt: now };

    for (const field of editableFields) {
      if (field in body) {
        const oldVal = existing[field] ?? null;
        const newVal = body[field] ?? null;
        if (JSON.stringify(oldVal) !== JSON.stringify(newVal)) {
          corrections.push({
            editedAt: now.toISOString(),
            field,
            oldValue: oldVal,
            newValue: newVal,
          });
          updates[field] = newVal;
        }
      }
    }

    const merged = {
      invoiceNumber: (updates.invoiceNumber ?? existing.invoiceNumber) as string | null,
      invoiceDate: (updates.invoiceDate ?? existing.invoiceDate) as string | null,
      supplierName: (updates.supplierName ?? existing.supplierName) as string | null,
      customerName: (updates.customerName ?? existing.customerName) as string | null,
      currency: (updates.currency ?? existing.currency ?? "USD") as string,
      subtotal: (updates.subtotal !== undefined ? updates.subtotal : existing.subtotal) as number | null,
      tax: (updates.tax !== undefined ? updates.tax : existing.tax) as number | null,
      total: (updates.total !== undefined ? updates.total : existing.total) as number | null,
      lineItems: (updates.lineItems ?? existing.lineItems ?? []) as LineItem[],
    };

    const normalizedInvoiceNumber = normalizeTextKey(merged.invoiceNumber) || null;
    const dedupKey = computeDedupKey(merged.supplierName, merged.invoiceNumber);

    const { validationErrors, needsReview } = revalidateInvoice(merged);

    updates.normalizedInvoiceNumber = normalizedInvoiceNumber;
    updates.dedupKey = dedupKey;
    updates.validationErrors = validationErrors;
    updates.needsReview = needsReview;

    const updateQuery: UpdateFilter<Document> = {
      $set: updates,
    };
    if (corrections.length > 0) {
      updateQuery.$push = {
        manualCorrections: { $each: corrections },
      } as unknown as UpdateFilter<Document>["$push"];
    }

    await invoices.updateOne({ _id: oid }, updateQuery);

    // Keep parent document's flaggedCount accurate
    const parentDocId = existing.documentId as string | undefined;
    if (parentDocId) {
      const parentOid = toObjectId(parentDocId);
      if (parentOid) {
        const flagged = await invoices.countDocuments({
          documentId: parentDocId,
          needsReview: true,
        });
        await documents.updateOne(
          { _id: parentOid },
          { $set: { flaggedCount: flagged, updatedAt: now } }
        );
      }
    }

    const updated = await invoices.findOne({ _id: oid });
    return NextResponse.json({
      invoice: updated ? { ...updated, _id: String(updated._id) } : null,
      correctionsAdded: corrections.length,
    });
  } catch (err) {
    console.error("PATCH /api/invoices/[id] error:", err);
    return NextResponse.json(
      { error: "Failed to save manual correction." },
      { status: 500 }
    );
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
      return NextResponse.json({ error: "Invalid invoice ID." }, { status: 400 });
    }

    const { invoices, documents, embeddings, crossVerifications } =
      await getCollections();
    const existing = await invoices.findOne({ _id: oid });
    if (!existing) {
      return NextResponse.json({ error: "Invoice not found." }, { status: 404 });
    }

    const parentDocId = existing.documentId as string | undefined;

    await Promise.all([
      invoices.deleteOne({ _id: oid }),
      embeddings.deleteMany({ invoiceId: id }),
      crossVerifications.deleteMany({
        $or: [{ sourceInvoiceId: id }, { targetInvoiceId: id }],
      }),
    ]);

    if (parentDocId) {
      const parentOid = toObjectId(parentDocId);
      if (parentOid) {
        const [invCount, flaggedCount] = await Promise.all([
          invoices.countDocuments({ documentId: parentDocId }),
          invoices.countDocuments({ documentId: parentDocId, needsReview: true }),
        ]);
        await documents.updateOne(
          { _id: parentOid },
          {
            $set: {
              invoiceCount: invCount,
              flaggedCount,
              updatedAt: new Date(),
            },
          }
        );
      }
    }

    return NextResponse.json({ ok: true, deletedInvoiceId: id });
  } catch (err) {
    console.error("DELETE /api/invoices/[id] error:", err);
    return NextResponse.json(
      { error: "Failed to delete invoice record." },
      { status: 500 }
    );
  }
}
