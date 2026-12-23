"""Gemini 768D L2-Normalized Embeddings + Dual Storage (Local ChromaDB + MongoDB).

Why dual storage?
  1. Local ChromaDB (`storage/chroma_db`) provides a dedicated vector database
     for Python tests, evaluation, and scalable HNSW cosine lookup.
  2. Storing the same L2-normalized 768D vectors inside MongoDB's `embeddings`
     collection lets Next.js execute semantic search directly (calling Gemini
     Embedding API + dot product in Node.js) with ZERO separate Python HTTP server!
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import chromadb
from google import genai
from google.genai import types
import numpy as np

from worker.config import (
    CHROMA_DIR,
    EMBED_BATCH_SIZE,
    EMBED_DIMENSIONS,
    GEMINI_API_KEY,
    GEMINI_EMBED_MODEL,
    MAX_EMBED_RECORDS_PER_DOC,
)

_GENAI_CLIENT: genai.Client | None = None
_CHROMA_COLLECTION = None


def _get_genai_client() -> genai.Client | None:
    global _GENAI_CLIENT
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your_gemini_api_key_here":
        return None
    if _GENAI_CLIENT is None:
        _GENAI_CLIENT = genai.Client(api_key=GEMINI_API_KEY)
    return _GENAI_CLIENT


def _get_chroma_collection():
    global _CHROMA_COLLECTION
    if _CHROMA_COLLECTION is None:
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        _CHROMA_COLLECTION = client.get_or_create_collection(
            name=f"invoices_v1_dim{EMBED_DIMENSIONS}",
            metadata={"hnsw:space": "cosine"},
        )
    return _CHROMA_COLLECTION


def l2_normalize(vec: list[float]) -> list[float]:
    """Scale vector to L2 unit length (1.0) so dot product == exact Cosine Similarity."""
    arr = np.array(vec, dtype=np.float64)
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        return [0.0] * len(vec)
    return (arr / norm).tolist()


def build_invoice_summary_text(inv: dict[str, Any]) -> str:
    """Create a rich, searchable natural-language summary string for an invoice."""
    items_desc = ", ".join(
        str(it.get("description"))
        for it in (inv.get("lineItems") or [])
        if it.get("description")
    )
    parts = [
        f"Supplier: {inv.get('supplierName') or 'Unknown'}",
        f"Customer: {inv.get('customerName') or 'Unknown'}",
        f"Invoice: {inv.get('invoiceNumber') or 'Missing'}",
        f"Date: {inv.get('invoiceDate') or 'Unknown'}",
        f"Total: {inv.get('currency') or 'USD'} {inv.get('total')}",
    ]
    if items_desc:
        parts.append(f"Items: {items_desc}")
    if inv.get("needsReview"):
        err_codes = ", ".join(e.get("code", "") for e in (inv.get("validationErrors") or []))
        parts.append(f"Flagged issues: {err_codes}")
    return " | ".join(parts)


def embed_texts(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    """Batch-embed texts via Gemini Embedding API and L2-normalize each vector."""
    client = _get_genai_client()
    if client is None or not texts:
        return []

    all_vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        chunk = texts[start : start + EMBED_BATCH_SIZE]
        resp = client.models.embed_content(
            model=GEMINI_EMBED_MODEL,
            contents=chunk,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=EMBED_DIMENSIONS,
            ),
        )
        for emb in resp.embeddings:
            all_vectors.append(l2_normalize(list(emb.values)))
    return all_vectors


def index_invoices_embeddings(
    invoices: list[dict[str, Any]],
    mongo_embeddings_col=None,
    cached_vectors: list[list[float]] | None = None,
) -> dict[str, Any]:
    """Generate Gemini 768D vectors for invoices and save into ChromaDB + MongoDB."""
    if not invoices:
        return {"indexed": 0, "skipped": 0, "warning": None, "vectors": []}

    # For massive 1,000-page bundles, prioritize ALL flagged invoices + sample up to cap
    # so indexing stays fast and doesn't burn free-tier embedding quotas.
    if len(invoices) > MAX_EMBED_RECORDS_PER_DOC:
        flagged = [inv for inv in invoices if inv.get("needsReview")]
        clean = [inv for inv in invoices if not inv.get("needsReview")]
        remaining_slots = max(0, MAX_EMBED_RECORDS_PER_DOC - len(flagged))
        selected = flagged + clean[:remaining_slots]
        skipped = len(invoices) - len(selected)
    else:
        selected = invoices
        skipped = 0

    summaries = [build_invoice_summary_text(inv) for inv in selected]
    if cached_vectors and len(cached_vectors) == len(selected):
        vectors = cached_vectors
    else:
        if _get_genai_client() is None:
            return {
                "indexed": 0,
                "skipped": len(invoices),
                "warning": "GEMINI_API_KEY not configured; skipped embeddings.",
                "vectors": [],
            }
        try:
            vectors = embed_texts(summaries, task_type="RETRIEVAL_DOCUMENT")
        except Exception as exc:
            return {
                "indexed": 0,
                "skipped": len(invoices),
                "warning": f"Embedding API error (non-fatal): {exc}",
                "vectors": [],
            }

    if len(vectors) != len(selected):
        return {"indexed": 0, "skipped": len(invoices), "warning": "Embedding count mismatch.", "vectors": []}

    # 1. Save to local ChromaDB vector store
    try:
        col = _get_chroma_collection()
        col.upsert(
            ids=[str(inv["_id"]) for inv in selected],
            embeddings=vectors,
            documents=summaries,
            metadatas=[
                {
                    "documentId": str(inv.get("documentId", "")),
                    "invoiceNumber": str(inv.get("invoiceNumber") or ""),
                    "supplierName": str(inv.get("supplierName") or ""),
                    "needsReview": bool(inv.get("needsReview", False)),
                }
                for inv in selected
            ],
        )
    except Exception as exc:
        return {"indexed": 0, "skipped": len(invoices), "warning": f"ChromaDB write warning: {exc}"}

    # 2. Mirror normalized 768D vectors to MongoDB `embeddings` collection for zero-server Next.js search
    if mongo_embeddings_col is not None:
        now = datetime.now(timezone.utc)
        for inv, summary, vec in zip(selected, summaries, vectors):
            mongo_embeddings_col.update_one(
                {"invoiceId": str(inv["_id"])},
                {
                    "$set": {
                        "invoiceId": str(inv["_id"]),
                        "documentId": str(inv.get("documentId", "")),
                        "fileName": inv.get("fileName", ""),
                        "summary": summary,
                        "vector": vec,
                        "dimensions": len(vec),
                        "updatedAt": now,
                    }
                },
                upsert=True,
            )

    notice = (
        f"Free-Tier API Notice: Indexed {len(selected)} of {len(invoices)} records for semantic search "
        f"under the free-tier Gemini embedding limit. Upgrade your Gemini API plan and increase "
        f"MAX_EMBED_RECORDS_PER_DOC in .env to index all records."
        if skipped > 0
        else None
    )
    return {"indexed": len(selected), "skipped": skipped, "warning": notice, "vectors": vectors}


def semantic_search_chroma(query: str, top_k: int = 10) -> list[dict[str, Any]]:
    """Run semantic search directly against ChromaDB (used in Python tests & evaluation)."""
    q_vecs = embed_texts([query], task_type="RETRIEVAL_QUERY")
    if not q_vecs:
        return []
    col = _get_chroma_collection()
    if col.count() == 0:
        return []
    res = col.query(
        query_embeddings=[q_vecs[0]],
        n_results=min(top_k, col.count()),
        include=["documents", "metadatas", "distances"],
    )
    hits: list[dict[str, Any]] = []
    for inv_id, doc_txt, meta, dist in zip(
        res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
    ):
        hits.append(
            {
                "invoiceId": inv_id,
                "summary": doc_txt,
                "metadata": meta,
                "distance": round(float(dist), 4),
                "similarity": round(float(1.0 - dist), 4),
            }
        )
    return hits
