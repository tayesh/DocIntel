import fs from "node:fs";
import path from "node:path";
import { NextRequest, NextResponse } from "next/server";
import { getStorageDir } from "@/lib/env";
import { getMimeTypeForFileType, resolveStoragePath } from "@/lib/fileSecurity";
import { getCollections, toObjectId } from "@/lib/mongodb";

export const runtime = "nodejs";

export async function GET(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await context.params;
    const oid = toObjectId(id);
    if (!oid) {
      return NextResponse.json({ error: "Invalid document ID." }, { status: 400 });
    }

    const { documents } = await getCollections();
    const doc = await documents.findOne({ _id: oid });
    if (!doc || !doc.storagePath) {
      return NextResponse.json({ error: "Stored file not found." }, { status: 404 });
    }

    const isPreview = req.nextUrl.searchParams.get("preview") === "1";
    const fileType = String(doc.fileType || "").toLowerCase();
    if (isPreview && (fileType === "tiff" || fileType === "tif")) {
      const pageNum = Math.max(1, Number(req.nextUrl.searchParams.get("page") || "1") || 1);
      const perPagePath = path.join(getStorageDir(), "previews", id, `page_${pageNum}.png`);
      const legacyPath = path.join(getStorageDir(), "previews", `${id}.png`);
      const chosen = fs.existsSync(perPagePath)
        ? perPagePath
        : pageNum === 1 && fs.existsSync(legacyPath)
          ? legacyPath
          : null;

      if (chosen) {
        const pngBuf = fs.readFileSync(chosen);
        return new NextResponse(pngBuf, {
          status: 200,
          headers: {
            "Content-Type": "image/png",
            "Content-Disposition": `inline; filename="${id}_page_${pageNum}.png"`,
            "X-Content-Type-Options": "nosniff",
          },
        });
      }
    }

    const absPath = resolveStoragePath(doc.storagePath);
    if (!fs.existsSync(absPath)) {
      return NextResponse.json({ error: "File missing on disk." }, { status: 404 });
    }

    const fileBuffer = fs.readFileSync(absPath);
    const mime = getMimeTypeForFileType(doc.fileType || "");
    const safeName = String(doc.fileName || "document").replace(/["\r\n]/g, "_");

    return new NextResponse(fileBuffer, {
      status: 200,
      headers: {
        "Content-Type": mime,
        "Content-Disposition": `inline; filename="${safeName}"`,
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox",
      },
    });
  } catch (err) {
    console.error("GET /api/documents/[id]/file error:", err);
    return NextResponse.json({ error: "Failed to read file." }, { status: 500 });
  }
}
