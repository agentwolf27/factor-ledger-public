#!/usr/bin/env python3
"""Check what is true, and say what was compared.

    python scripts/verify.py sources
    python scripts/verify.py first-table
    python scripts/verify.py cells-csv
    python scripts/verify.py bronze-counts

Rules PLAN.md fixes here: every subcommand compares through `compare_keyed` against the oracle,
which reads the spreadsheets itself; a missing file, a missing credential, zero rows or any
exception exits non-zero; nothing is skipped; and the numbers on both sides are printed even when
a check passes.
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.checks.compare import Mismatch, compare_keyed          # noqa: E402
from src.checks.oracle import Workbook, load_manifest, sha256_of  # noqa: E402

PROFILE = "factor-ledger"
FIRST_TABLE = "workspace.factor_ledger.first_table"
BRONZE_TABLE = "workspace.factor_ledger.bronze_cells"     # D4
CELLS_SUFFIX = ".cells.csv"                              # D3
DECIMAL = re.compile(r"-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
VALUE_HEADER_PREFIX = "GHG Conversion Factor"   # matched ignoring case, spaces and underscores
EXCLUDED_FROM_KNOWN_BAD = {"job-ui"}     # captures evidence, compares nothing


class CheckFailed(Exception):
    """Anything that makes the outcome untrue."""


# ---------------------------------------------------------------- the workspace, read by CLI
def databricks(*args: str, parse_json: bool = True):
    result = subprocess.run(
        ["databricks", *args, "-p", PROFILE, *(["-o", "json"] if parse_json else [])],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise CheckFailed(f"databricks {' '.join(args)} failed: {result.stderr.strip()[:400]}")
    return json.loads(result.stdout or "null") if parse_json else result.stdout


def uri(volume: str, relative: str = "") -> str:
    """The CLI addresses a volume with a scheme; DECISIONS.md names the path without one."""
    base = "dbfs:" + volume.rstrip("/")
    return f"{base}/{relative}" if relative else base


def volume_files(volume: str) -> dict:
    """Every file under the volume, keyed by path relative to it.

    The walk tracks its own relative prefix rather than parsing the CLI's `path` field, so a
    change in how paths are printed cannot quietly turn a subfolder into an ignored one.
    """
    found, pending = {}, [""]
    while pending:
        prefix = pending.pop()
        for entry in databricks("fs", "ls", uri(volume, prefix)) or []:
            name = str(entry.get("name") or "").rstrip("/").split("/")[-1]
            if not name:
                raise CheckFailed(f"a listing entry under {prefix or '/'} has no name: {entry!r}")
            relative = f"{prefix}/{name}".lstrip("/")
            if entry.get("is_directory"):
                pending.append(relative)
            else:
                found[relative] = entry.get("size")
    return found


def volume_sha256(volume: str, relative: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / Path(relative).name
        databricks("fs", "cp", uri(volume, relative), str(local), parse_json=False)
        if not local.exists():
            raise CheckFailed(f"could not download {relative} from the volume")
        return sha256_of(local)


def sql(statement: str) -> list[dict]:
    warehouses = databricks("warehouses", "list") or []
    if not warehouses:
        raise CheckFailed("no SQL warehouse in this workspace")
    warehouse = next((w for w in warehouses if w.get("state") == "RUNNING"), warehouses[0])
    payload = json.dumps(
        {"warehouse_id": warehouse["id"], "statement": statement, "wait_timeout": "50s"}
    )
    response = databricks("api", "post", "/api/2.0/sql/statements", "--json", payload)
    status = (response.get("status") or {}).get("state")
    if status != "SUCCEEDED":
        raise CheckFailed(f"statement did not succeed ({status}): {statement[:120]}")
    manifest = response["manifest"]
    if manifest.get("truncated"):
        raise CheckFailed(f"the result was truncated by the warehouse: {statement[:120]}")
    columns = [c["name"] for c in manifest["schema"]["columns"]]
    result = response.get("result") or {}
    rows = list(result.get("data_array") or [])
    # A large result arrives in chunks; reading only the first would look like missing rows.
    while result.get("next_chunk_index") is not None:
        result = databricks(
            "api", "get",
            f"/api/2.0/sql/statements/{response['statement_id']}/result/chunks/"
            f"{result['next_chunk_index']}",
        ) or {}
        rows.extend(result.get("data_array") or [])
    expected_rows = manifest.get("total_row_count")
    if expected_rows is not None and int(expected_rows) != len(rows):
        raise CheckFailed(
            f"read {len(rows)} rows but the warehouse reported {expected_rows}: {statement[:120]}"
        )
    return [dict(zip(columns, row)) for row in rows]


# ---------------------------------------------------------------- what DECISIONS.md decided
def decided_paths() -> tuple[str, str]:
    text = (ROOT / "DECISIONS.md").read_text(encoding="utf-8")
    volume = re.search(r"/Volumes/[A-Za-z0-9_./-]+", text)
    manifest = re.search(r"`(data/[A-Za-z0-9_./-]+\.csv)`", text)
    if not volume or not manifest:
        raise CheckFailed("DECISIONS.md does not name both the volume path and the manifest")
    return volume.group(0).rstrip("/"), manifest.group(1)


def is_tracked(path: str) -> bool:
    return subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--error-unmatch", path],
        capture_output=True, text=True,
    ).returncode == 0


# ---------------------------------------------------------------- the checks
def check_sources() -> None:
    volume_path, manifest_path = decided_paths()
    print(f"  volume {volume_path}\n  manifest {manifest_path}")
    if not is_tracked(manifest_path):
        raise CheckFailed(f"{manifest_path} is not tracked in git")

    rows = load_manifest(ROOT, manifest_path)
    progress = (ROOT / "PROGRESS.md").read_text(encoding="utf-8")
    validate_manifest(rows, progress)
    for row in rows:
        local = ROOT / row.path
        if not local.exists():
            raise CheckFailed(f"{row.path} is in the manifest but not on disk")
        local_hash = sha256_of(local)
        if local_hash != row.sha256:
            raise CheckFailed(f"{row.name}: local sha256 {local_hash[:12]}… ≠ manifest")

    expected = {row.name: row.sha256 for row in rows}
    actual = {name: volume_sha256(volume_path, name) for name in volume_files(volume_path)}
    COMPARISONS["sources"](expected, actual)


def validate_manifest(rows, progress: str) -> None:
    """The manifest's own rules, checked offline.

    A source row is a publisher's workbook: a gov.uk URL, a licence, a date, and its sha256 in
    PROGRESS.md. A derived row is a cells CSV melted from one source row (D3): it names that row's
    sha256 in `derived_from`, carries the same publisher, release and licence (the licence travels
    with the data), and has no URL, because nobody publishes it.
    """
    names = [row.name for row in rows]
    doubled = sorted({n for n in names if names.count(n) > 1})
    if doubled:
        raise CheckFailed(f"the volume is flat, so file names must be unique; doubled: {doubled}")
    sources = {row.sha256: row for row in rows if not row.derived_from}
    derived_counts: dict[str, int] = {}
    for row in rows:
        if not row.licence.strip():
            raise CheckFailed(f"{row.name}: no licence")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row.retrieved):
            raise CheckFailed(f"{row.name}: retrieved {row.retrieved!r} is not a date")
        if not row.derived_from:
            host = row.url.split("/")[2] if "//" in row.url else ""
            if not host.endswith("gov.uk"):
                raise CheckFailed(f"{row.name}: url host {host!r} is not gov.uk")
            if row.sha256 not in progress:
                raise CheckFailed(f"{row.name}: its sha256 is not recorded in PROGRESS.md")
            continue
        source = sources.get(row.derived_from)
        if source is None:
            raise CheckFailed(
                f"{row.name}: derived_from {row.derived_from[:12]}… names no source row"
            )
        if not row.name.endswith(CELLS_SUFFIX):
            raise CheckFailed(f"{row.name}: a derived row must be a `*{CELLS_SUFFIX}` file")
        if row.url.strip():
            raise CheckFailed(f"{row.name}: a cells CSV is not published, so its url must be empty")
        for field in ("publisher", "release", "licence"):
            if getattr(row, field) != getattr(source, field):
                raise CheckFailed(
                    f"{row.name}: {field} {getattr(row, field)!r} differs from its source's "
                    f"{getattr(source, field)!r}"
                )
        derived_counts[row.derived_from] = derived_counts.get(row.derived_from, 0) + 1
        if derived_counts[row.derived_from] > 1:
            raise CheckFailed(f"{source.name}: more than one cells CSV derives from it")


def check_cells_csv() -> None:
    """The local cells CSVs equal openpyxl's cells for both DESNZ workbooks, before any upload.

    No workspace: this reads `data/cells/<workbook stem>.cells.csv` as data (never the melt's code),
    decodes it with the same decoder `bronze-counts` uses, and compares it with the oracle in value
    and in type. Where the manifest already records a CSV for a workbook, the file on disk must
    hash to that row's sha256, so what was checked is what gets uploaded.
    """
    _, manifest_path = decided_paths()
    rows = load_manifest(ROOT, manifest_path)
    workbooks = [r for r in rows if not r.derived_from and r.publisher == "DESNZ"]
    if len(workbooks) != 2:
        raise CheckFailed(f"cells-csv needs both DESNZ workbooks; the manifest has {len(workbooks)}")

    expected, actual = {}, {}
    csv.field_size_limit(1 << 24)
    for row in workbooks:
        cells = Workbook(ROOT / row.path, row.sha256).cells()
        expected.update({(row.sha256, *key): value for key, value in cells.items()})
        path = ROOT / "data" / "cells" / (Path(row.path).stem + CELLS_SUFFIX)
        if not path.is_file():
            raise CheckFailed(f"{path.relative_to(ROOT)} does not exist; run scripts/melt_cells.py")
        recorded = [d for d in rows if d.derived_from == row.sha256]
        if recorded and sha256_of(path) != recorded[0].sha256:
            raise CheckFailed(f"{path.name}: sha256 differs from its manifest row")
        with open(path, newline="", encoding="utf-8") as fh:
            read = list(csv.DictReader(fh))
        hashes = {r["source_sha256"] for r in read}
        if hashes != {row.sha256}:
            raise CheckFailed(f"{path.name}: rows carry sha256s {sorted(hashes)}, not only its "
                              f"workbook's {row.sha256[:12]}…")
        files = {r["source_file"] for r in read}
        if files != {row.name}:
            raise CheckFailed(f"{path.name}: rows name source files {sorted(files)}")
        print(f"  {row.name}: openpyxl reads {len(cells)} non-empty cells; "
              f"{path.name} holds {len(read)} rows")
        actual.update(bronze_rows_to_keyed(row.sha256, read))
    compare_bronze(expected, actual, name="cells-csv")


def check_bronze_counts() -> None:
    """Bronze equals openpyxl's (sha256, sheet, row, column, value) for both DESNZ workbooks.

    The oracle reads every non-empty cell of every sheet itself; the bronze table is read back
    through the warehouse one workbook at a time. Duplicated cells, a row under any other sha256,
    a null value, an unknown value type or a number written as anything but a decimal all fail.
    "After two refreshes" is the runner's step: run the pipeline twice, then this — a second
    refresh that re-ingested anything shows up here as duplicates.
    """
    _, manifest_path = decided_paths()
    workbooks = [r for r in load_manifest(ROOT, manifest_path)
                 if not r.derived_from and r.publisher == "DESNZ"]
    if len(workbooks) != 2:
        raise CheckFailed(f"bronze-counts needs both DESNZ workbooks; the manifest has "
                          f"{len(workbooks)}")

    expected = {}
    for row in workbooks:
        cells = Workbook(ROOT / row.path, row.sha256).cells()
        print(f"  {row.name}: openpyxl reads {len(cells)} non-empty cells")
        expected.update({(row.sha256, *key): value for key, value in cells.items()})

    counts = sql(f"SELECT source_sha256 AS h, count(*) AS n FROM {BRONZE_TABLE} "
                 f"GROUP BY source_sha256")
    print("  bronze rows by source_sha256: " +
          (", ".join(f"{(r['h'] or 'null')[:12]}… {r['n']}" for r in counts) or "none"))
    if not counts:
        raise CheckFailed(f"{BRONZE_TABLE} has no rows")
    others = sorted({r["h"] for r in counts} - {w.sha256 for w in workbooks}, key=str)
    if others:
        raise CheckFailed(f"{BRONZE_TABLE} has rows under sha256s no DESNZ workbook has: {others}")

    actual = {}
    for row in workbooks:
        read = sql(
            f"SELECT sheet, cell_row, cell_column, value_type, value FROM {BRONZE_TABLE} "
            f"WHERE source_sha256 = '{row.sha256}'"
        )
        actual.update(bronze_rows_to_keyed(row.sha256, read))
    compare_bronze(expected, actual)


def bronze_rows_to_keyed(sha256: str, rows: list[dict]) -> dict:
    """Key bronze rows as the oracle keys cells. A cell read twice is an error, not a choice."""
    out = {}
    for r in rows:
        key = (sha256, r["sheet"], int(r["cell_row"]), r["cell_column"])
        if key in out:
            raise CheckFailed(f"bronze holds cell {key!r} more than once")
        out[key] = (r["value_type"], decode_bronze_value(r["value_type"], r["value"], key))
    return out


def decode_bronze_value(value_type: str, value, key=None):
    """Turn a bronze (value_type, text) back into the value openpyxl would give.

    Written here, not imported from the melt, so the encoder and the decoder can disagree.
    """
    where = f"bronze cell {key!r}" if key is not None else "bronze cell"
    if value is None:
        raise CheckFailed(f"{where} has a null value; bronze holds no blanks, so a null here "
                          f"was a value once")
    if value_type == "number":
        if not DECIMAL.fullmatch(value):          # float() would accept '1_100' and 'inf'
            raise CheckFailed(f"{where}: number {value!r} is not written as a decimal")
        return float(value)
    if value_type == "datetime":
        try:
            _dt.datetime.fromisoformat(value)
        except ValueError:
            raise CheckFailed(f"{where}: datetime {value!r} is not isoformat() text") from None
        return value
    if value_type == "boolean":
        if value not in ("TRUE", "FALSE"):
            raise CheckFailed(f"{where}: boolean {value!r} is neither TRUE nor FALSE")
        return value == "TRUE"
    if value_type in ("text", "error"):
        return value
    raise CheckFailed(f"{where}: unknown value_type {value_type!r}")


def type_class(value) -> str:
    """The bronze value_type openpyxl's Python type implies. An error cell reads as text."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, _dt.datetime):
        return "datetime"
    if isinstance(value, str):
        return "text"
    return type(value).__name__


def compare_bronze(expected: dict, actual_typed: dict, name: str = "bronze-counts") -> None:
    """Values first, then the type tags: a datetime written under `text` reads the same value
    back, so only the tag shows silver would parse it wrongly."""
    COMPARISONS[name](expected, {k: v for k, (_, v) in actual_typed.items()})
    compare_keyed(
        "bronze value types",
        {k: type_class(v) for k, v in expected.items()},
        {k: ("text" if t == "error" else t) for k, (t, _) in actual_typed.items()},
    )


def check_first_table() -> None:
    history = sql(f"DESCRIBE HISTORY {FIRST_TABLE}")
    updates = [h for h in history if (h.get("operation") or "").upper() == "UPDATE"]
    if not updates:
        raise CheckFailed(f"{FIRST_TABLE} has no UPDATE in its history")
    update_version = max(int(h["version"]) for h in updates)
    print(f"  {FIRST_TABLE}: UPDATE at version {update_version}")

    columns = [r["col_name"] for r in sql(f"DESCRIBE {FIRST_TABLE}") if r.get("col_name")]
    id_column, value_column = _columns(columns)
    print(f"  key column `{id_column}`, value column `{value_column}`")

    before = sql(
        f'SELECT `{id_column}` AS k, `{value_column}` AS v '
        f'FROM {FIRST_TABLE} VERSION AS OF {update_version - 1}'
    )
    after = sql(f'SELECT `{id_column}` AS k, `{value_column}` AS v FROM {FIRST_TABLE}')
    row = next(r for r in load_manifest(ROOT, decided_paths()[1]) if r.release == 2025010)
    oracle = Workbook(ROOT / row.path, row.sha256).factors()

    before_by_key = {r["k"]: (None if r["v"] is None else float(r["v"])) for r in before}
    if len(before_by_key) != len(before):
        raise CheckFailed(f"{FIRST_TABLE} has duplicate keys: {len(before)} rows, "
                          f"{len(before_by_key)} distinct")
    expected = {key: factor.value for key, factor in oracle.items()}
    COMPARISONS["first-table"](expected, before_by_key)

    if len(after) != len(before):
        raise CheckFailed(f"the UPDATE changed the row count: {len(before)} → {len(after)}")
    changed = [r["k"] for r in after if not _same(r["v"], before_by_key.get(r["k"]))]
    print(f"  rows changed by the UPDATE: {len(changed)}")
    if len(changed) != 1:
        raise CheckFailed(f"expected exactly one changed row, found {len(changed)}")


def _normalise(name: str) -> str:
    """Delta refuses spaces in column names, so the table may carry the header verbatim or
    snake_cased. Neither spelling changes what is being compared."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _columns(columns: list[str]) -> tuple[str, str]:
    ids = [c for c in columns if _normalise(c) == "id"]
    values = [c for c in columns if _normalise(c).startswith(_normalise(VALUE_HEADER_PREFIX))]
    if len(ids) != 1 or len(values) != 1:
        raise CheckFailed(
            f"{FIRST_TABLE} needs exactly one `ID` column and one `{VALUE_HEADER_PREFIX} …` "
            f"column; found {ids} and {values}"
        )
    return ids[0], values[0]


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return float(a) == float(b)


# ---------------------------------------------------------------- registries
COMPARISONS = {
    "sources": lambda expected, actual: compare_keyed("volume files", expected, actual),
    "first-table": lambda expected, actual: compare_keyed(
        "first table, version before the update", expected, actual
    ),
    "cells-csv": lambda expected, actual: compare_keyed(
        "cells CSV", expected, actual
    ),
    "bronze-counts": lambda expected, actual: compare_keyed(
        "bronze cells", expected, actual
    ),
}

DISPATCH = {
    "sources": check_sources,
    "first-table": check_first_table,
    "cells-csv": check_cells_csv,
    "bronze-counts": check_bronze_counts,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=sorted(DISPATCH))
    name = parser.parse_args().check
    print(f"{name}:")
    try:
        DISPATCH[name]()
    except (CheckFailed, Mismatch) as failure:
        print(f"\nFAILED {name}: {failure}")
        return 1
    except Exception as unexpected:                      # nothing is skipped, ever
        print(f"\nFAILED {name}: unexpected {type(unexpected).__name__}: {unexpected}")
        return 1
    print(f"PASSED {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
