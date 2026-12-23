import { NextRequest, NextResponse } from "next/server";
import { getCollections } from "@/lib/mongodb";
import { saveInertUpload, validateUploadedBuffer } from "@/lib/fileSecurity";

export const runtime = "nodejs";

export async function GET(req: NextRequest) {
  try {
    const { documents } = await getCollections();
    const status = req.nextUrl.searchParams.get("status");
    const limit = Math.min(200, Number(req.nextUrl.searchParams.get("limit") || "100"));

    const filter: Record<string, unknown> = {};
    if (status && status !== "all") {
      filter.status = status;
    }

    const docs = await documents
      .find(filter)
      .sort({ createdAt: -1 })
      .limit(limit)
      .toArray();

    return NextResponse.json({
      documents: docs.map((d) => ({ ...d, _id: String(d._id) })),
    });
  } catch (err) {
    console.error("GET /api/documents error:", err);
    return NextResponse.json(
      { error: "Failed to fetch documents from MongoDB." },
      { status: 500 }
    );
  }
}

export async function POST(req: NextRequest) {
  try {
    const formData = await req.formData();
    const files = formData.getAll("files").filter((f): f is File => f instanceof File);

    if (files.length === 0) {
      return NextResponse.json(
        { error: "No files uploaded. Use form field 'files'." },
        { status: 400 }
      );
    }

    const { documents, jobs } = await getCollections();
    const results: Array<Record<string, unknown>> = [];

    for (const file of files) {
      const arrayBuf = await file.arrayBuffer();
      const buffer = Buffer.from(arrayBuf);
      const sec = validateUploadedBuffer(file.name, buffer);
      const now = new Date();

      if (!sec.ok) {
        // Record blocked/rejected upload in MongoDB without writing malicious bytes to disk
        const failedDoc = {
          fileName: file.name,
          fileType: sec.fileType || "unknown",
          fileSizeBytes: sec.sizeBytes,
          fileHash: sec.sha256,
          storagePath: "",
          status: "failed",
          pageCount: null,
          sheetNames: [],
          invoiceCount: 0,
          flaggedCount: 0,
          extractedTextPreview: "",
          securityChecks: [],
          warnings: [],
          errorCode: sec.errorCode ?? "SECURITY_REJECTED",
          errorMessage: sec.errorMessage ?? "File rejected by security gateway.",
          progress: {
            stage: "failed",
            current: 0,
            total: 0,
            remaining: 0,
            percent: 0,
            itemsPerSec: null,
            etaSeconds: null,
            message: sec.errorMessage ?? "Rejected by security gateway.",
          },
          processingHistory: [
            {
              runAt: now,
              status: "failed",
              durationMs: 0,
              error: `[${sec.errorCode}] ${sec.errorMessage}`,
            },
          ],
          createdAt: now,
          updatedAt: now,
        };
        const ins = await documents.insertOne(failedDoc);
        results.push({
          ...failedDoc,
          _id: String(ins.insertedId),
          rejected: true,
        });
        continue;
      }

      // Tier 1 Dedup check: exact SHA-256 match against completed documents
      const existingSameFile = await documents.findOne(
        { fileHash: sec.sha256, status: "completed" },
        { projection: { fileName: 1 } }
      );
      const warnings: string[] = [];
      if (existingSameFile) {
        warnings.push(
          `Exact file duplicate of previously processed '${existingSameFile.fileName}' (SHA-256 match).`
        );
      }

      const { relativePath } = saveInertUpload(buffer);

      const docPayload = {
        fileName: file.name,
        fileType: sec.fileType,
        fileSizeBytes: sec.sizeBytes,
        fileHash: sec.sha256,
        storagePath: relativePath,
        status: "queued",
        pageCount: null,
        sheetNames: [],
        invoiceCount: 0,
        flaggedCount: 0,
        extractedTextPreview: "",
        securityChecks: ["gateway_magic_bytes_ok", "inert_uuid_storage"],
        warnings,
        errorCode: null,
        errorMessage: null,
        progress: {
          stage: "queued",
          current: 0,
          total: 1,
          remaining: 1,
          percent: 0,
          itemsPerSec: null,
          etaSeconds: null,
          message: "Queued for Python background worker...",
        },
        processingHistory: [],
        createdAt: now,
        updatedAt: now,
      };

      const docInsert = await documents.insertOne(docPayload);
      const docId = docInsert.insertedId;

      await jobs.insertOne({
        documentId: docId,
        status: "queued",
        attempts: 0,
        createdAt: now,
        updatedAt: now,
      });

      results.push({
        ...docPayload,
        _id: String(docId),
        rejected: false,
      });
    }

    return NextResponse.json({ documents: results }, { status: 201 });
  } catch (err) {
    console.error("POST /api/documents error:", err);
    return NextResponse.json(
      { error: "Failed to upload and enqueue documents." },
      { status: 500 }
    );
  }
}
