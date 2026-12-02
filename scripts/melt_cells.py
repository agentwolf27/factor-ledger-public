#!/usr/bin/env python3
"""Melt each source workbook in the manifest into a cells CSV for bronze. Runs locally.

    python scripts/melt_cells.py
    python scripts/melt_cells.py --manifest data/manifest.csv --out-dir data/cells

For every source row (an `.xlsx` with an empty `derived_from`) this checks the local file's sha256
against the manifest, melts every non-empty cell of every sheet, writes
`<out-dir>/<workbook stem>.cells.csv`, and prints the counts and the manifest row the CSV needs
before it may be uploaded (PLAN.md: a cells CSV is a manifest row naming its source's sha256).

When the manifest already has a row derived from a workbook, the regenerated CSV must hash to that
row's sha256 — the melt is reproducible, or this fails. A missing workbook, a hash mismatch, a cell
with no faithful bronze form or a derived row naming no source all exit non-zero. Nothing is skipped.

The output directory is git-ignored: cells CSVs are generated source data and are not committed.
This script reads the manifest itself rather than through `src.checks`, so the pipeline side never
imports the checker.
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import io
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bronze.melt import MeltError, melt_file, to_csv_bytes   # noqa: E402

CELLS_SUFFIX = ".cells.csv"


def read_manifest(path: Path) -> list[dict]:
    if not path.is_file():
        raise MeltError(f"manifest {path} does not exist")
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise MeltError(f"manifest {path} has no rows")
    for row in rows:
        row["derived_from"] = (row.get("derived_from") or "").strip()
    return rows


def manifest_line(fields: list[str], row: dict) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="").writerow([row.get(f, "") for f in fields])
    return buffer.getvalue()


def melt_manifest(root: Path, manifest: Path, out_dir: Path) -> list[dict]:
    """Melt every source row. Return the manifest rows the written CSVs need."""
    rows = read_manifest(manifest)
    sources = [r for r in rows if not r["derived_from"]]
    derived = [r for r in rows if r["derived_from"]]
    source_hashes = {r["sha256"] for r in sources}
    for row in derived:
        if row["derived_from"] not in source_hashes:
            raise MeltError(
                f"{row['path']}: derived_from {row['derived_from'][:12]}… names no source row"
            )
    for row in sources:
        if not row["path"].endswith(".xlsx"):
            raise MeltError(f"{row['path']}: a source row that is not an .xlsx workbook")

    out_dir.mkdir(parents=True, exist_ok=True)
    needed = []
    for row in sources:
        workbook = root / row["path"]
        cells = melt_file(workbook, row["sha256"])
        data = to_csv_bytes(cells)
        out = out_dir / (workbook.stem + CELLS_SUFFIX)
        out.write_bytes(data)
        sha256 = hashlib.sha256(data).hexdigest()

        per_sheet = Counter(c.sheet for c in cells)
        per_type = Counter(c.value_type for c in cells)
        print(f"{workbook.name} (sha256 {row['sha256'][:12]}…)")
        for sheet, count in per_sheet.items():
            print(f"  {sheet}: {count} cells")
        print(f"  total {len(cells)} cells; by type " +
              ", ".join(f"{t} {n}" for t, n in sorted(per_type.items())))
        print(f"  wrote {out.relative_to(root) if out.is_relative_to(root) else out} "
              f"({len(data)} bytes, sha256 {sha256})")

        existing = [d for d in derived if d["derived_from"] == row["sha256"]]
        if len(existing) > 1:
            raise MeltError(f"{workbook.name}: {len(existing)} manifest rows derive from it")
        if existing and existing[0]["sha256"] != sha256:
            raise MeltError(
                f"{existing[0]['path']}: the manifest records sha256 "
                f"{existing[0]['sha256'][:12]}… but the melt now writes {sha256[:12]}…; "
                f"the melt is not reproducing the uploaded CSV"
            )
        relative = out.relative_to(root).as_posix() if out.is_relative_to(root) else str(out)
        needed.append({
            "path": relative, "publisher": row["publisher"], "release": row["release"],
            "url": "", "licence": row["licence"], "retrieved": _dt.date.today().isoformat(),
            "sha256": sha256, "bytes": str(len(data)), "derived_from": row["sha256"],
            "_recorded": bool(existing),
        })
    return needed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=Path, default=ROOT / "data" / "manifest.csv")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "data" / "cells")
    args = parser.parse_args(argv)
    try:
        needed = melt_manifest(ROOT, args.manifest, args.out_dir)
    except (MeltError, OSError) as failure:
        print(f"\nFAILED melt: {failure}")
        return 1
    with open(args.manifest, newline="", encoding="utf-8") as fh:
        fields = next(csv.reader(fh))
    missing = [n for n in needed if not n["_recorded"]]
    if missing:
        print("\nManifest rows these CSVs need before upload (one at a time, then "
              "`python scripts/verify.py sources`):")
        for row in missing:
            print("  " + manifest_line(fields, row))
    else:
        print("\nEvery CSV matches the sha256 its manifest row records.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
