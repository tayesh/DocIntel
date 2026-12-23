"""Master generator script — creates all visual sample files and ground-truth labels.

Usage:
    python scripts/data_gen/generate_all.py
    python scripts/data_gen/generate_all.py --bundle-pages 100
    python scripts/data_gen/generate_all.py --bundle-pages 1000
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from generate_corrupted import generate_all_corrupted
from generate_images_and_scans import generate_all_images_and_scans
from generate_pdfs import generate_all_pdfs
from generate_spreadsheets import generate_all_spreadsheets


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate sample input files (PDF, images, Excel, CSV, corrupted) into data/."
    )
    parser.add_argument(
        "--bundle-pages",
        "--scale",
        dest="bundle_pages",
        type=int,
        default=10,
        help=(
            "Number of pages in 05_multipage_bundle.pdf AND row scale for Excel (.xlsx/.xls) "
            "and CSV files (default: 10; try 100 or 1000 for stress testing)."
        ),
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[2]
    data_dir = project_root / "data"
    gt_dir = data_dir / "ground_truth"
    gt_dir.mkdir(parents=True, exist_ok=True)

    labels: dict[str, Any] = {}

    print(f"1/4 Generating digital PDFs (bundle = {args.bundle_pages} pages)...")
    pdf_labels, bundle_records = generate_all_pdfs(data_dir / "pdfs", bundle_pages=args.bundle_pages)
    for fname, meta in pdf_labels.items():
        labels[f"pdfs/{fname}"] = meta

    print("2/4 Generating scanned PDF & images (PNG, noisy JPG, multi-page TIFF)...")
    img_labels = generate_all_images_and_scans(data_dir / "pdfs", data_dir / "images")
    labels.update(img_labels)

    print(f"3/4 Generating spreadsheets (.xlsx, .xls, .csv — scaled to {args.bundle_pages} rows)...")
    sheet_labels = generate_all_spreadsheets(
        data_dir / "spreadsheets",
        bundle_records=bundle_records,
        target_rows=args.bundle_pages,
    )
    labels.update(sheet_labels)

    print("4/4 Generating corrupted / invalid files...")
    bad_labels = generate_all_corrupted(data_dir / "corrupted")
    labels.update(bad_labels)

    labels_path = gt_dir / "labels.json"
    labels_path.write_text(json.dumps(labels, indent=2), encoding="utf-8")

    print("\n" + "=" * 78)
    print(f"Done! Generated {len(labels)} sample files inside: {data_dir}")
    print(f"Ground-truth labels written to: {labels_path}")
    print("=" * 78)
    for rel_path, meta in labels.items():
        print(f"  - data/{rel_path:<42} | {meta['purpose']}")


if __name__ == "__main__":
    main()
