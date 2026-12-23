"""Visual, beginner-friendly demo of Gemini Embeddings + ChromaDB Semantic Search.

Defaults to just 10 coordinates (--dim 10) so you can literally see EVERY number,
watch how slot-by-slot multiplication computes Cosine Similarity & Cosine Distance,
and compare it directly with ChromaDB's output + a 2D cluster map (semantic_map.png).

Usage (Windows Command Prompt):
    python scripts\semantic_demo\visualize_semantic_search.py
    python scripts\semantic_demo\visualize_semantic_search.py --dim 20
    python scripts\semantic_demo\visualize_semantic_search.py --dim 10 --query "morning snacks and coffee"
    python scripts\semantic_demo\visualize_semantic_search.py --dim 768 --query "office computer equipment and internet"
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path
from typing import Any

# Windows DNS workaround: some networks fail on AF_UNSPEC (IPv4+IPv6) lookups
# for generativelanguage.googleapis.com with Errno 11003 while IPv4 (AF_INET) succeeds.
_ORIG_GETADDRINFO = socket.getaddrinfo


def _ipv4_fallback_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        return _ORIG_GETADDRINFO(host, port, family, type, proto, flags)
    except socket.gaierror:
        if family == 0:
            return _ORIG_GETADDRINFO(host, port, socket.AF_INET, type, proto, flags)
        raise


socket.getaddrinfo = _ipv4_fallback_getaddrinfo

import chromadb
from dotenv import load_dotenv
from google import genai
from google.genai import types
import matplotlib.pyplot as plt
import numpy as np

# ---------------------------------------------------------------------------
# 13 realistic invoices across 4 distinct categories
# ---------------------------------------------------------------------------
SAMPLE_INVOICES: list[dict[str, Any]] = [
    # --- Category 1: Cloud & IT ---
    {
        "id": "INV-1001",
        "category": "Cloud & IT",
        "supplier": "Northstar Cloud Systems",
        "total": "$1,620.00",
        "text": "Northstar Cloud Systems: Managed Kubernetes cluster hosting, PostgreSQL database storage 2TB, 24/7 DevOps support",
    },
    {
        "id": "INV-1002",
        "category": "Cloud & IT",
        "supplier": "FiberNet Telecom",
        "total": "$1,296.00",
        "text": "FiberNet Telecom: Dedicated 10Gbps fiber broadband connection and static IPv4 block for headquarters",
    },
    {
        "id": "INV-1003",
        "category": "Cloud & IT",
        "supplier": "Vertex Security Audits",
        "total": "$2,450.00",
        "text": "Vertex Security Audits: Annual penetration testing, firewall vulnerability scan, and SSL certificate management",
    },
    {
        "id": "INV-1004",
        "category": "Cloud & IT",
        "supplier": "Apex Cloud Backup",
        "total": "$480.00",
        "text": "Apex Cloud Backup: Automated encrypted offsite server snapshots and disaster recovery replication",
    },
    # --- Category 2: Office Hardware & Furniture ---
    {
        "id": "INV-2001",
        "category": "Office Gear",
        "supplier": "TechHub Electronics",
        "total": "$387.69",
        "text": "TechHub Electronics: USB-C multiport docking stations and wireless mechanical keyboards for engineering desks",
    },
    {
        "id": "INV-2002",
        "category": "Office Gear",
        "supplier": "Metro Office Furnishings",
        "total": "$1,458.00",
        "text": "Metro Office Furnishings: Ergonomic mesh swivel chairs and height-adjustable standing desk converters",
    },
    {
        "id": "INV-2003",
        "category": "Office Gear",
        "supplier": "Classic Ink & Toner",
        "total": "$442.80",
        "text": "Classic Ink & Toner: LaserJet multifunction printer toner cartridges and A4 copy paper reams",
    },
    # --- Category 3: Food & Catering ---
    {
        "id": "INV-3001",
        "category": "Food & Catering",
        "supplier": "Harbor Coffee & Catering",
        "total": "$326.16",
        "text": "Harbor Coffee & Catering: Executive breakfast pastry boxes and freshly brewed artisan espresso carafes",
    },
    {
        "id": "INV-3002",
        "category": "Food & Catering",
        "supplier": "Bistro Fresh Kitchen",
        "total": "$540.00",
        "text": "Bistro Fresh Kitchen: Team lunch buffet with wood-fired sourdough pizzas, Caesar salads, and sparkling water",
    },
    {
        "id": "INV-3003",
        "category": "Food & Catering",
        "supplier": "PantryDirect Grocers",
        "total": "$215.50",
        "text": "PantryDirect Grocers: Office breakroom organic tea bags, oat milk cartons, granola bars, and mixed nuts",
    },
    # --- Category 4: Shipping & Logistics ---
    {
        "id": "INV-4001",
        "category": "Shipping & Logistics",
        "supplier": "Vanguard Logistics Intl",
        "total": "GBP 2,880.00",
        "text": "Vanguard Logistics International: Sea container freight Felixstowe to Rotterdam, customs clearance, pallet handling",
    },
    {
        "id": "INV-4002",
        "category": "Shipping & Logistics",
        "supplier": "Rapid Courier Express",
        "total": "$220.00",
        "text": "Rapid Courier Express: Overnight express air parcel delivery and fuel surcharge for Zone A packages",
    },
    {
        "id": "INV-4003",
        "category": "Shipping & Logistics",
        "supplier": "Midwest Freight Partners",
        "total": "$1,120.00",
        "text": "Midwest Freight Partners: Cross-country refrigerated trucking haulage and warehouse loading dock fee",
    },
]

CATEGORY_COLORS = {
    "Cloud & IT": "#2563EB",           # Blue
    "Office Gear": "#16A34A",          # Green
    "Food & Catering": "#EA580C",      # Orange
    "Shipping & Logistics": "#9333EA", # Purple
}

EMBED_MODEL = "gemini-embedding-001"


def normalize_vector(vec: list[float]) -> list[float]:
    """Scale vector to length 1.0 (official Gemini recommendation for dims < 3072).

    Once vectors have length 1.0, Cosine Similarity is literally just multiplying
    each matching coordinate slot and adding them up!
    """
    arr = np.array(vec, dtype=np.float64)
    norm = np.linalg.norm(arr)
    if norm == 0:
        return [0.0] * len(vec)
    return (arr / norm).tolist()


def fmt_vec(vec: list[float], max_show: int = 20) -> str:
    if len(vec) <= max_show:
        nums = ", ".join(f"{v:+.3f}" for v in vec)
        return f"[{nums}]"
    nums = ", ".join(f"{v:+.3f}" for v in vec[:8])
    return f"[{nums}, ... ({len(vec)} numbers total)]"


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def project_to_2d(vectors: np.ndarray) -> np.ndarray:
    """Project (N, D) vectors down to (N, 2) using PCA (SVD) for human visualization."""
    mean = vectors.mean(axis=0, keepdims=True)
    centered = vectors - mean
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    return centered @ vt[:2].T


def get_gemini_embeddings(
    client: genai.Client,
    texts: list[str],
    task_type: str,
    dim: int,
) -> list[list[float]]:
    response = client.models.embed_content(
        model=EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=dim,
        ),
    )
    return [normalize_vector(list(emb.values)) for emb in response.embeddings]


def print_slot_by_slot_math(
    query_vec: list[float],
    best_inv: dict[str, Any],
    best_vec: list[float],
    worst_inv: dict[str, Any],
    worst_vec: list[float],
) -> None:
    """Print every single coordinate multiplication so you can see HOW similarity is computed."""
    dim = len(query_vec)
    show_slots = min(dim, 20)

    print(f"Slot-by-Slot Comparison (first {show_slots} of {dim} coordinates):")
    print("  Notice how matching signs (+ with +, or - with -) ADD positive score,")
    print("  while opposite signs (+ with -) SUBTRACT score!\n")

    header = (
        f"{'Slot':<7} {'Query':>8} | "
        f"{'Best (' + best_inv['id'] + ')':>16} {'Q * Best':>10} | "
        f"{'Worst (' + worst_inv['id'] + ')':>17} {'Q * Worst':>10}"
    )
    print(header)
    print("-" * len(header))

    for i in range(show_slots):
        q = query_vec[i]
        b = best_vec[i]
        w = worst_vec[i]
        qb = q * b
        qw = q * w
        print(
            f"Dim #{i+1:<2} {q:>+8.3f} | "
            f"{b:>+16.3f} {qb:>+10.4f} | "
            f"{w:>+17.3f} {qw:>+10.4f}"
        )

    if dim > show_slots:
        print(f"  ... ({dim - show_slots} more dimensions omitted for screen space) ...")

    best_sim = float(np.dot(query_vec, best_vec))
    worst_sim = float(np.dot(query_vec, worst_vec))
    print("-" * len(header))
    print(f"{'SUM (= Cosine Similarity)':<28} {best_sim:>+16.4f} | {'':>17} {worst_sim:>+10.4f}")
    print(f"{'1 - SUM (= Cosine Distance)':<28} {1.0 - best_sim:>16.4f} | {'':>17} {1.0 - worst_sim:>10.4f}")
    print(f"\n  -> Best Match : {best_inv['id']} ({best_inv['supplier']}) -> Sim = {best_sim*100:.1f}%, Distance = {1-best_sim:.4f}")
    print(f"  -> Worst Match: {worst_inv['id']} ({worst_inv['supplier']}) -> Sim = {worst_sim*100:.1f}%, Distance = {1-worst_sim:.4f}")


def save_2d_map(
    invoice_vectors: list[list[float]],
    query_vector: list[float],
    query_text: str,
    top_ids: list[str],
    similarities: dict[str, float],
    dim: int,
    output_path: Path,
) -> None:
    all_vecs = np.array(invoice_vectors + [query_vector], dtype=np.float64)
    coords_2d = project_to_2d(all_vecs)
    inv_coords = coords_2d[:-1]
    query_coord = coords_2d[-1]

    fig, ax = plt.subplots(figsize=(12, 8), dpi=140)
    ax.set_facecolor("#F8FAFC")
    ax.grid(True, linestyle="--", alpha=0.35, color="#94A3B8")

    plotted_cats: set[str] = set()
    for idx, inv in enumerate(SAMPLE_INVOICES):
        x, y = inv_coords[idx]
        cat = inv["category"]
        color = CATEGORY_COLORS[cat]
        label = cat if cat not in plotted_cats else None
        plotted_cats.add(cat)

        is_top = inv["id"] in top_ids
        ax.scatter(
            x,
            y,
            s=170 if is_top else 110,
            c=color,
            edgecolors="#0F172A" if is_top else "white",
            linewidths=2.0 if is_top else 1.2,
            label=label,
            zorder=4,
        )
        sim_pct = similarities[inv["id"]] * 100
        tag = f"{inv['id']} ({inv['supplier'].split()[0]})\n[{sim_pct:.1f}%]"
        ax.annotate(
            tag,
            (x, y),
            textcoords="offset points",
            xytext=(8, 6),
            fontsize=8.5,
            fontweight="bold" if is_top else "normal",
            color="#0F172A",
            zorder=5,
        )

    qx, qy = query_coord
    ax.scatter(
        qx,
        qy,
        s=360,
        marker="*",
        c="#DC2626",
        edgecolors="#7F1D1D",
        linewidths=1.5,
        label=f'Search Query: "{query_text}"',
        zorder=6,
    )
    ax.annotate(
        f'QUERY:\n"{query_text}"',
        (qx, qy),
        textcoords="offset points",
        xytext=(12, -22),
        fontsize=9.5,
        fontweight="bold",
        color="#B91C1C",
        bbox=dict(boxstyle="round,pad=0.3", fc="#FEE2E2", ec="#DC2626", alpha=0.92),
        zorder=7,
    )

    for rank, inv_id in enumerate(top_ids[:3], start=1):
        idx = next(i for i, item in enumerate(SAMPLE_INVOICES) if item["id"] == inv_id)
        ix, iy = inv_coords[idx]
        ax.plot([qx, ix], [qy, iy], linestyle="--", linewidth=1.8, color="#DC2626", alpha=0.65, zorder=3)
        mid_x, mid_y = (qx + ix) / 2, (qy + iy) / 2
        ax.text(
            mid_x,
            mid_y,
            f"#{rank} ({similarities[inv_id] * 100:.1f}%)",
            fontsize=8,
            color="#991B1B",
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8),
            zorder=6,
        )

    ax.set_title(
        f"Semantic Search Visualized: Gemini {dim}D Embeddings Projected to 2D\n"
        f"(Similar meanings sit close together; ChromaDB ranks by exact {dim}D cosine distance)",
        fontsize=12,
        fontweight="bold",
        pad=14,
    )
    ax.set_xlabel("Meaning Axis 1 (PCA Component 1)")
    ax.set_ylabel("Meaning Axis 2 (PCA Component 2)")
    ax.legend(loc="best", frameon=True, facecolor="white", edgecolor="#CBD5E1")

    plt.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Visualize Gemini Embeddings + ChromaDB Semantic Search.")
    parser.add_argument(
        "--dim",
        type=int,
        default=10,
        help="Number of coordinates per vector (default: 10 so you can read every number; try 20 or 768).",
    )
    parser.add_argument(
        "--query",
        type=str,
        default="office computer equipment and internet",
        help='Natural language search query (default: "office computer equipment and internet")',
    )
    args = parser.parse_args()

    if args.dim < 2 or args.dim > 3072:
        print("ERROR: --dim must be between 2 and 3072.")
        sys.exit(1)

    project_root = Path(__file__).resolve().parents[2]
    load_dotenv(project_root / ".env")
    load_dotenv()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        print("ERROR: GEMINI_API_KEY is not set!")
        print("\nIn Windows Command Prompt (cmd), run:")
        print("    set GEMINI_API_KEY=your_actual_key_here")
        print("    python scripts\\semantic_demo\\visualize_semantic_search.py")
        print("\nOr create a .env file in the project root with:")
        print("    GEMINI_API_KEY=your_actual_key_here")
        sys.exit(1)

    client = genai.Client(api_key=api_key)
    chroma_dir = project_root / "scripts" / "semantic_demo" / "chroma_demo_db"
    map_path = project_root / "scripts" / "semantic_demo" / "semantic_map.png"

    print("=" * 84)
    print(f"STEP 1: INDEXING -- Asking Gemini for {args.dim} Coordinates for Each Invoice")
    print("=" * 84)
    invoice_texts = [inv["text"] for inv in SAMPLE_INVOICES]
    invoice_vectors = get_gemini_embeddings(
        client,
        invoice_texts,
        task_type="RETRIEVAL_DOCUMENT",
        dim=args.dim,
    )

    print(f"Model: {EMBED_MODEL} | Coordinates per invoice: {args.dim}\n")
    print("Look at ALL coordinates for 3 different invoices:")
    for sample_idx in (0, 4, 7):
        inv = SAMPLE_INVOICES[sample_idx]
        print(f"  {inv['id']} ({inv['category']} - {inv['supplier']}):")
        print(f"    {fmt_vec(invoice_vectors[sample_idx])}")

    # Store inside local ChromaDB (separate collection per dim so switching --dim never errors)
    chroma_client = chromadb.PersistentClient(path=str(chroma_dir))
    collection = chroma_client.get_or_create_collection(
        name=f"invoices_demo_dim_{args.dim}",
        metadata={"hnsw:space": "cosine"},
    )
    collection.upsert(
        ids=[inv["id"] for inv in SAMPLE_INVOICES],
        embeddings=invoice_vectors,
        documents=invoice_texts,
        metadatas=[
            {"category": inv["category"], "supplier": inv["supplier"], "total": inv["total"]}
            for inv in SAMPLE_INVOICES
        ],
    )
    print(f"\nSaved all {len(SAMPLE_INVOICES)} vectors into ChromaDB folder: {chroma_dir}")

    print("\n" + "=" * 84)
    print(f"STEP 2: SEARCH QUERY -- Asking Gemini for the {args.dim} Coordinates of Your Search")
    print("=" * 84)
    print(f'Your search query: "{args.query}"')
    query_vector = get_gemini_embeddings(
        client,
        [args.query],
        task_type="RETRIEVAL_QUERY",
        dim=args.dim,
    )[0]
    print(f"  Query coordinates: {fmt_vec(query_vector)}")

    print("\n" + "=" * 84)
    print("STEP 3: HOW THE COMPARISON ACTUALLY EXECUTES (Cosine Similarity & Distance)")
    print("=" * 84)

    # Normal keyword check
    query_words = [w.lower() for w in args.query.split() if len(w) > 3]
    keyword_hits = [
        inv["id"]
        for inv in SAMPLE_INVOICES
        if all(w in inv["text"].lower() for w in query_words)
    ]
    print(f"Normal Keyword Search (requiring words {query_words}):")
    print(f"  -> Found {len(keyword_hits)} match(es): {keyword_hits}\n")

    # Compute similarity against all 13 invoices
    q_np = np.array(query_vector, dtype=np.float64)
    scored: list[tuple[float, float, dict[str, Any], list[float]]] = []
    similarities: dict[str, float] = {}
    for inv, vec in zip(SAMPLE_INVOICES, invoice_vectors):
        sim = cosine_similarity(q_np, np.array(vec, dtype=np.float64))
        dist = 1.0 - sim
        similarities[inv["id"]] = sim
        scored.append((sim, dist, inv, vec))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Print slot-by-slot multiplication table comparing Query vs Best Match vs Worst Match!
    best_inv, best_vec = scored[0][2], scored[0][3]
    worst_inv, worst_vec = scored[-1][2], scored[-1][3]
    print_slot_by_slot_math(query_vector, best_inv, best_vec, worst_inv, worst_vec)

    print("\nFull Ranking Across All 13 Invoices:")
    print(f"{'Rank':<5} {'ID':<10} {'Category':<21} {'Sim %':<8} {'Dist':<8} {'Bar':<14} Supplier")
    print("-" * 92)
    for rank, (sim, dist, inv, _) in enumerate(scored, start=1):
        bar_len = max(0, min(12, int(round(max(0.0, sim) * 12))))
        bar = "#" * bar_len + "." * (12 - bar_len)
        print(
            f"#{rank:<4} {inv['id']:<10} {inv['category']:<21} "
            f"{sim * 100:>5.1f}%   {dist:>6.4f}   [{bar}] {inv['supplier']}"
        )

    # Query ChromaDB to verify it gives the EXACT same distances and top-5 ranking
    chroma_res = collection.query(
        query_embeddings=[query_vector],
        n_results=5,
        include=["documents", "metadatas", "distances"],
    )
    top_ids = chroma_res["ids"][0]
    top_dists = chroma_res["distances"][0]
    top_metas = chroma_res["metadatas"][0]

    print("\n" + "=" * 84)
    print("STEP 4: FINAL TOP 5 RESULTS RETURNED BY CHROMADB (Matches Our Math Above!)")
    print("=" * 84)
    for rank, (inv_id, dist, meta) in enumerate(zip(top_ids, top_dists, top_metas), start=1):
        sim_pct = (1.0 - dist) * 100
        print(
            f"  {rank}. {inv_id} | {meta['supplier']} ({meta['total']}) | "
            f"Category: {meta['category']} | Match: {sim_pct:.1f}% (Chroma dist={dist:.4f})"
        )

    save_2d_map(invoice_vectors, query_vector, args.query, top_ids, similarities, args.dim, map_path)
    print("\n" + "=" * 84)
    print(f"2D VISUAL MAP SAVED TO: {map_path}")
    print("=" * 84)


if __name__ == "__main__":
    main()
