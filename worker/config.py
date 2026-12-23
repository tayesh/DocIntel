"""Central configuration for the Python Document Intelligence worker.

Includes the Windows IPv4 DNS fallback for generativelanguage.googleapis.com
so Gemini API calls never fail with Errno 11003 on AF_UNSPEC lookups.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Windows IPv4 DNS fallback (prevents Errno 11003 on AF_UNSPEC lookups)
# ---------------------------------------------------------------------------
_ORIG_GETADDRINFO = socket.getaddrinfo


def _ipv4_fallback_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        return _ORIG_GETADDRINFO(host, port, family, type, proto, flags)
    except socket.gaierror:
        if family == 0:
            return _ORIG_GETADDRINFO(host, port, socket.AF_INET, type, proto, flags)
        raise


def install_ipv4_dns_fallback() -> None:
    """Install safe IPv4 DNS fallback globally once."""
    if socket.getaddrinfo is not _ipv4_fallback_getaddrinfo:
        socket.getaddrinfo = _ipv4_fallback_getaddrinfo


install_ipv4_dns_fallback()

# ---------------------------------------------------------------------------
# Paths & Environment
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017/doc_intel")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "doc_intel")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_LLM_MODEL = os.getenv("GEMINI_LLM_MODEL", "gemini-3.5-flash-lite")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
EMBED_DIMENSIONS = int(os.getenv("EMBED_DIMENSIONS", "768"))

STORAGE_DIR = Path(os.getenv("STORAGE_DIR", str(PROJECT_ROOT / "storage")))
UPLOADS_DIR = STORAGE_DIR / "uploads"
CHROMA_DIR = STORAGE_DIR / "chroma_db"

# Security limits
MAX_FILE_SIZE_BYTES = int(os.getenv("MAX_FILE_SIZE_MB", "100")) * 1024 * 1024
MAX_XLSX_UNCOMPRESSED_BYTES = int(os.getenv("MAX_XLSX_UNCOMPRESSED_MB", "150")) * 1024 * 1024
MAX_IMAGE_PIXELS = int(os.getenv("MAX_IMAGE_PIXELS", "40000000"))  # 40MP cap prevents pixel bombs
ENABLE_DEFENDER_SCAN = os.getenv("ENABLE_DEFENDER_SCAN", "false").lower() == "true"

# Worker polling & batching settings
WORKER_POLL_INTERVAL_SEC = float(os.getenv("WORKER_POLL_INTERVAL_SEC", "1.0"))
PROGRESS_UPDATE_INTERVAL_SEC = float(os.getenv("PROGRESS_UPDATE_INTERVAL_SEC", "0.5"))
EMBED_BATCH_SIZE = int(os.getenv("EMBED_BATCH_SIZE", "50"))
# Free-tier demo guardrails (keeps burst RPM & daily RPD safely within limits)
MAX_LLM_PAGES_PER_DOC = int(os.getenv("MAX_LLM_PAGES_PER_DOC", "15"))
MAX_EMBED_RECORDS_PER_DOC = int(os.getenv("MAX_EMBED_RECORDS_PER_DOC", "15"))

# Math rounding tolerance for invoice total/subtotal validation ($0.02)
MATH_TOLERANCE = "0.02"

# TTL for fileHash extraction & embedding cache (7 days default)
EXTRACTION_CACHE_TTL_SEC = int(os.getenv("EXTRACTION_CACHE_TTL_SEC", "604800"))
