#!/usr/bin/env python3
"""Check what is true, and say what was compared.

    python scripts/verify.py sources
    python scripts/verify.py first-table

Rules PLAN.md fixes here: every subcommand compares through `compare_keyed` against the oracle,
which reads the spreadsheets itself; a missing file, a missing credential, zero rows or any
exception exits non-zero; nothing is skipped; and the numbers on both sides are printed even when
a check passes.
"""

from __future__ import annotations

import argparse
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
    columns = [c["name"] for c in response["manifest"]["schema"]["columns"]]
    rows = (response.get("result") or {}).get("data_array") or []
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
    for row in rows:
        host = row.url.split("/")[2] if "//" in row.url else ""
        if not host.endswith("gov.uk"):
            raise CheckFailed(f"{row.name}: url host {host!r} is not gov.uk")
        if not row.licence.strip():
            raise CheckFailed(f"{row.name}: no licence")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row.retrieved):
            raise CheckFailed(f"{row.name}: retrieved {row.retrieved!r} is not a date")
        local = ROOT / row.path
        if not local.exists():
            raise CheckFailed(f"{row.path} is in the manifest but not on disk")
        local_hash = sha256_of(local)
        if local_hash != row.sha256:
            raise CheckFailed(f"{row.name}: local sha256 {local_hash[:12]}… ≠ manifest")
        if row.sha256 not in progress:
            raise CheckFailed(f"{row.name}: its sha256 is not recorded in PROGRESS.md")

    expected = {row.name: row.sha256 for row in rows}
    actual = {name: volume_sha256(volume_path, name) for name in volume_files(volume_path)}
    COMPARISONS["sources"](expected, actual)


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
}

DISPATCH = {
    "sources": check_sources,
    "first-table": check_first_table,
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
