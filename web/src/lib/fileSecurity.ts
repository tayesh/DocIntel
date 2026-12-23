import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { getMaxFileSizeBytes, getStorageDir, PROJECT_ROOT } from "./env";

export const ALLOWED_EXTENSIONS = new Set([
  "pdf",
  "jpg",
  "jpeg",
  "png",
  "tiff",
  "tif",
  "xlsx",
  "xls",
  "csv",
]);

export interface SecurityCheckResult {
  ok: boolean;
  errorCode?: string;
  errorMessage?: string;
  fileType: string;
  sha256: string;
  sizeBytes: number;
}

function startsWithBytes(buf: Buffer, sig: number[]): boolean {
  if (buf.length < sig.length) return false;
  for (let i = 0; i < sig.length; i++) {
    if (buf[i] !== sig[i]) return false;
  }
  return true;
}

/**
 * Fast gateway security check before saving uploaded bytes to disk:
 * 1. Extension allowlist
 * 2. Size check (empty & max size)
 * 3. Magic-byte signature verification (blocks fake extensions & executables)
 * 4. Basic active-payload / script guard for text/CSV/PDF headers
 */
export function validateUploadedBuffer(
  fileName: string,
  buffer: Buffer
): SecurityCheckResult {
  const ext = path.extname(fileName).toLowerCase().replace(/^\./, "");
  const sha256 = crypto.createHash("sha256").update(buffer).digest("hex");
  const sizeBytes = buffer.length;

  if (!ALLOWED_EXTENSIONS.has(ext)) {
    return {
      ok: false,
      errorCode: "UNSUPPORTED_FILE_TYPE",
      errorMessage: `File extension '.${ext || "unknown"}' is not allowed.`,
      fileType: ext,
      sha256,
      sizeBytes,
    };
  }

  if (sizeBytes === 0) {
    return {
      ok: false,
      errorCode: "EMPTY_FILE",
      errorMessage: "Uploaded file is empty (0 bytes).",
      fileType: ext,
      sha256,
      sizeBytes,
    };
  }

  const maxBytes = getMaxFileSizeBytes();
  if (sizeBytes > maxBytes) {
    return {
      ok: false,
      errorCode: "FILE_TOO_LARGE",
      errorMessage: `File exceeds maximum allowed size (${Math.round(maxBytes / (1024 * 1024))} MB).`,
      fileType: ext,
      sha256,
      sizeBytes,
    };
  }

  // Block Windows PE executables (MZ) or ELF binaries disguised as documents
  if (startsWithBytes(buffer, [0x4d, 0x5a]) || startsWithBytes(buffer, [0x7f, 0x45, 0x4c, 0x46])) {
    return {
      ok: false,
      errorCode: "MALICIOUS_EXECUTABLE_HEADER",
      errorMessage: "Executable binary signature detected inside upload.",
      fileType: ext,
      sha256,
      sizeBytes,
    };
  }

  // Magic-byte verification by claimed extension
  if (ext === "pdf") {
    if (!buffer.subarray(0, 1024).includes(Buffer.from("%PDF-"))) {
      return {
        ok: false,
        errorCode: "MAGIC_BYTE_MISMATCH",
        errorMessage: "File claims to be PDF but lacks %PDF- header.",
        fileType: ext,
        sha256,
        sizeBytes,
      };
    }
  } else if (ext === "jpg" || ext === "jpeg") {
    if (!startsWithBytes(buffer, [0xff, 0xd8, 0xff])) {
      return {
        ok: false,
        errorCode: "MAGIC_BYTE_MISMATCH",
        errorMessage: "File claims to be JPEG but lacks FF D8 FF header.",
        fileType: ext,
        sha256,
        sizeBytes,
      };
    }
  } else if (ext === "png") {
    if (!startsWithBytes(buffer, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) {
      return {
        ok: false,
        errorCode: "MAGIC_BYTE_MISMATCH",
        errorMessage: "File claims to be PNG but lacks PNG signature.",
        fileType: ext,
        sha256,
        sizeBytes,
      };
    }
  } else if (ext === "tiff" || ext === "tif") {
    const isLE = startsWithBytes(buffer, [0x49, 0x49, 0x2a, 0x00]);
    const isBE = startsWithBytes(buffer, [0x4d, 0x4d, 0x00, 0x2a]);
    if (!isLE && !isBE) {
      return {
        ok: false,
        errorCode: "MAGIC_BYTE_MISMATCH",
        errorMessage: "File claims to be TIFF but lacks II*/MM* header.",
        fileType: ext,
        sha256,
        sizeBytes,
      };
    }
  } else if (ext === "xlsx") {
    if (!startsWithBytes(buffer, [0x50, 0x4b, 0x03, 0x04])) {
      return {
        ok: false,
        errorCode: "MAGIC_BYTE_MISMATCH",
        errorMessage: "File claims to be XLSX but lacks ZIP/OOXML PK header.",
        fileType: ext,
        sha256,
        sizeBytes,
      };
    }
  } else if (ext === "xls") {
    // Legacy OLE2 Compound Document or XML-based XLS
    const isOle2 = startsWithBytes(buffer, [0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1]);
    const head = buffer.subarray(0, 256).toString("utf8").trimStart().toLowerCase();
    const isXmlXls = head.startsWith("<?xml") || head.startsWith("<workbook");
    if (!isOle2 && !isXmlXls) {
      return {
        ok: false,
        errorCode: "MAGIC_BYTE_MISMATCH",
        errorMessage: "File claims to be XLS but lacks OLE2 header.",
        fileType: ext,
        sha256,
        sizeBytes,
      };
    }
  } else if (ext === "csv") {
    // Reject binary null bytes in CSV
    if (buffer.subarray(0, 8192).includes(0x00)) {
      return {
        ok: false,
        errorCode: "MAGIC_BYTE_MISMATCH",
        errorMessage: "CSV file contains binary null bytes.",
        fileType: ext,
        sha256,
        sizeBytes,
      };
    }
  }

  return { ok: true, fileType: ext, sha256, sizeBytes };
}

/**
 * Save uploaded file as an inert `<uuid>.dat` inside `storage/uploads/`
 * so the OS can never execute uploaded files and path traversal is impossible.
 * Returns a relative path like `storage/uploads/<uuid>.dat` for MongoDB.
 */
export function saveInertUpload(buffer: Buffer): {
  relativePath: string;
  absolutePath: string;
} {
  const storageDir = getStorageDir();
  const uploadsDir = path.join(storageDir, "uploads");
  fs.mkdirSync(uploadsDir, { recursive: true });

  const uuidName = `${crypto.randomUUID()}.dat`;
  const absolutePath = path.join(uploadsDir, uuidName);
  fs.writeFileSync(absolutePath, buffer);

  const relativePath = path.relative(PROJECT_ROOT, absolutePath).replace(/\\/g, "/");
  return { relativePath, absolutePath };
}

export function resolveStoragePath(storagePath: string): string {
  if (path.isAbsolute(storagePath)) {
    return storagePath;
  }
  return path.join(PROJECT_ROOT, storagePath);
}

export function getMimeTypeForFileType(fileType: string): string {
  switch (fileType.toLowerCase()) {
    case "pdf":
      return "application/pdf";
    case "jpg":
    case "jpeg":
      return "image/jpeg";
    case "png":
      return "image/png";
    case "tiff":
    case "tif":
      return "image/tiff";
    case "xlsx":
      return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    case "xls":
      return "application/vnd.ms-excel";
    case "csv":
      return "text/csv; charset=utf-8";
    default:
      return "application/octet-stream";
  }
}
