import fs from "node:fs";
import path from "node:path";

/**
 * Resolve project root (parent of `web/`) and load `../.env` once into process.env
 * so users only have to maintain a single `.env` file at the repo root.
 */
export const PROJECT_ROOT = path.resolve(process.cwd(), "..");

let loaded = false;

export function ensureRootEnvLoaded(): void {
  if (loaded) return;
  loaded = true;

  const candidates = [
    path.join(process.cwd(), ".env"),
    path.join(PROJECT_ROOT, ".env"),
  ];

  for (const envPath of candidates) {
    if (!fs.existsSync(envPath)) continue;
    const raw = fs.readFileSync(envPath, "utf8");
    for (const line of raw.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) continue;
      const eqIdx = trimmed.indexOf("=");
      if (eqIdx <= 0) continue;
      const key = trimmed.slice(0, eqIdx).trim();
      let val = trimmed.slice(eqIdx + 1).trim();
      if (
        (val.startsWith('"') && val.endsWith('"')) ||
        (val.startsWith("'") && val.endsWith("'"))
      ) {
        val = val.slice(1, -1);
      }
      if (!process.env[key]) {
        process.env[key] = val;
      }
    }
  }
}

export function getMongoUri(): string {
  ensureRootEnvLoaded();
  return process.env.MONGODB_URI || "mongodb://localhost:27017/doc_intel";
}

export function getMongoDbName(): string {
  ensureRootEnvLoaded();
  return process.env.MONGODB_DB_NAME || "doc_intel";
}

export function getGeminiApiKey(): string {
  ensureRootEnvLoaded();
  return process.env.GEMINI_API_KEY || "";
}

export function getGeminiEmbedModel(): string {
  ensureRootEnvLoaded();
  return process.env.GEMINI_EMBED_MODEL || "gemini-embedding-001";
}

export function getEmbedDimensions(): number {
  ensureRootEnvLoaded();
  return Number(process.env.EMBED_DIMENSIONS || "768");
}

export function getStorageDir(): string {
  ensureRootEnvLoaded();
  return process.env.STORAGE_DIR || path.join(PROJECT_ROOT, "storage");
}

export function getMaxFileSizeBytes(): number {
  ensureRootEnvLoaded();
  const mb = Number(process.env.MAX_FILE_SIZE_MB || "100");
  return mb * 1024 * 1024;
}
