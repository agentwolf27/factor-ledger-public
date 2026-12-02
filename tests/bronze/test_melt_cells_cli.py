"""scripts/melt_cells.py: manifest in, cells CSVs out, and nothing quietly skipped."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import pytest

from scripts import melt_cells
from src.bronze.melt import MeltError
from tests.bronze import synthetic

FIELDS = ["path", "publisher", "release", "url", "licence", "retrieved", "sha256", "bytes",
          "derived_from"]


def write_manifest(path: Path, rows: list[dict]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({f: row.get(f, "") for f in FIELDS})
    return path


def source_row(root: Path, relative: str) -> dict:
    data = (root / relative).read_bytes()
    return {"path": relative, "publisher": "DESNZ", "release": "2025010",
            "url": "https://assets.publishing.service.gov.uk/x.xlsx", "licence": "OGL-UK-3.0",
            "retrieved": "2026-09-15", "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": str(len(data))}


@pytest.fixture()
def root(tmp_path) -> Path:
    (tmp_path / "data/raw").mkdir(parents=True)
    synthetic.build(tmp_path / "data/raw/synthetic.xlsx")
    return tmp_path


def test_writes_a_csv_and_the_manifest_row_it_needs(root):
    manifest = write_manifest(root / "manifest.csv",
                              [source_row(root, "data/raw/synthetic.xlsx")])
    needed = melt_cells.melt_manifest(root, manifest, root / "data/cells")
    out = root / "data/cells/synthetic.cells.csv"
    assert out.is_file()
    [row] = needed
    assert row["path"] == "data/cells/synthetic.cells.csv"
    assert row["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert row["bytes"] == str(out.stat().st_size)
    assert row["derived_from"] == source_row(root, "data/raw/synthetic.xlsx")["sha256"]
    assert row["url"] == "" and row["licence"] == "OGL-UK-3.0" and not row["_recorded"]


def test_a_recorded_csv_must_be_reproduced_byte_for_byte(root):
    source = source_row(root, "data/raw/synthetic.xlsx")
    manifest = write_manifest(root / "manifest.csv", [source])
    [first] = melt_cells.melt_manifest(root, manifest, root / "data/cells")

    recorded = {k: v for k, v in first.items() if not k.startswith("_")}
    write_manifest(manifest, [source, recorded])
    [again] = melt_cells.melt_manifest(root, manifest, root / "data/cells")
    assert again["_recorded"] and again["sha256"] == first["sha256"]

    write_manifest(manifest, [source, {**recorded, "sha256": "f" * 64}])
    with pytest.raises(MeltError) as caught:
        melt_cells.melt_manifest(root, manifest, root / "data/cells")
    assert "not reproducing" in str(caught.value)


def test_a_missing_workbook_fails_instead_of_being_skipped(root):
    present = source_row(root, "data/raw/synthetic.xlsx")
    absent = {**present, "path": "data/raw/absent.xlsx", "sha256": "a" * 64}
    manifest = write_manifest(root / "manifest.csv", [present, absent])
    with pytest.raises(MeltError) as caught:
        melt_cells.melt_manifest(root, manifest, root / "data/cells")
    assert "absent.xlsx" in str(caught.value)


def test_a_changed_workbook_fails(root):
    row = {**source_row(root, "data/raw/synthetic.xlsx"), "sha256": "b" * 64}
    manifest = write_manifest(root / "manifest.csv", [row])
    with pytest.raises(MeltError):
        melt_cells.melt_manifest(root, manifest, root / "data/cells")


def test_a_derived_row_naming_no_source_fails(root):
    source = source_row(root, "data/raw/synthetic.xlsx")
    orphan = {**source, "path": "data/cells/orphan.cells.csv", "url": "",
              "derived_from": "c" * 64}
    manifest = write_manifest(root / "manifest.csv", [source, orphan])
    with pytest.raises(MeltError):
        melt_cells.melt_manifest(root, manifest, root / "data/cells")


def test_the_command_exits_non_zero_on_failure(root, capsys):
    row = {**source_row(root, "data/raw/synthetic.xlsx"), "path": "data/raw/absent.xlsx"}
    manifest = write_manifest(root / "manifest.csv", [row])
    assert melt_cells.main(["--manifest", str(manifest), "--out-dir", str(root / "out")]) == 1
    assert "FAILED melt" in capsys.readouterr().out
